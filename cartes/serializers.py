from django.conf import settings
from rest_framework import serializers

from accounts.models import Cellule
from cotisations.models import Paiement

from .models import CarteMembre, OffreCarte


class OffreCarteSerializer(serializers.ModelSerializer):
    avantages = serializers.ListField(source='liste_avantages', read_only=True)
    # Mode de paiement en vigueur : le site affiche Paytech ou les consignes
    # d'envoi Wave / OM selon ces champs.
    paiement_en_ligne = serializers.SerializerMethodField()
    numero_paiement   = serializers.SerializerMethodField()
    nom_paiement      = serializers.SerializerMethodField()
    numeros_cellules  = serializers.SerializerMethodField()
    prix_cellules     = serializers.SerializerMethodField()

    class Meta:
        model  = OffreCarte
        fields = ['id', 'libelle', 'description', 'avantages', 'prix', 'annee',
                  'paiement_en_ligne', 'numero_paiement', 'nom_paiement',
                  'numeros_cellules', 'prix_cellules']

    def get_paiement_en_ligne(self, obj):
        return settings.PAIEMENT_EN_LIGNE_ACTIF

    def get_numero_paiement(self, obj):
        return settings.NUMERO_PAIEMENT_CARTE

    def get_nom_paiement(self, obj):
        return settings.NOM_PAIEMENT_CARTE

    def get_prix_cellules(self, obj):
        """{id de cellule: {"cellule": nom, "prix": "5000.00"}} pour les cellules à prix propre."""
        return {str(c.pk): {'cellule': str(c), 'prix': f'{c.prix_carte:.2f}'}
                for c in Cellule.objects.exclude(prix_carte__isnull=True)}

    def get_numeros_cellules(self, obj):
        """{id de cellule: numéro}, pour afficher au membre celui de sa cellule."""
        return {str(c.pk): c.numero_paiement
                for c in Cellule.objects.exclude(numero_paiement='')}


class CarteMembreSerializer(serializers.ModelSerializer):
    """Vue du titulaire (« Ma carte ») — sans le code d'activation."""
    offre_libelle   = serializers.CharField(source='offre.libelle', read_only=True)
    statut_display  = serializers.CharField(source='get_statut_display', read_only=True)
    origine_display = serializers.CharField(source='get_origine_display', read_only=True)
    est_valide      = serializers.BooleanField(read_only=True)
    titulaire       = serializers.SerializerMethodField()
    cellule_nom     = serializers.SerializerMethodField()
    photo           = serializers.SerializerMethodField()
    moyen_display   = serializers.SerializerMethodField()

    class Meta:
        model  = CarteMembre
        fields = [
            'id', 'numero', 'annee', 'offre', 'offre_libelle',
            'origine', 'origine_display', 'statut', 'statut_display', 'est_valide',
            'code_verification', 'montant', 'moyen', 'moyen_display',
            'reference_transaction', 'telephone_paiement', 'numero_destinataire', 'note',
            'date_creation', 'date_activation',
            'titulaire', 'cellule_nom', 'photo',
        ]

    def get_moyen_display(self, obj):
        return dict(Paiement.Moyen.choices).get(obj.moyen, obj.moyen)

    def get_titulaire(self, obj):
        return obj.membre.nom_complet if obj.membre else None

    def get_cellule_nom(self, obj):
        if obj.membre and obj.membre.cellule:
            return str(obj.membre.cellule)
        return None

    def get_photo(self, obj):
        if not (obj.membre and obj.membre.photo):
            return None
        request = self.context.get('request')
        url = obj.membre.photo.url
        return request.build_absolute_uri(url) if request else url


class CarteAdminSerializer(CarteMembreSerializer):
    membre_email = serializers.CharField(source='membre.email', read_only=True, default=None)
    membre_telephone = serializers.CharField(source='membre.telephone', read_only=True, default=None)
    valide_par_nom = serializers.CharField(source='valide_par.nom_complet', read_only=True, default=None)

    class Meta(CarteMembreSerializer.Meta):
        fields = CarteMembreSerializer.Meta.fields + [
            'membre', 'membre_email', 'membre_telephone', 'valide_par_nom',
        ]


class VerificationCarteSerializer(serializers.ModelSerializer):
    """
    Ce que voit quiconque scanne le QR code : de quoi confirmer l'identité du
    porteur (nom, photo, cellule) et la validité, rien de plus.
    """
    titulaire     = serializers.SerializerMethodField()
    cellule_nom   = serializers.SerializerMethodField()
    photo         = serializers.SerializerMethodField()
    offre_libelle = serializers.CharField(source='offre.libelle', read_only=True)
    est_valide    = serializers.BooleanField(read_only=True)

    class Meta:
        model  = CarteMembre
        fields = ['numero', 'annee', 'offre_libelle', 'est_valide',
                  'titulaire', 'cellule_nom', 'photo', 'date_activation']

    get_titulaire   = CarteMembreSerializer.get_titulaire
    get_cellule_nom = CarteMembreSerializer.get_cellule_nom
    get_photo       = CarteMembreSerializer.get_photo


class ActivationSerializer(serializers.Serializer):
    numero          = serializers.CharField(max_length=20)
    code_activation = serializers.CharField(max_length=20)

    def validate_numero(self, valeur):
        return valeur.strip().upper()

    def validate_code_activation(self, valeur):
        return valeur.strip().upper().replace(' ', '').replace('-', '')


class DeclarationPaiementCarteSerializer(serializers.Serializer):
    moyen = serializers.ChoiceField(choices=Paiement.Moyen.choices)
    telephone_paiement = serializers.CharField(max_length=20, required=False, allow_blank=True)
    reference_transaction = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate(self, donnees):
        donnees['telephone_paiement'] = donnees.get('telephone_paiement', '').strip()
        donnees['reference_transaction'] = donnees.get('reference_transaction', '').strip()
        if donnees['moyen'] != Paiement.Moyen.ESPECES and not donnees['telephone_paiement']:
            raise serializers.ValidationError(
                {'telephone_paiement': "Indiquez le numéro depuis lequel vous avez envoyé l'argent."}
            )
        return donnees


class ValidationCarteSerializer(serializers.Serializer):
    statut = serializers.ChoiceField(choices=['valide', 'rejete'])
    note   = serializers.CharField(max_length=255, required=False, allow_blank=True)
