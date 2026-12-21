"""
Branchement sur les annonces du module payments.

payments garantit « au moins une fois » : ces fonctions peuvent donc être
appelées plusieurs fois pour le même paiement. Elles sont idempotentes.

Le signal payment_refunded n'est volontairement PAS branché : le
remboursement doit écrire une écriture négative dans le cahier de compte, ce
qui n'est pas encore construit. Tant qu'il n'est pas branché, l'annonce
échoue et finit en anomalie visible, au lieu d'être oubliée en silence.
"""
from django.dispatch import receiver
from payments.signals import payment_confirmed, payment_expired, payment_failed

from . import services


@receiver(payment_confirmed, dispatch_uid="sales.payment_confirmed")
def on_payment_confirmed(sender, payment, **kwargs):
    services.confirm_order_payment(payment)


@receiver(payment_failed, dispatch_uid="sales.payment_failed")
def on_payment_failed(sender, payment, **kwargs):
    services.cancel_order_after_payment_end(payment)


@receiver(payment_expired, dispatch_uid="sales.payment_expired")
def on_payment_expired(sender, payment, **kwargs):
    services.cancel_order_after_payment_end(payment)
