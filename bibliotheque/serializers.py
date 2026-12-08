from rest_framework import serializers

from .models import Categorie, Ouvrage


def _url_absolue(request, champ_fichier, url_secours):
    if champ_fichier:
        url = champ_fichier.url
        return request.build_absolute_uri(url) if request else url
    return url_secours or None


class CategorieSerializer(serializers.ModelSerializer):
    nb_ouvrages = serializers.IntegerField(read_only=True)

    class Meta:
        model  = Categorie
        fields = ['id', 'nom', 'slug', 'description', 'nb_ouvrages']


class OuvrageListSerializer(serializers.ModelSerializer):
    """Fiche de vitrine : jamais le lien du contenu (cf. OuvrageDetailSerializer)."""
    categorie_nom     = serializers.CharField(source='categorie.nom', read_only=True, default=None)
    type_media_display = serializers.CharField(source='get_type_media_display', read_only=True)
    langue_display    = serializers.CharField(source='get_langue_display', read_only=True)
    couverture        = serializers.SerializerMethodField()
    est_reserve       = serializers.BooleanField(read_only=True)

    class Meta:
        model  = Ouvrage
        fields = [
            'id', 'titre', 'auteur', 'categorie', 'categorie_nom',
            'type_media', 'type_media_display', 'langue', 'langue_display',
            'annee_publication', 'couverture', 'est_reserve', 'mis_en_avant',
            'date_ajout',
        ]

    def get_couverture(self, obj):
        return _url_absolue(self.context.get('request'), obj.couverture, obj.couverture_url)


class OuvrageDetailSerializer(OuvrageListSerializer):
    """
    Détail public. `contenu_url` n'est rempli que pour un ouvrage public :
    pour un ouvrage réservé, le lien passe par /api/bibliotheque/{id}/contenu/
    qui exige un token.
    """
    contenu_url = serializers.SerializerMethodField()
    a_contenu   = serializers.BooleanField(read_only=True)

    class Meta(OuvrageListSerializer.Meta):
        fields = OuvrageListSerializer.Meta.fields + [
            'description', 'nb_pages', 'contenu_url', 'a_contenu',
        ]

    def get_contenu_url(self, obj):
        if obj.est_reserve:
            return None
        return url_contenu(self.context.get('request'), obj)


def url_contenu(request, ouvrage):
    return _url_absolue(request, ouvrage.fichier, ouvrage.lien_externe)
