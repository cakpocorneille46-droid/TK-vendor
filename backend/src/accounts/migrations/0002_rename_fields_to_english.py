"""Noms de champs en anglais, sans perte de données."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [
        migrations.RenameField("userprofile", "nom", "last_name"),
        migrations.RenameField("userprofile", "prenom", "first_name"),
        migrations.RenameField("userprofile", "telephone", "phone"),
    ]
