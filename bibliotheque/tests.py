from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from .models import Categorie, Ouvrage


class BibliothequeTests(TestCase):

    def setUp(self):
        cat = Categorie.objects.create(nom='Khassaïdes')
        self.public = Ouvrage.objects.create(titre='Livre public', categorie=cat,
                                             lien_externe='https://exemple.sn/a.pdf')
        self.reserve = Ouvrage.objects.create(titre='Livre réservé', categorie=cat,
                                              acces='membres',
                                              lien_externe='https://exemple.sn/b.pdf')
        Ouvrage.objects.create(titre='Brouillon', est_publie=False)

    def test_catalogue_public(self):
        r = APIClient().get('/api/public/bibliotheque/ouvrages/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['count'], 2)
        cats = APIClient().get('/api/public/bibliotheque/categories/').json()
        self.assertEqual(cats[0]['slug'], 'khassaides')
        self.assertEqual(cats[0]['nb_ouvrages'], 2)

    def test_lien_masque_si_reserve(self):
        c = APIClient()
        self.assertEqual(c.get(f'/api/public/bibliotheque/ouvrages/{self.public.id}/')
                         .json()['contenu_url'], 'https://exemple.sn/a.pdf')
        detail = c.get(f'/api/public/bibliotheque/ouvrages/{self.reserve.id}/').json()
        self.assertIsNone(detail['contenu_url'])
        self.assertTrue(detail['est_reserve'])
        self.assertEqual(c.get(f'/api/bibliotheque/{self.reserve.id}/contenu/').status_code, 401)

        membre = User.objects.create_user(username='m@x.sn', email='m@x.sn', password='x')
        c.force_authenticate(membre)
        self.assertEqual(c.get(f'/api/bibliotheque/{self.reserve.id}/contenu/')
                         .json()['contenu_url'], 'https://exemple.sn/b.pdf')


class CouvertureDriveTests(TestCase):

    def test_liens_drive_convertis_en_image(self):
        from .serializers import image_drive
        attendu = 'https://drive.google.com/thumbnail?id=1AbCdEfGhIjKlMnOp&sz=w400'
        for lien in ['https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view?usp=sharing',
                     'https://drive.google.com/open?id=1AbCdEfGhIjKlMnOp',
                     'https://drive.google.com/uc?export=view&id=1AbCdEfGhIjKlMnOp']:
            self.assertEqual(image_drive(lien), attendu)
        self.assertEqual(image_drive('https://exemple.sn/a.jpg'), 'https://exemple.sn/a.jpg')

    def test_pdf_drive_sans_couverture_donne_sa_premiere_page(self):
        from .models import Ouvrage
        from .serializers import OuvrageListSerializer
        o = Ouvrage.objects.create(
            titre='Kitab', lien_externe='https://drive.google.com/file/d/1AbCdEfGhIjKlMnOp/view')
        self.assertIn('thumbnail?id=1AbCdEfGhIjKlMnOp', OuvrageListSerializer(o).data['couverture'])
