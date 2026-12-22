from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("sales", "0001_initial")]

    operations = [
        migrations.AlterField("order", "zone_public_id", models.CharField(max_length=36)),
        migrations.AlterField("ledger", "zone_public_id", models.CharField(max_length=36)),
    ]
