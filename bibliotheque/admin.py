from django.contrib import admin

from .models import Categorie, Ouvrage


@admin.register(Categorie)
class CategorieAdmin(admin.ModelAdmin):
    list_display        = ['nom', 'ordre']
    list_editable       = ['ordre']
    prepopulated_fields = {'slug': ('nom',)}


@admin.register(Ouvrage)
class OuvrageAdmin(admin.ModelAdmin):
    list_display  = ['titre', 'auteur', 'categorie', 'type_media', 'langue',
                     'acces', 'est_publie', 'mis_en_avant', 'date_ajout']
    list_filter   = ['categorie', 'type_media', 'langue', 'acces', 'est_publie', 'mis_en_avant']
    list_editable = ['est_publie', 'mis_en_avant']
    search_fields = ['titre', 'auteur']
    fieldsets = [
        (None, {'fields': ['titre', 'auteur', 'categorie', 'description']}),
        ('Classement', {'fields': ['type_media', 'langue', 'annee_publication', 'nb_pages']}),
        ('Couverture', {'fields': ['couverture', 'couverture_url']}),
        ('Contenu', {'fields': ['fichier', 'lien_externe'],
                     'description': "Renseigner un fichier OU un lien externe."}),
        ('Diffusion', {'fields': ['acces', 'est_publie', 'mis_en_avant']}),
    ]
