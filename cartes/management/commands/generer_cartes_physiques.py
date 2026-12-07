"""
Génère un lot de cartes physiques à imprimer.

    python manage.py generer_cartes_physiques --offre 1 --nombre 200 --csv lot.csv

Chaque carte reçoit un numéro (MTC-<année>-<n>) et un code d'activation à
imprimer sous une zone à gratter / au dos. Le membre active ensuite sa carte
sur le site (Mon espace → Ma carte) avec ces deux informations.
"""
import csv
import sys

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from cartes.models import CarteMembre, OffreCarte, generer_code_activation


class Command(BaseCommand):
    help = "Génère un lot de cartes physiques (numéro + code d'activation)."

    def add_arguments(self, parser):
        parser.add_argument('--offre', type=int, required=True, help="id de l'OffreCarte")
        parser.add_argument('--nombre', type=int, required=True)
        parser.add_argument('--csv', help="Fichier de sortie (défaut : sortie standard)")

    def handle(self, *args, **opts):
        try:
            offre = OffreCarte.objects.get(pk=opts['offre'])
        except OffreCarte.DoesNotExist:
            raise CommandError(f"Offre {opts['offre']} introuvable.")
        if opts['nombre'] < 1:
            raise CommandError("--nombre doit être positif.")

        with transaction.atomic():
            cartes = [
                CarteMembre.objects.create(
                    offre=offre, annee=offre.annee, montant=offre.prix,
                    origine=CarteMembre.Origine.PHYSIQUE,
                    statut=CarteMembre.Statut.DISPONIBLE,
                    code_activation=generer_code_activation(),
                )
                for _ in range(opts['nombre'])
            ]

        sortie = open(opts['csv'], 'w', newline='', encoding='utf-8') if opts['csv'] else sys.stdout
        try:
            ecrivain = csv.writer(sortie)
            ecrivain.writerow(['numero', 'code_activation', 'annee', 'code_verification'])
            for c in cartes:
                ecrivain.writerow([c.numero, c.code_activation, c.annee, c.code_verification])
        finally:
            if sortie is not sys.stdout:
                sortie.close()

        self.stderr.write(self.style.SUCCESS(f"{len(cartes)} cartes générées pour « {offre} »."))
