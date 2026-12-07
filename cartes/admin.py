import csv

from django.contrib import admin, messages
from django.http import HttpResponse

from .models import CarteMembre, OffreCarte, generer_code_activation


@admin.register(OffreCarte)
class OffreCarteAdmin(admin.ModelAdmin):
    list_display  = ['libelle', 'annee', 'prix', 'est_active', 'ordre', 'nb_actives']
    list_editable = ['est_active', 'ordre']
    list_filter   = ['annee', 'est_active']

    @admin.display(description='Cartes actives')
    def nb_actives(self, obj):
        return obj.cartes.filter(statut=CarteMembre.Statut.ACTIVE).count()


@admin.action(description="Exporter numéros et codes d'activation (CSV, pour l'impression)")
def exporter_codes(modeladmin, request, queryset):
    reponse = HttpResponse(content_type='text/csv; charset=utf-8')
    reponse['Content-Disposition'] = 'attachment; filename="cartes-physiques.csv"'
    ecrivain = csv.writer(reponse)
    ecrivain.writerow(['numero', 'code_activation', 'annee', 'offre', 'statut', 'code_verification'])
    for carte in queryset.filter(origine=CarteMembre.Origine.PHYSIQUE).select_related('offre'):
        ecrivain.writerow([carte.numero, carte.code_activation, carte.annee,
                           carte.offre.libelle, carte.statut, carte.code_verification])
    return reponse


@admin.action(description="Annuler les cartes sélectionnées")
def annuler(modeladmin, request, queryset):
    n = queryset.update(statut=CarteMembre.Statut.ANNULEE)
    messages.success(request, f"{n} carte(s) annulée(s).")


@admin.register(CarteMembre)
class CarteMembreAdmin(admin.ModelAdmin):
    list_display    = ['numero', 'membre', 'offre', 'annee', 'origine', 'statut',
                       'montant', 'date_activation']
    list_filter     = ['statut', 'origine', 'annee', 'offre']
    search_fields   = ['numero', 'membre__email', 'membre__first_name',
                       'membre__last_name', 'reference_transaction']
    readonly_fields = ['numero', 'code_verification', 'date_creation', 'date_activation',
                       'reference_transaction']
    autocomplete_fields = ['membre']
    actions         = [exporter_codes, annuler]

    def save_model(self, request, obj, form, change):
        # Carte physique saisie à la main dans l'admin : lui donner un code.
        if obj.origine == CarteMembre.Origine.PHYSIQUE and not obj.code_activation:
            obj.code_activation = generer_code_activation()
        super().save_model(request, obj, form, change)
