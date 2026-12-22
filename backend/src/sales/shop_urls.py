from django.urls import path

from . import shop_views

app_name = "shop"

urlpatterns = [
    path("acheter/<uuid:zone_id>/", shop_views.zone_page, name="zone"),
    path("commande/", shop_views.find_order, name="find-order"),
    path("commande/<str:ref>/", shop_views.order_page, name="order"),
    path("commande/<str:ref>/simuler/", shop_views.simulate_payment, name="simulate"),
]
