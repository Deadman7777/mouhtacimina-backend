import hashlib
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from .models import CarteMembre, OffreCarte

PAYTECH_OK = {'success': 1, 'redirect_url': 'https://paytech.sn/payment/checkout/xyz', 'token': 't'}


@override_settings(PAYTECH_API_KEY='cle', PAYTECH_API_SECRET='secret', PAIEMENT_EN_LIGNE_ACTIF=True)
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



@override_settings(PAIEMENT_EN_LIGNE_ACTIF=False, NUMERO_PAIEMENT_CARTE='770000000')
class PaiementManuelCartesTests(TestCase):

    def setUp(self):
        self.membre = User.objects.create_user(
            username='b@x.sn', email='b@x.sn', password='motdepasse123',
            first_name='Modou', last_name='Fall', telephone='781112233')
        self.admin = User.objects.create_user(
            username='admin@x.sn', email='admin@x.sn', password='motdepasse123',
            role='super_admin')
        self.offre = OffreCarte.objects.create(libelle='Carte membre', prix=2000, annee=2099)
        self.client = APIClient()
        self.client.force_authenticate(self.membre)
        self.client_admin = APIClient()
        self.client_admin.force_authenticate(self.admin)

    def declarer(self, **corps):
        return self.client.post('/api/cartes/acheter/', {
            'offre': self.offre.id, 'moyen': 'wave',
            'telephone_paiement': '781112233', 'reference_transaction': 'T123', **corps,
        })

    def test_offre_annonce_le_mode_manuel(self):
        offre = APIClient().get('/api/public/cartes/offres/').json()[0]
        self.assertFalse(offre['paiement_en_ligne'])
        self.assertEqual(offre['numero_paiement'], '770000000')

    @patch('cartes.views.PaytechService.demander_paiement')
    def test_declaration_puis_validation(self, paytech):
        r = self.declarer()
        self.assertEqual(r.status_code, 201, r.content)
        paytech.assert_not_called()
        carte = CarteMembre.objects.get()
        self.assertEqual((carte.statut, carte.moyen, carte.telephone_paiement),
                         ('en_attente', 'wave', '781112233'))

        # Pas de deuxième demande tant que la première attend
        self.assertEqual(self.declarer().status_code, 400)
        # Le membre ne peut pas valider lui-même
        self.assertEqual(
            self.client.post(f'/api/cartes/admin/{carte.id}/valider/', {'statut': 'valide'}).status_code,
            403)

        r = self.client_admin.post(f'/api/cartes/admin/{carte.id}/valider/', {'statut': 'valide'})
        self.assertEqual(r.status_code, 200, r.content)
        carte.refresh_from_db()
        self.assertEqual(carte.statut, 'active')
        self.assertEqual(carte.valide_par, self.admin)
        self.assertTrue(carte.est_valide)

        # Déjà traitée ; et carte de l'année déjà active
        self.assertEqual(
            self.client_admin.post(f'/api/cartes/admin/{carte.id}/valider/', {'statut': 'valide'}).status_code,
            400)
        self.assertEqual(self.declarer().status_code, 400)

    def test_rejet_permet_de_redeclarer(self):
        carte_id = self.declarer().json()['id']
        r = self.client_admin.post(f'/api/cartes/admin/{carte_id}/valider/',
                                   {'statut': 'rejete', 'note': 'Rien reçu'})
        self.assertEqual(r.json()['statut'], 'annulee')
        self.assertEqual(self.declarer().status_code, 201)

    def test_telephone_obligatoire_sauf_especes(self):
        self.assertEqual(self.declarer(telephone_paiement='').status_code, 400)
        self.assertEqual(self.declarer(telephone_paiement='', moyen='especes').status_code, 201)

    def _cellules(self):
        from accounts.models import Cellule
        c1 = Cellule.objects.create(nom=Cellule.Nom.choices[0][0])
        c2 = Cellule.objects.create(nom=Cellule.Nom.choices[1][0])
        self.membre.cellule = c1
        self.membre.save()
        return c1, c2

    def _client(self, **champs):
        u = User.objects.create_user(
            username=f"{len(User.objects.all())}@x.sn", email=f"{len(User.objects.all())}@x.sn",
            password='motdepasse123', **champs)
        client = APIClient()
        client.force_authenticate(u)
        return client

    def test_tresorier_ne_valide_pas_hors_cellule(self):
        _, c2 = self._cellules()
        client = self._client(cellule=c2, est_bureau=True, poste_bureau='tresorier')
        carte_id = self.declarer().json()['id']
        r = client.post(f'/api/cartes/admin/{carte_id}/valider/', {'statut': 'valide'})
        self.assertEqual(r.status_code, 404)

    def test_tresorier_de_la_cellule_valide(self):
        c1, _ = self._cellules()
        client = self._client(cellule=c1, est_bureau=True, poste_bureau='tresorier')
        carte_id = self.declarer().json()['id']
        r = client.post(f'/api/cartes/admin/{carte_id}/valider/', {'statut': 'valide'})
        self.assertEqual(r.status_code, 200, r.content)

    def test_secretaire_admin_cellule_consulte_sans_valider(self):
        c1, _ = self._cellules()
        client = self._client(cellule=c1, role='admin_cellule')
        carte_id = self.declarer().json()['id']
        self.assertEqual(client.get('/api/cartes/admin/').status_code, 200)
        r = client.post(f'/api/cartes/admin/{carte_id}/valider/', {'statut': 'valide'})
        self.assertEqual(r.status_code, 403)


