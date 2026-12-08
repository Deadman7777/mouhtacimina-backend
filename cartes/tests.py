import hashlib
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from .models import CarteMembre, OffreCarte

PAYTECH_OK = {'success': 1, 'redirect_url': 'https://paytech.sn/payment/checkout/xyz', 'token': 't'}


@override_settings(PAYTECH_API_KEY='cle', PAYTECH_API_SECRET='secret')
class CartesTests(TestCase):

    def setUp(self):
        self.membre = User.objects.create_user(
            username='a@x.sn', email='a@x.sn', password='motdepasse123',
            first_name='Awa', last_name='Ndiaye')
        self.offre = OffreCarte.objects.create(libelle='Carte membre', prix=2000, annee=2099)
        self.client = APIClient()
        self.client.force_authenticate(self.membre)

    def ipn(self, ref, type_event='sale_complete'):
        return APIClient().post('/api/payment/ipn/', {
            'type_event': type_event, 'ref_command': ref, 'payment_method': 'Orange Money',
            'api_key_sha256': hashlib.sha256(b'cle').hexdigest(),
            'api_secret_sha256': hashlib.sha256(b'secret').hexdigest(),
        })

    def test_offres_publiques_sans_token(self):
        OffreCarte.objects.create(libelle='Fermée', prix=1, est_active=False)
        r = APIClient().get('/api/public/cartes/offres/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual([o['libelle'] for o in r.json()], ['Carte membre'])

    @patch('cartes.views.PaytechService.demander_paiement', return_value=PAYTECH_OK)
    def test_achat_puis_ipn_active_la_carte(self, paytech):
        r = self.client.post('/api/cartes/acheter/', {'offre': self.offre.id, 'moyen': 'Wave'})
        self.assertEqual(r.status_code, 200, r.content)
        ref = r.json()['ref']
        self.assertTrue(ref.startswith('CARTE-'))
        self.assertIn('/carte-membre/succes?ref=', paytech.call_args.kwargs['success_url'])

        carte = CarteMembre.objects.get(reference_transaction=ref)
        self.assertEqual(carte.statut, 'en_attente')
        self.assertTrue(carte.numero.startswith('MTC-2099-'))

        self.assertEqual(self.ipn(ref).status_code, 200)
        carte.refresh_from_db()
        self.assertEqual(carte.statut, 'active')
        self.assertEqual(carte.moyen, 'orange_money')
        self.assertTrue(carte.est_valide)

        # Deuxième achat la même année refusé
        r = self.client.post('/api/cartes/acheter/', {'offre': self.offre.id})
        self.assertEqual(r.status_code, 400)

    @patch('cartes.views.PaytechService.demander_paiement', return_value=PAYTECH_OK)
    def test_nouvelle_tentative_annule_l_ancienne(self, _):
        ref1 = self.client.post('/api/cartes/acheter/', {'offre': self.offre.id}).json()['ref']
        self.client.post('/api/cartes/acheter/', {'offre': self.offre.id})
        self.assertEqual(CarteMembre.objects.get(reference_transaction=ref1).statut, 'annulee')
        self.assertEqual(CarteMembre.objects.filter(statut='en_attente').count(), 1)

    @patch('cartes.views.PaytechService.demander_paiement',
           return_value={'success': 0, 'message': 'clé invalide'})
    def test_echec_paytech_ne_laisse_pas_de_carte(self, _):
        r = self.client.post('/api/cartes/acheter/', {'offre': self.offre.id})
        self.assertEqual(r.status_code, 502)
        self.assertFalse(CarteMembre.objects.exists())

    def test_ipn_annulation(self):
        carte = CarteMembre.objects.create(offre=self.offre, membre=self.membre,
                                           reference_transaction='CARTE-1-AAAA')
        self.ipn('CARTE-1-AAAA', 'sale_canceled')
        carte.refresh_from_db()
        self.assertEqual(carte.statut, 'annulee')

    def test_activation_carte_physique(self):
        carte = CarteMembre.objects.create(offre=self.offre, origine='physique',
                                           statut='disponible', code_activation='K7PQ3XMA')
        r = self.client.post('/api/cartes/activer/', {'numero': carte.numero.lower(),
                                                       'code_activation': 'k7pq-3xma'})
        self.assertEqual(r.status_code, 200, r.content)
        carte.refresh_from_db()
        self.assertEqual((carte.statut, carte.membre), ('active', self.membre))

        autre = User.objects.create_user(username='b@x.sn', email='b@x.sn', password='x')
        c2 = APIClient(); c2.force_authenticate(autre)
        r = c2.post('/api/cartes/activer/', {'numero': carte.numero, 'code_activation': 'K7PQ3XMA'})
        self.assertEqual(r.status_code, 400)

    def test_activation_mauvais_code(self):
        carte = CarteMembre.objects.create(offre=self.offre, origine='physique',
                                           statut='disponible', code_activation='K7PQ3XMA')
        r = self.client.post('/api/cartes/activer/', {'numero': carte.numero,
                                                       'code_activation': 'AAAAAAAA'})
        self.assertEqual(r.status_code, 400)
        carte.refresh_from_db()
        self.assertIsNone(carte.membre)

    def test_verification_publique(self):
        carte = CarteMembre.objects.create(offre=self.offre, membre=self.membre, statut='active')
        r = APIClient().get(f'/api/public/cartes/verifier/{carte.code_verification}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['titulaire'], 'Awa Ndiaye')
        self.assertTrue(r.json()['est_valide'])
        self.assertNotIn('code_activation', r.json())

        stock = CarteMembre.objects.create(offre=self.offre, origine='physique', statut='disponible')
        r = APIClient().get(f'/api/public/cartes/verifier/{stock.code_verification}/')
        self.assertEqual(r.status_code, 404)

    def test_admin_reserve_aux_responsables(self):
        self.assertEqual(self.client.get('/api/cartes/admin/').status_code, 403)
        self.membre.role = 'super_admin'; self.membre.save()
        self.assertEqual(self.client.get('/api/cartes/admin/stats/').status_code, 200)
