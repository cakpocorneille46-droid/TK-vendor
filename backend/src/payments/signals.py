"""Signaux émis pour annoncer le résultat d'un paiement.

L'app métier s'y abonne sans que ce module la connaisse :

    from django.dispatch import receiver
    from payments.signals import payment_confirmed

    @receiver(payment_confirmed)
    def deliver_ticket(sender, payment, **kwargs):
        ...

ATTENTION : un résultat peut être annoncé plusieurs fois. Le module garantit
« au moins une fois », pas « exactement une fois » : si le serveur plante ou si
un récepteur échoue, l'annonce est refaite plus tard. Les récepteurs DOIVENT donc
être idempotents (ex. ne pas livrer un deuxième ticket pour la même commande).

Les anomalies (montant incorrect, référence inconnue, etc.) ne passent PAS par
des signaux : elles vivent uniquement dans la table Anomaly, que seul
l'administrateur du module examine.
"""
from django.dispatch import Signal

payment_confirmed = Signal()  # argent reçu
payment_failed = Signal()
payment_expired = Signal()
payment_refunded = Signal()

# Statut -> signal d'annonce. Les statuts absents (PENDING, UNKNOWN) ne sont pas annoncés.
# Les valeurs correspondent à Announcement.kind.
STATUS_SIGNALS = {
    "SUCCESS": payment_confirmed,
    "FAILED": payment_failed,
    "EXPIRED": payment_expired,
    "REFUNDED": payment_refunded,
}