@override_settings(PAIEMENT_EN_LIGNE_ACTIF=False, NUMERO_PAIEMENT_CARTE='775967470')
class NumeroParCelluleTests(TestCase):

    def test_numero_de_la_cellule_sinon_repli(self):
        from accounts.models import Cellule
        dakar = Cellule.objects.create(nom='DAKAR', numero_paiement='775050226')
        diaspora = Cellule.objects.create(nom='DIASPORA')
        offre = OffreCarte.objects.create(libelle='Carte membre', prix=2000, annee=2099)

        publique = APIClient().get('/api/public/cartes/offres/').json()[0]
        self.assertEqual(publique['numeros_cellules'], {str(dakar.pk): '775050226'})

        for i, (cellule, attendu) in enumerate([(dakar, '775050226'), (diaspora, '775967470'),
                                                (None, '775967470')]):
            membre = User.objects.create_user(
                username=f'm{i}@x.sn', email=f'm{i}@x.sn', password='motdepasse123', cellule=cellule)
            client = APIClient()
            client.force_authenticate(membre)
            r = client.post('/api/cartes/acheter/', {
                'offre': offre.id, 'moyen': 'wave', 'telephone_paiement': '781112233'})
            self.assertEqual(r.status_code, 201, r.content)
            self.assertEqual(r.json()['numero_destinataire'], attendu)


@override_settings(PAIEMENT_EN_LIGNE_ACTIF=False)
class PrixParCelluleTests(TestCase):

    def test_anciens_paient_le_prix_de_leur_cellule(self):
        from decimal import Decimal
        from accounts.models import Cellule
        dakar = Cellule.objects.create(nom='DAKAR', prix_carte=Decimal('5000'))
        ugb = Cellule.objects.create(nom='UGB')
        offre = OffreCarte.objects.create(libelle='Carte membre', prix=2000, annee=2099)

        publique = APIClient().get('/api/public/cartes/offres/').json()[0]
        self.assertEqual(publique['prix_cellules'], {str(dakar.pk): {'cellule': 'Cellule Dakar', 'prix': '5000.00'}})

        for i, (cellule, attendu) in enumerate([(dakar, '5000.00'), (ugb, '2000.00'), (None, '2000.00')]):
            membre = User.objects.create_user(
                username=f'p{i}@x.sn', email=f'p{i}@x.sn', password='motdepasse123', cellule=cellule)
            client = APIClient()
            client.force_authenticate(membre)
            r = client.post('/api/cartes/acheter/', {
                'offre': offre.id, 'moyen': 'wave', 'telephone_paiement': '781112233'})
            self.assertEqual(r.status_code, 201, r.content)
            self.assertEqual(r.json()['montant'], attendu)
