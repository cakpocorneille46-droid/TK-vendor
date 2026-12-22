"""Noms de champs et valeurs de statut en anglais, sans perte de données."""
from django.db import migrations, models
from django.db.models import F, Q
from django.db.models.functions import Lower

STATUSES = {"disponible": "available", "reserve": "reserved", "vendu": "sold"}


def _convert(apps, mapping):
    Ticket = apps.get_model("catalog", "Ticket")
    for old, new in mapping.items():
        Ticket.objects.filter(status=old).update(status=new)


def to_english(apps, schema_editor):
    _convert(apps, STATUSES)


def to_french(apps, schema_editor):
    _convert(apps, {new: old for old, new in STATUSES.items()})


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]

    operations = [
        # Contraintes et index citent les anciens noms : on les retire, on renomme, on les recrée.
        migrations.RemoveConstraint("wifizone", "wifizone_owner_nom_ci_unique"),
        migrations.RemoveConstraint("plan", "plan_duree_positive"),
        migrations.RemoveConstraint("plan", "plan_prix_positif"),
        migrations.RemoveConstraint("plan", "plan_zone_nom_ci_unique"),
        migrations.RemoveConstraint("plan", "plan_zone_duree_unique"),
        migrations.RemoveConstraint("ticket", "ticket_duree_positive"),
        migrations.RemoveConstraint("ticket", "ticket_vendu_ssi_livre"),
        migrations.RemoveIndex("ticket", "ticket_vente_idx"),
        migrations.AlterModelOptions("wifizone", {"ordering": ["name"], "verbose_name": "WiFi-zone", "verbose_name_plural": "WiFi-zones"}),
        migrations.AlterModelOptions("plan", {"ordering": ["duration", "price"], "verbose_name": "tarif", "verbose_name_plural": "tarifs"}),
        migrations.RenameField("wifizone", "nom", "name"),
        migrations.RenameField("plan", "nom", "name"),
        migrations.RenameField("plan", "duree_minutes", "duration"),
        migrations.RenameField("plan", "prix", "price"),
        migrations.RenameField("ticket", "duree_minutes", "duration"),
        migrations.RenameField("ticket", "statut", "status"),
        migrations.AlterField(
            "ticket",
            "status",
            models.CharField(
                choices=[("available", "Disponible"), ("reserved", "Réservé"), ("sold", "Vendu")],
                default="available",
                max_length=10,
            ),
        ),
        migrations.RunPython(to_english, to_french),
        migrations.AddConstraint("wifizone", models.UniqueConstraint(F("owner"), Lower("name"), name="wifizone_owner_name_ci_unique")),
        migrations.AddConstraint("plan", models.CheckConstraint(condition=Q(duration__gt=0), name="plan_duration_positive")),
        migrations.AddConstraint("plan", models.CheckConstraint(condition=Q(price__gt=0), name="plan_price_positive")),
        migrations.AddConstraint("plan", models.UniqueConstraint(F("zone"), Lower("name"), name="plan_zone_name_ci_unique")),
        migrations.AddConstraint("plan", models.UniqueConstraint(F("zone"), F("duration"), name="plan_zone_duration_unique")),
        migrations.AddConstraint("ticket", models.CheckConstraint(condition=Q(duration__gt=0), name="ticket_duration_positive")),
        migrations.AddConstraint(
            "ticket",
            models.CheckConstraint(
                condition=Q(status="sold", delivered_at__isnull=False)
                | (~Q(status="sold") & Q(delivered_at__isnull=True)),
                name="ticket_sold_iff_delivered",
            ),
        ),
        migrations.AddIndex("ticket", models.Index(fields=["zone", "duration", "status", "is_active"], name="ticket_sale_idx")),
    ]
