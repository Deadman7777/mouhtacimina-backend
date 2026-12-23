from decimal import Decimal

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import Cellule, User
from .models import Cotisation, Paiement


def creer_user(email, **champs):
    return User.objects.create_user(
        username=email, email=email, password='motdepasse123', **champs)


@override_settings(PAIEMENT_EN_LIGNE_ACTIF=False, NUMERO_PAIEMENT_CARTE='775967470')
class PaiementManuelCotisationsTests(TestCase):
    """Paiement en ligne coupé : on déclare, au numéro de sa cellule."""

    def setUp(self):
        self.dakar = Cellule.objects.create(nom='DAKAR', numero_paiement='775050226')
        self.membre = creer_user('m@x.sn', cellule=self.dakar)
        self.cotisation = Cotisation.objects.create(
            titre='Gamou', montant_suggere=Decimal('5000'))
        self.client = APIClient()
        self.client.force_authenticate(self.membre)

    def test_la_cotisation_annonce_le_mode_et_le_numero(self):
        r = self.client.get(f'/api/cotisations/{self.cotisation.id}/')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['paiement_en_ligne'])
        self.assertEqual(r.json()['numero_paiement'], '775050226')
        liste = self.client.get('/api/cotisations/').json()
        liste = liste['results'] if isinstance(liste, dict) else liste
        self.assertEqual(liste[0]['numero_paiement'], '775050226')

    def test_sans_numero_de_cellule_on_retombe_sur_la_cellule_mere(self):
        diaspora = Cellule.objects.create(nom='DIASPORA')
        self.client.force_authenticate(creer_user('d@x.sn', cellule=diaspora))
        r = self.client.get(f'/api/cotisations/{self.cotisation.id}/')
        self.assertEqual(r.json()['numero_paiement'], '775967470')

    def test_paytech_refuse(self):
        r = self.client.post(f'/api/cotisations/{self.cotisation.id}/payer-paytech/',
                             {'moyen': 'Wave', 'plateforme': 'web'})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Paiement.objects.exists())

    def test_declaration_acceptee(self):
        r = self.client.post(f'/api/cotisations/{self.cotisation.id}/payer/', {
            'montant': '5000', 'moyen': 'wave', 'reference_transaction': 'T1'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Paiement.objects.get().statut, 'en_attente')


@override_settings(PAIEMENT_EN_LIGNE_ACTIF=True)
class PaiementEnLigneActifTests(TestCase):

    def test_le_drapeau_est_annonce(self):
        client = APIClient()
        client.force_authenticate(creer_user('m@x.sn'))
        c = Cotisation.objects.create(titre='Gamou', montant_suggere=Decimal('5000'))
        self.assertTrue(client.get(f'/api/cotisations/{c.id}/').json()['paiement_en_ligne'])


class ValidationParCelluleTests(TestCase):
    """
    Chaque cellule encaisse sur son numéro, cotisations globales comprises :
    un admin de cellule ne voit et ne valide que les paiements de ses membres.
    """

    def setUp(self):
        self.ugb = Cellule.objects.create(nom='UGB')
        self.dakar = Cellule.objects.create(nom='DAKAR')
        self.admin_ugb = creer_user('a.ugb@x.sn', role='admin_cellule', cellule=self.ugb)
        self.admin_dakar = creer_user('a.dkr@x.sn', role='admin_cellule', cellule=self.dakar)
        self.super_admin = creer_user('sa@x.sn', role='super_admin')
        globale = Cotisation.objects.create(titre='Globale', montant_suggere=Decimal('1000'))
        self.p_ugb = Paiement.objects.create(
            cotisation=globale, membre=creer_user('u@x.sn', cellule=self.ugb),
            montant=1000, moyen='wave')
        self.p_dakar = Paiement.objects.create(
            cotisation=globale, membre=creer_user('d@x.sn', cellule=self.dakar),
            montant=1000, moyen='wave')
        self.globale = globale

    def client_de(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def ids(self, reponse):
        donnees = reponse.json()
        if isinstance(donnees, dict):
            donnees = donnees['results']
        return {p['id'] for p in donnees}

    def test_listes_filtrees_par_cellule_du_membre(self):
        c = self.client_de(self.admin_dakar)
        self.assertEqual(self.ids(c.get('/api/cotisations/admin/paiements/')), {self.p_dakar.id})
        self.assertEqual(self.ids(c.get(f'/api/cotisations/{self.globale.id}/paiements/')),
                         {self.p_dakar.id})
        tout = self.client_de(self.super_admin).get('/api/cotisations/admin/paiements/')
        self.assertEqual(self.ids(tout), {self.p_ugb.id, self.p_dakar.id})

    def test_validation_refusee_hors_de_sa_cellule_par_les_deux_routes(self):
        c = self.client_de(self.admin_dakar)
        r1 = c.post(f'/api/cotisations/admin/paiements/{self.p_ugb.id}/valider/',
                    {'statut': 'valide'})
        r2 = c.post(f'/api/cotisations/{self.globale.id}/paiements/{self.p_ugb.id}/valider/',
                    {'statut': 'valide'})
        self.assertEqual((r1.status_code, r2.status_code), (404, 404))
        self.p_ugb.refresh_from_db()
        self.assertEqual(self.p_ugb.statut, 'en_attente')

    def test_validation_de_ses_membres(self):
        c = self.client_de(self.admin_ugb)
        r = c.post(f'/api/cotisations/{self.globale.id}/paiements/{self.p_ugb.id}/valider/',
                   {'statut': 'valide'})
        self.assertEqual(r.status_code, 200, r.content)
        self.p_ugb.refresh_from_db()
        self.assertEqual((self.p_ugb.statut, self.p_ugb.valide_par), ('valide', self.admin_ugb))
