from rest_framework.permissions import BasePermission


class IsSuperAdmin(BasePermission):
    """Seul le super admin peut accéder."""
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role == 'super_admin'


class IsAdminCellule(BasePermission):
    """Admin cellule, super admin ou membre du bureau."""
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        return request.user.role in [
            'super_admin', 'admin_cellule'
        ] or request.user.est_bureau


class IsAdminOrReadOnly(BasePermission):
    """Lecture pour tous les membres, écriture pour les admins."""
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return True
        return request.user.role in ['super_admin', 'admin_cellule']


class IsMembresMemeCellule(BasePermission):
    """Un membre ne peut voir que les membres de sa cellule (sauf admin)."""
    def has_permission(self, request, view):
        if not request.user.is_authenticated:
            return False
        if request.user.role in ['super_admin', 'admin_cellule']:
            return True
        return True  # filtrage fait dans le queryset

    def has_object_permission(self, request, view, obj):
        if request.user.role in ['super_admin', 'admin_cellule']:
            return True
        return obj.cellule == request.user.cellule


class IsAdmin(BasePermission):
    """
    Super admin ou admin cellule uniquement — sans le bureau.
    Pour les actes qui touchent la fiche d'un autre membre (ajout, statut,
    activation, migration) : l'app mobile ne les propose qu'aux admins.
    """
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.role in [
            'super_admin', 'admin_cellule'
        ]


class PeutVoirPaiements(BasePermission):
    """
    Listes de paiements et de cartes : super admin, admin de cellule
    (le secrétaire, en lecture) et trésorier de cellule.
    """
    def has_permission(self, request, view):
        u = request.user
        return u.is_authenticated and (
            u.role in ['super_admin', 'admin_cellule'] or u.est_tresorier)


class PeutValiderPaiements(BasePermission):
    """
    Valider ou rejeter un paiement : le trésorier de la cellule, qui vérifie
    la réception sur son téléphone, et le super admin en secours.
    """
    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.peut_valider_paiements
