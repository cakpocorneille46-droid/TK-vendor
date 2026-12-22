"""Noms de champs en anglais, sans perte de données."""
from django.db import migrations

NAMES = {
    "paymentgateway": {"nom": "name"},
    "country": {
        "nom": "name",
        "devise": "currency",
        "langue": "language",
        "reseaux": "networks",
        "taux_commission": "commission_rate",
        "retrait_minimum": "minimum_payout",
    },
    "countrygateway": {"reseaux": "networks", "priorite": "priority"},
}


class Migration(migrations.Migration):
    dependencies = [("core", "0002_countrygateway_alter_paymentgateway_options_and_more")]

    operations = [
        migrations.RenameField(model, old, new)
        for model, fields in NAMES.items()
        for old, new in fields.items()
    ]
