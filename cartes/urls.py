from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import CarteAdminViewSet, acheter_carte, activer_carte, mes_cartes

router = DefaultRouter()
router.register('admin', CarteAdminViewSet, basename='admin-carte')

urlpatterns = [
    path('mes-cartes/', mes_cartes, name='mes-cartes'),
    path('acheter/', acheter_carte, name='acheter-carte'),
    path('activer/', activer_carte, name='activer-carte'),
    path('', include(router.urls)),
]
