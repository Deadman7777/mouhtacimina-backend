from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import CategoriePublicViewSet, OuvragePublicViewSet

router = DefaultRouter()
router.register('ouvrages', OuvragePublicViewSet, basename='public-ouvrage')
router.register('categories', CategoriePublicViewSet, basename='public-categorie')

urlpatterns = [path('', include(router.urls))]
