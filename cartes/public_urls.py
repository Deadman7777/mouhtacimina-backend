from django.urls import path

from .views import offres_publiques, verifier_carte

urlpatterns = [
    path('offres/', offres_publiques, name='public-offres-carte'),
    path('verifier/<uuid:code>/', verifier_carte, name='public-verifier-carte'),
]
