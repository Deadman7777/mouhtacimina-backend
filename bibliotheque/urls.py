from django.urls import path

from .views import contenu_ouvrage

urlpatterns = [
    path('<int:pk>/contenu/', contenu_ouvrage, name='bibliotheque-contenu'),
]
