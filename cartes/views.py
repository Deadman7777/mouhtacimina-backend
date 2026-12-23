"""
Cartes de membre : achat (Paytech ou paiement déclaré), activation des cartes
physiques, vérification publique par QR code.

Parcours d'achat, selon settings.PAIEMENT_EN_LIGNE_ACTIF :

  En ligne (True)
    1. POST /api/cartes/acheter/  → carte « en_attente » + redirect_url Paytech
    2. L'IPN Paytech (/api/payment/ipn/, référence « CARTE-… ») l'active
    3. Le site revient sur /carte-membre/succes?ref=… et interroge mes-cartes

  Manuel (False, par défaut)
    1. Le membre envoie le prix par Wave / OM au NUMERO_PAIEMENT_CARTE
    2. POST /api/cartes/acheter/ avec moyen, téléphone et référence
       → carte « en_attente »
    3. Un responsable vérifie la réception et valide :
       POST /api/cartes/admin/{id}/valider/ → carte « active »
"""
import uuid

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import filters, status, viewsets
from rest_framework.decorators import (
    action, api_view, authentication_classes, permission_classes, throttle_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from django_filters.rest_framework import DjangoFilterBackend

from accounts.permissions import PeutValiderPaiements, PeutVoirPaiements
from cotisations.paytech_service import PaytechService

from .models import CarteMembre, OffreCarte, numero_paiement_pour, prix_pour
from .serializers import (
    ActivationSerializer, CarteAdminSerializer, CarteMembreSerializer,
    DeclarationPaiementCarteSerializer, OffreCarteSerializer,
    ValidationCarteSerializer, VerificationCarteSerializer,
)

PREFIXE_REF = 'CARTE-'


# ── Public ───────────────────────────────────────────────────

@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def offres_publiques(request):
    """GET /api/public/cartes/offres/ — Offres ouvertes à l'achat."""
    offres = OffreCarte.objects.filter(est_active=True)
    return Response(OffreCarteSerializer(offres, many=True).data)


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def verifier_carte(request, code):
    """GET /api/public/cartes/verifier/{code_verification}/ — Cible du QR code."""
    carte = get_object_or_404(
        CarteMembre.objects.select_related('membre__cellule', 'offre')
                           .exclude(membre__isnull=True)
                           .exclude(statut=CarteMembre.Statut.EN_ATTENTE),
        code_verification=code,
    )
    return Response(VerificationCarteSerializer(carte, context={'request': request}).data)


# ── Membre ───────────────────────────────────────────────────

def _carte_active_existante(membre, annee):
    return CarteMembre.objects.filter(
        membre=membre, annee=annee, statut=CarteMembre.Statut.ACTIVE
    ).first()


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def mes_cartes(request):
    """GET /api/cartes/mes-cartes/ — Cartes du membre connecté (plus récente d'abord)."""
    cartes = CarteMembre.objects.filter(membre=request.user) \
                                .exclude(statut=CarteMembre.Statut.ANNULEE) \
                                .select_related('offre', 'membre__cellule')
    return Response(CarteMembreSerializer(cartes, many=True, context={'request': request}).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def acheter_carte(request):
    """
    POST /api/cartes/acheter/
    En ligne : { "offre": <id>, "moyen": "Wave" | "Orange Money" | "Free Money" }
    Manuel   : { "offre": <id>, "moyen": "wave" | "orange_money" | "free_money" | "especes",
                 "telephone_paiement": "77…", "reference_transaction": "…" }
    """
    from cotisations.views import _moyen_vers_choix

    offre = OffreCarte.objects.filter(pk=request.data.get('offre'), est_active=True).first()
    if offre is None:
        return Response({'error': "Cette offre de carte n'est pas disponible."},
                        status=status.HTTP_400_BAD_REQUEST)

    membre = request.user
    existante = _carte_active_existante(membre, offre.annee)
    if existante:
        return Response(
            {'error': f"Vous avez déjà une carte active pour {offre.annee} ({existante.numero})."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not settings.PAIEMENT_EN_LIGNE_ACTIF:
        return _declarer_paiement_carte(request, offre)

    moyen = request.data.get('moyen', 'Wave, Orange Money, Free Money')

    # Une tentative abandonnée sur Paytech laisse une carte « en_attente » :
    # on l'annule plutôt que d'accumuler des cartes fantômes.
    CarteMembre.objects.filter(
        membre=membre, offre=offre, statut=CarteMembre.Statut.EN_ATTENTE
    ).update(statut=CarteMembre.Statut.ANNULEE)

    carte = CarteMembre.objects.create(
        offre=offre, membre=membre, annee=offre.annee,
        origine=CarteMembre.Origine.EN_LIGNE,
        statut=CarteMembre.Statut.EN_ATTENTE,
        montant=prix_pour(offre, membre), moyen=_moyen_vers_choix(moyen),
    )
    ref = f'{PREFIXE_REF}{carte.pk}-{uuid.uuid4().hex[:8].upper()}'
    carte.reference_transaction = ref
    carte.save(update_fields=['reference_transaction'])

    result = PaytechService.demander_paiement(
        item_name=f'{offre.libelle} {offre.annee}',
        item_price=carte.montant,
        ref_command=ref,
        custom_field={'carte_id': carte.pk, 'membre_id': membre.id, 'ref': ref},
        payment_method=moyen,
        membre=membre,
        success_url=f'{settings.WEB_BASE_URL}/carte-membre/succes?ref={ref}',
        cancel_url=f'{settings.WEB_BASE_URL}/carte-membre?annule=1',
    )

    if result.get('success') == 1:
        return Response({'redirect_url': result['redirect_url'], 'ref': ref, 'carte_id': carte.pk})

    carte.delete()
    return Response({'error': result.get('message', 'Erreur Paytech')},
                    status=status.HTTP_502_BAD_GATEWAY)


def _declarer_paiement_carte(request, offre):
    """Paiement envoyé hors ligne : la carte attend la validation d'un responsable."""
    membre = request.user
    serializer = DeclarationPaiementCarteSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    with transaction.atomic():
        # Verrou sur le membre : deux clics rapprochés ne créent qu'une demande.
        type(membre).objects.select_for_update().filter(pk=membre.pk).first()
        en_attente = CarteMembre.objects.filter(
            membre=membre, offre=offre, statut=CarteMembre.Statut.EN_ATTENTE
        ).first()
        if en_attente:
            return Response(
                {'error': "Votre paiement est déjà enregistré et attend la validation "
                          f"d'un responsable ({en_attente.numero})."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        carte = CarteMembre.objects.create(
            offre=offre, membre=membre, annee=offre.annee,
            origine=CarteMembre.Origine.EN_LIGNE,
            statut=CarteMembre.Statut.EN_ATTENTE,
            montant=prix_pour(offre, membre),
            numero_destinataire=numero_paiement_pour(membre),
            **serializer.validated_data,
        )

    return Response(
        CarteMembreSerializer(carte, context={'request': request}).data,
        status=status.HTTP_201_CREATED,
    )


class ActivationThrottle(ScopedRateThrottle):
    scope = 'activation_carte'


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@throttle_classes([ActivationThrottle])
def activer_carte(request):
    """
    POST /api/cartes/activer/
    Body : { "numero": "MTC-2027-00012", "code_activation": "K7PQ3XMA" }
    Rattache une carte physique (achetée auprès d'un responsable) au compte.
    """
    serializer = ActivationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    numero = serializer.validated_data['numero']
    code   = serializer.validated_data['code_activation']

    with transaction.atomic():
        carte = CarteMembre.objects.select_for_update().filter(
            numero=numero, origine=CarteMembre.Origine.PHYSIQUE
        ).first()

        # Même message pour « numéro inconnu » et « mauvais code » : on ne
        # confirme pas l'existence d'un numéro à qui essaie au hasard.
        if carte is None or carte.code_activation != code:
            return Response({'error': "Numéro de carte ou code d'activation incorrect."},
                            status=status.HTTP_400_BAD_REQUEST)

        if carte.statut != CarteMembre.Statut.DISPONIBLE:
            deja_mienne = carte.membre_id == request.user.id
            return Response(
                {'error': "Cette carte est déjà activée sur votre compte." if deja_mienne
                 else "Cette carte a déjà été activée. Contactez un responsable."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        existante = _carte_active_existante(request.user, carte.annee)
        if existante:
            return Response(
                {'error': f"Vous avez déjà une carte active pour {carte.annee} ({existante.numero})."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        carte.activer(membre=request.user)

    return Response(CarteMembreSerializer(carte, context={'request': request}).data)


# ── Administration ───────────────────────────────────────────

class CarteAdminViewSet(viewsets.ReadOnlyModelViewSet):
    """
    GET /api/cartes/admin/          — Toutes les cartes (filtres : statut, origine, annee, offre)
    GET /api/cartes/admin/stats/    — Compteurs du tableau de bord
    POST /api/cartes/admin/{id}/valider/ — { "statut": "valide" | "rejete", "note": "" }
    """
    serializer_class   = CarteAdminSerializer
    permission_classes = [PeutVoirPaiements]
    filter_backends    = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields   = ['statut', 'origine', 'annee', 'offre']
    search_fields      = ['numero', 'membre__first_name', 'membre__last_name',
                          'membre__email', 'membre__telephone', 'reference_transaction']

    def get_queryset(self):
        user = self.request.user
        qs = CarteMembre.objects.select_related('offre', 'membre__cellule')
        if user.role != 'super_admin':
            # Un admin de cellule voit les cartes de ses membres, plus le stock
            # de cartes physiques non attribuées.
            qs = qs.filter(Q(membre__cellule=user.cellule) | Q(membre__isnull=True))
        return qs

    @action(detail=True, methods=['post'], permission_classes=[PeutValiderPaiements])
    def valider(self, request, pk=None):
        serializer = ValidationCarteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        decision = serializer.validated_data['statut']

        with transaction.atomic():
            carte = get_object_or_404(
                self.get_queryset().select_for_update(of=('self',)), pk=pk
            )
            if carte.statut != CarteMembre.Statut.EN_ATTENTE or carte.membre is None:
                return Response({'error': "Cette carte n'attend pas de validation."},
                                status=status.HTTP_400_BAD_REQUEST)

            if decision == 'valide':
                existante = _carte_active_existante(carte.membre, carte.annee)
                if existante:
                    return Response(
                        {'error': f"Ce membre a déjà une carte active pour {carte.annee} "
                                  f"({existante.numero})."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                carte.statut = CarteMembre.Statut.ACTIVE
                carte.date_activation = timezone.now()
            else:
                carte.statut = CarteMembre.Statut.ANNULEE
            carte.valide_par = request.user
            carte.note = serializer.validated_data.get('note', '')
            carte.save()

        return Response(CarteAdminSerializer(carte, context={'request': request}).data)

    @action(detail=False, methods=['get'])
    def stats(self, request):
        qs = self.get_queryset()
        annee = request.query_params.get('annee')
        if annee:
            qs = qs.filter(annee=annee)
        actives = qs.filter(statut=CarteMembre.Statut.ACTIVE)
        agregat = actives.aggregate(
            nb_actives=Count('id'),
            nb_en_ligne=Count('id', filter=Q(origine=CarteMembre.Origine.EN_LIGNE)),
            nb_physiques=Count('id', filter=Q(origine=CarteMembre.Origine.PHYSIQUE)),
            encaisse_en_ligne=Sum('montant', filter=Q(origine=CarteMembre.Origine.EN_LIGNE)),
        )
        return Response({
            **agregat,
            'encaisse_en_ligne': agregat['encaisse_en_ligne'] or 0,
            'nb_physiques_disponibles': qs.filter(statut=CarteMembre.Statut.DISPONIBLE).count(),
            'nb_en_attente': qs.filter(statut=CarteMembre.Statut.EN_ATTENTE).count(),
        })


# ── IPN Paytech (appelé depuis cotisations.views.paytech_ipn) ─

def traiter_ipn_carte(type_event, ref_command, payment_method):
    from cotisations.views import _moyen_vers_choix

    carte = CarteMembre.objects.filter(reference_transaction=ref_command).first()
    if carte is None:
        return

    if type_event == 'sale_complete':
        if carte.statut != CarteMembre.Statut.ACTIVE:
            # Paiement reçu après une nouvelle tentative : l'ancienne carte a
            # été annulée entre-temps, mais l'argent est là, on l'honore.
            carte.activer(moyen=_moyen_vers_choix(payment_method, carte.moyen))
    elif type_event == 'sale_canceled':
        if carte.statut == CarteMembre.Statut.EN_ATTENTE:
            carte.statut = CarteMembre.Statut.ANNULEE
            carte.save(update_fields=['statut'])
