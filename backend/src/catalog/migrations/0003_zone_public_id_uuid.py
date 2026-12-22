"""L'identifiant public d'une zone devient un UUID.

Les commandes et le cahier de compte gardent une copie de cet identifiant :
elle est mise à jour en même temps, pour que l'historique reste rattaché.
"""
import uuid

from django.db import migrations, models


def assign_uuids(apps, schema_editor):
    WiFiZone = apps.get_model("catalog", "WifiZone")
    copies = [apps.get_model("sales", name) for name in ("Order", "Ledger")]
    for zone in WiFiZone.objects.all():
        zone.new_public_id = uuid.uuid4()
        zone.save(update_fields=["new_public_id"])
        for model in copies:
            model.objects.filter(zone_public_id=zone.public_id).update(
                zone_public_id=str(zone.new_public_id)
            )


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0002_rename_fields_to_english"),
        ("sales", "0002_zone_public_id_length"),
    ]

    operations = [
        migrations.AddField("wifizone", "new_public_id", models.UUIDField(null=True)),
        migrations.RunPython(assign_uuids, migrations.RunPython.noop),
        migrations.RemoveField("wifizone", "public_id"),
        migrations.RenameField("wifizone", "new_public_id", "public_id"),
        migrations.AlterField(
            "wifizone",
            "public_id",
            models.UUIDField(
                default=uuid.uuid4, unique=True, editable=False,
                help_text="Identifiant visible dans l'adresse du bouton d'achat.",
                verbose_name="identifiant public",
            ),
        ),
    ]
