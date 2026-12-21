from django.db import models
from django.utils.text import slugify


class Categorie(models.Model):
    """Rayon de la bibliothèque : Khassaïdes, Fiqh, Biographies, Conférences…"""
    nom         = models.CharField(max_length=80, unique=True)
    slug        = models.SlugField(max_length=90, unique=True, blank=True)
    description = models.CharField(max_length=255, blank=True)
    ordre       = models.PositiveSmallIntegerField(
        default=0, help_text="Ordre d'affichage (plus petit = premier)"
    )

    class Meta:
        verbose_name = 'Catégorie'
        verbose_name_plural = 'Catégories'
        ordering = ['ordre', 'nom']

    def __str__(self):
        return self.nom

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.nom)[:90]
        super().save(*args, **kwargs)


class Ouvrage(models.Model):

    class TypeMedia(models.TextChoices):
        LIVRE    = 'livre',    'Livre'
        DOCUMENT = 'document', 'Document'
        AUDIO    = 'audio',    'Audio'
        VIDEO    = 'video',    'Vidéo'

    class Langue(models.TextChoices):
        FRANCAIS = 'fr', 'Français'
        ARABE    = 'ar', 'Arabe'
        WOLOF    = 'wo', 'Wolof'
        ANGLAIS  = 'en', 'Anglais'

    class Acces(models.TextChoices):
        PUBLIC  = 'public',  'Public (tout visiteur)'
        MEMBRES = 'membres', 'Réservé aux membres connectés'

    titre       = models.CharField(max_length=200)
    auteur      = models.CharField(max_length=150, blank=True)
    categorie   = models.ForeignKey(
        Categorie, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='ouvrages'
    )
    description = models.TextField(blank=True)
    type_media  = models.CharField(
        max_length=10, choices=TypeMedia.choices, default=TypeMedia.LIVRE
    )
    langue      = models.CharField(
        max_length=2, choices=Langue.choices, default=Langue.FRANCAIS
    )
    annee_publication = models.PositiveSmallIntegerField(null=True, blank=True)
    nb_pages    = models.PositiveIntegerField(null=True, blank=True)

    # Deux façons de fournir couverture et contenu : un fichier envoyé, ou un
    # lien externe (Google Drive, YouTube, SoundCloud…). Le disque de Render
    # est effacé à chaque déploiement : tant qu'aucun stockage persistant
    # n'est branché, le lien externe est la voie sûre en production.
    couverture     = models.ImageField(upload_to='bibliotheque/couvertures/', null=True, blank=True)
    couverture_url = models.URLField(blank=True, help_text="À défaut de fichier : lien vers l'image (un lien de partage Google Drive "
                                                "convient). Vide + PDF sur Drive : sa première page sert de couverture.")
    fichier        = models.FileField(upload_to='bibliotheque/fichiers/', null=True, blank=True,
                                      help_text="PDF, MP3…")
    lien_externe   = models.URLField(blank=True,
                                     help_text="À défaut de fichier : lien de lecture / écoute / téléchargement. "
                                               "Google Drive : partager en « Tous les utilisateurs disposant du lien ».")

    acces         = models.CharField(max_length=10, choices=Acces.choices, default=Acces.PUBLIC)
    est_publie    = models.BooleanField(default=True, help_text="Décocher pour masquer de la vitrine")
    mis_en_avant  = models.BooleanField(default=False, help_text="Afficher en tête de la bibliothèque")
    date_ajout    = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Ouvrage'
        verbose_name_plural = 'Ouvrages'
        ordering = ['-mis_en_avant', '-date_ajout']

    def __str__(self):
        return self.titre

    @property
    def est_reserve(self):
        return self.acces == self.Acces.MEMBRES

    @property
    def a_contenu(self):
        return bool(self.fichier) or bool(self.lien_externe)
