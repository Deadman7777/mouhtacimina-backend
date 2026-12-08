"""
Bibliothèque virtuelle.

Lecture publique sous /api/public/bibliotheque/ (vitrine, sans token), et une
seule route authentifiée pour obtenir le lien d'un ouvrage réservé aux membres.
La saisie des ouvrages se fait dans l'admin Django (envoi de fichiers).
"""
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import Categorie, Ouvrage
from .serializers import (
    CategorieSerializer, OuvrageDetailSerializer, OuvrageListSerializer,
    url_contenu,
)


def ouvrages_publies():
    return Ouvrage.objects.filter(est_publie=True).select_related('categorie')


class OuvragePublicViewSet(viewsets.ReadOnlyModelViewSet):
    """
    GET /api/public/bibliotheque/ouvrages/       — Catalogue
    GET /api/public/bibliotheque/ouvrages/{id}/  — Fiche

    Filtres : ?categorie=<id>  ?categorie__slug=khassaides  ?type_media=audio
              ?langue=ar  ?mis_en_avant=true  ?search=...
    """
    authentication_classes = []
    permission_classes     = [AllowAny]
    filter_backends  = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['categorie', 'categorie__slug', 'type_media', 'langue', 'mis_en_avant']
    search_fields    = ['titre', 'auteur', 'description']
    ordering_fields  = ['date_ajout', 'titre']

    def get_queryset(self):
        return ouvrages_publies()

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return OuvrageDetailSerializer
        return OuvrageListSerializer


class CategoriePublicViewSet(viewsets.ReadOnlyModelViewSet):
    """GET /api/public/bibliotheque/categories/ — Rayons non vides."""
    authentication_classes = []
    permission_classes     = [AllowAny]
    serializer_class       = CategorieSerializer
    pagination_class       = None

    def get_queryset(self):
        return Categorie.objects.annotate(
            nb_ouvrages=Count('ouvrages', filter=Q(ouvrages__est_publie=True))
        ).filter(nb_ouvrages__gt=0)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def contenu_ouvrage(request, pk):
    """GET /api/bibliotheque/{id}/contenu/ — Lien de lecture, pour tout membre connecté."""
    ouvrage = get_object_or_404(ouvrages_publies(), pk=pk)
    return Response({'contenu_url': url_contenu(request, ouvrage)})
