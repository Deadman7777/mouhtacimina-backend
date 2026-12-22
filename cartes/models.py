import secrets
import uuid
from decimal import Decimal

from django.db import models
from django.utils import timezone

from accounts.models import User

# Sans 0/O ni 1/I/L : le code est recopié à la main depuis la carte imprimée.
ALPHABET_CODE = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
LONGUEUR_CODE = 8


def generer_code_activation():
    return ''.join(secrets.choice(ALPHABET_CODE) for _ in range(LONGUEUR_CODE))


def annee_courante():
    return timezone.localdate().year


def numero_paiement_pour(membre):
    """Numéro Wave / OM de la cellule du membre, sinon celui de repli."""
    from django.conf import settings
    cellule = getattr(membre, 'cellule', None)
    return (cellule.numero_paiement if cellule else '') or settings.NUMERO_PAIEMENT_CARTE


def prix_pour(offre, membre):
    """Prix de la carte pour la cellule du membre (anciens), sinon celui de l'offre."""
    cellule = getattr(membre, 'cellule', None)
    if cellule is not None and cellule.prix_carte is not None:
        return cellule.prix_carte
    return offre.prix


class OffreCarte(models.Model):
    """Formule de carte proposée à l'achat (ex. « Carte membre 2027 — 2 000 FCFA »)."""
    libelle     = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    avantages   = models.TextField(
        blank=True, help_text="Un avantage par ligne, affiché en liste sur le site"
    )
    prix        = models.DecimalField(max_digits=10, decimal_places=2)
    annee       = models.PositiveSmallIntegerField(
        default=annee_courante, help_text="Année de validité des cartes de cette offre"
    )
    est_active  = models.BooleanField(default=True, help_text="Proposée à l'achat en ligne")
    ordre       = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = 'Offre de carte'
        verbose_name_plural = 'Offres de carte'
        ordering = ['ordre', 'prix']

    def __str__(self):
        return f"{self.libelle} ({self.annee}) — {self.prix:.0f} FCFA"

    @property
    def liste_avantages(self):
        return [ligne.strip() for ligne in self.avantages.splitlines() if ligne.strip()]


class CarteMembre(models.Model):

    class Origine(models.TextChoices):
        EN_LIGNE = 'en_ligne', 'Achetée en ligne'
        PHYSIQUE = 'physique', 'Carte physique'

    class Statut(models.TextChoices):
        EN_ATTENTE = 'en_attente', 'Paiement en attente'
        DISPONIBLE = 'disponible', 'Imprimée, non activée'
        ACTIVE     = 'active',     'Active'
        ANNULEE    = 'annulee',    'Annulée'

    offre   = models.ForeignKey(OffreCarte, on_delete=models.PROTECT, related_name='cartes')
    # null tant qu'une carte physique n'a pas été activée par son titulaire
    membre  = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True, related_name='cartes'
    )
    numero  = models.CharField(max_length=20, unique=True, blank=True)
    annee   = models.PositiveSmallIntegerField()
    origine = models.CharField(max_length=10, choices=Origine.choices, default=Origine.EN_LIGNE)
    statut  = models.CharField(max_length=12, choices=Statut.choices, default=Statut.EN_ATTENTE)

    # Imprimé (caché) au dos de la carte physique, saisi lors de l'activation
    code_activation   = models.CharField(max_length=LONGUEUR_CODE, blank=True)
    # Encodé dans le QR code : permet de vérifier la carte sans exposer l'id
    code_verification = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    montant = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    moyen   = models.CharField(max_length=20, blank=True)
    reference_transaction = models.CharField(max_length=100, blank=True, db_index=True)
    # Paiement déclaré à la main (Wave / OM vers le numéro du dahira)
    telephone_paiement = models.CharField(
        max_length=20, blank=True, help_text="Numéro depuis lequel le membre a envoyé l'argent"
    )
    numero_destinataire = models.CharField(
        max_length=20, blank=True, help_text="Numéro du dahira auquel le membre a été invité à payer"
    )
    valide_par = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='cartes_validees'
    )
    note = models.CharField(max_length=255, blank=True)

    date_creation   = models.DateTimeField(auto_now_add=True)
    date_activation = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Carte de membre'
        verbose_name_plural = 'Cartes de membre'
        ordering = ['-date_creation']

    def __str__(self):
        return f"{self.numero or 'Carte'} — {self.membre or 'non attribuée'}"

    def save(self, *args, **kwargs):
        if not self.annee:
            self.annee = self.offre.annee
        super().save(*args, **kwargs)
        # Numéro dérivé de la clé primaire : unique sans verrou ni compteur.
        if not self.numero:
            self.numero = f"MTC-{self.annee}-{self.pk:05d}"
            super().save(update_fields=['numero'])

    @property
    def est_valide(self):
        return self.statut == self.Statut.ACTIVE and self.annee >= annee_courante()

    def activer(self, membre=None, moyen=None):
        if membre is not None:
            self.membre = membre
        if moyen:
            self.moyen = moyen
        self.statut = self.Statut.ACTIVE
        self.date_activation = timezone.now()
        self.save()
