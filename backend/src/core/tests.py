from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from .fields import ReseauxFormField, normaliser_reseaux
from .models import Country, CountryGateway, PaymentGateway


def make_country(**kwargs):
    defaults = dict(
        code="BJ", nom="Bénin", devise="XOF", taux_commission=12,
        retrait_minimum=1000, reseaux=["MTN", "MOOV", "CELTIIS"],
    )
    defaults.update(kwargs)
    return Country.objects.create(**defaults)


def make_gateway(provider, is_active=True):
    return PaymentGateway.objects.create(provider=provider, nom=provider.title(), is_active=is_active)


class ReseauxFieldTests(TestCase):
    def test_normalisation(self):
        self.assertEqual(normaliser_reseaux([" mtn", "Moov ", "MTN", ""]), ["MTN", "MOOV"])

    def test_saisie_texte_dans_l_admin(self):
        field = ReseauxFormField(required=False)
        self.assertEqual(field.clean("mtn, moov ,celtiis"), ["MTN", "MOOV", "CELTIIS"])
        self.assertEqual(field.clean(""), [])

    def test_code_invalide_refuse(self):
        country = make_country(reseaux=["MTN BENIN!"])
        with self.assertRaises(ValidationError):
            country.full_clean()


class CountryTests(TestCase):
    def test_pays_actif_sans_prestataire_refuse(self):
        country = make_country(is_active=True)
        with self.assertRaises(ValidationError) as ctx:
            country.full_clean()
        self.assertIn("is_active", ctx.exception.message_dict)

    def test_pays_actif_avec_prestataire_accepte(self):
        country = make_country()
        CountryGateway.objects.create(country=country, gateway=make_gateway("a"), reseaux=["MTN"])
        country.is_active = True
        country.full_clean()

    def test_retirer_un_reseau_encore_utilise_refuse(self):
        country = make_country()
        CountryGateway.objects.create(country=country, gateway=make_gateway("a"), reseaux=["MTN"])
        country.reseaux = ["MOOV"]
        with self.assertRaises(ValidationError) as ctx:
            country.full_clean()
        self.assertIn("reseaux", ctx.exception.message_dict)

    def test_reseaux_non_couverts(self):
        country = make_country()
        CountryGateway.objects.create(country=country, gateway=make_gateway("a"), reseaux=["MTN"])
        CountryGateway.objects.create(country=country, gateway=make_gateway("b", is_active=False), reseaux=["MOOV"])
        # MOOV : le seul prestataire qui le sert est coupé ; CELTIIS : personne.
        self.assertEqual(country.reseaux_non_couverts(), ["MOOV", "CELTIIS"])

    def test_plusieurs_prestataires_meme_reseau_par_priorite(self):
        country = make_country()
        a, b, c = make_gateway("a"), make_gateway("b"), make_gateway("c", is_active=False)
        CountryGateway.objects.create(country=country, gateway=a, reseaux=["MTN", "MOOV"], priorite=2)
        CountryGateway.objects.create(country=country, gateway=b, reseaux=["MTN"], priorite=1)
        CountryGateway.objects.create(country=country, gateway=c, reseaux=["MTN"], priorite=1)
        self.assertEqual(country.gateways_pour("mtn"), [b, a])  # c est coupé
        self.assertEqual(country.gateways_pour("MOOV"), [a])
        self.assertEqual(country.gateways_pour("CELTIIS"), [])


class CountryGatewayTests(TestCase):
    def test_reseau_hors_pays_refuse(self):
        country = make_country(reseaux=["MTN"])
        lien = CountryGateway(country=country, gateway=make_gateway("a"), reseaux=["MOOV"])
        with self.assertRaises(ValidationError):
            lien.full_clean()

    def test_reseaux_vides_refuse(self):
        lien = CountryGateway(country=make_country(), gateway=make_gateway("a"), reseaux=[])
        with self.assertRaises(ValidationError):
            lien.full_clean()

    def test_meme_prestataire_deux_fois_dans_un_pays_refuse(self):
        country, gateway = make_country(), make_gateway("a")
        CountryGateway.objects.create(country=country, gateway=gateway, reseaux=["MTN"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            CountryGateway.objects.create(country=country, gateway=gateway, reseaux=["MOOV"])

    def test_prestataire_utilise_ne_peut_pas_etre_supprime(self):
        country, gateway = make_country(), make_gateway("a")
        CountryGateway.objects.create(country=country, gateway=gateway, reseaux=["MTN"])
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            gateway.delete()
