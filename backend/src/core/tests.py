from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from .fields import NetworksFormField, normalize_networks
from .models import Country, CountryGateway, PaymentGateway


def make_country(**kwargs):
    defaults = dict(
        code="BJ", name="Bénin", currency="XOF", commission_rate=12,
        minimum_payout=1000, networks=["MTN", "MOOV", "CELTIIS"],
    )
    defaults.update(kwargs)
    return Country.objects.create(**defaults)


def make_gateway(provider, is_active=True):
    return PaymentGateway.objects.create(provider=provider, name=provider.title(), is_active=is_active)


class NetworksFieldTests(TestCase):
    def test_normalisation(self):
        self.assertEqual(normalize_networks([" mtn", "Moov ", "MTN", ""]), ["MTN", "MOOV"])

    def test_saisie_texte_dans_l_admin(self):
        field = NetworksFormField(required=False)
        self.assertEqual(field.clean("mtn, moov ,celtiis"), ["MTN", "MOOV", "CELTIIS"])
        self.assertEqual(field.clean(""), [])

    def test_code_invalide_refuse(self):
        country = make_country(networks=["MTN BENIN!"])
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
        CountryGateway.objects.create(country=country, gateway=make_gateway("a"), networks=["MTN"])
        country.is_active = True
        country.full_clean()

    def test_retirer_un_reseau_encore_utilise_refuse(self):
        country = make_country()
        CountryGateway.objects.create(country=country, gateway=make_gateway("a"), networks=["MTN"])
        country.networks = ["MOOV"]
        with self.assertRaises(ValidationError) as ctx:
            country.full_clean()
        self.assertIn("networks", ctx.exception.message_dict)

    def test_reseaux_non_couverts(self):
        country = make_country()
        CountryGateway.objects.create(country=country, gateway=make_gateway("a"), networks=["MTN"])
        CountryGateway.objects.create(country=country, gateway=make_gateway("b", is_active=False), networks=["MOOV"])
        # MOOV : le seul prestataire qui le sert est coupé ; CELTIIS : personne.
        self.assertEqual(country.uncovered_networks(), ["MOOV", "CELTIIS"])

    def test_plusieurs_prestataires_meme_reseau_par_priorite(self):
        country = make_country()
        a, b, c = make_gateway("a"), make_gateway("b"), make_gateway("c", is_active=False)
        CountryGateway.objects.create(country=country, gateway=a, networks=["MTN", "MOOV"], priority=2)
        CountryGateway.objects.create(country=country, gateway=b, networks=["MTN"], priority=1)
        CountryGateway.objects.create(country=country, gateway=c, networks=["MTN"], priority=1)
        self.assertEqual(country.gateways_for("mtn"), [b, a])  # c est coupé
        self.assertEqual(country.gateways_for("MOOV"), [a])
        self.assertEqual(country.gateways_for("CELTIIS"), [])


class CountryGatewayTests(TestCase):
    def test_reseau_hors_pays_refuse(self):
        country = make_country(networks=["MTN"])
        link = CountryGateway(country=country, gateway=make_gateway("a"), networks=["MOOV"])
        with self.assertRaises(ValidationError):
            link.full_clean()

    def test_reseaux_vides_refuse(self):
        link = CountryGateway(country=make_country(), gateway=make_gateway("a"), networks=[])
        with self.assertRaises(ValidationError):
            link.full_clean()

    def test_meme_prestataire_deux_fois_dans_un_pays_refuse(self):
        country, gateway = make_country(), make_gateway("a")
        CountryGateway.objects.create(country=country, gateway=gateway, networks=["MTN"])
        with self.assertRaises(IntegrityError), transaction.atomic():
            CountryGateway.objects.create(country=country, gateway=gateway, networks=["MOOV"])

    def test_prestataire_utilise_ne_peut_pas_etre_supprime(self):
        country, gateway = make_country(), make_gateway("a")
        CountryGateway.objects.create(country=country, gateway=gateway, networks=["MTN"])
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            gateway.delete()
