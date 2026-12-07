from rest_framework import serializers

from .models import CarteMembre, OffreCarte


class OffreCarteSerializer(serializers.ModelSerializer):
    avantages = serializers.ListField(source='liste_avantages', read_only=True)

    class Meta:
        model  = OffreCarte
        fields = ['id', 'libelle', 'description', 'avantages', 'prix', 'annee']


class CarteMembreSerializer(serializers.ModelSerializer):
    """Vue du titulaire (« Ma carte ») — sans le code d'activation."""
    offre_libelle   = serializers.CharField(source='offre.libelle', read_only=True)
    statut_display  = serializers.CharField(source='get_statut_display', read_only=True)
    origine_display = serializers.CharField(source='get_origine_display', read_only=True)
    est_valide      = serializers.BooleanField(read_only=True)
    titulaire       = serializers.SerializerMethodField()
    cellule_nom     = serializers.SerializerMethodField()
    photo           = serializers.SerializerMethodField()

    class Meta:
        model  = CarteMembre
        fields = [
            'id', 'numero', 'annee', 'offre', 'offre_libelle',
            'origine', 'origine_display', 'statut', 'statut_display', 'est_valide',
            'code_verification', 'montant', 'moyen', 'reference_transaction',
            'date_creation', 'date_activation',
            'titulaire', 'cellule_nom', 'photo',
        ]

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

    class Meta(CarteMembreSerializer.Meta):
        fields = CarteMembreSerializer.Meta.fields + ['membre', 'membre_email', 'membre_telephone']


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
