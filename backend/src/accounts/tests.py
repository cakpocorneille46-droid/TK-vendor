import atexit
import shutil
import tempfile
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, APITestCase, force_authenticate
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import PUBLIC_ID_ALPHABET, PUBLIC_ID_LENGTH, UserProfile
from accounts.permissions import IsProfileComplete
from accounts.serializers import UserProfileSerializer
from accounts.services import (
    check_profile_completion,
    get_user_country,
    country_is_locked,
    resend_verification_code,
    revoke_all_sessions,
    send_verification_code,
    verify_code,
)

User = get_user_model()

AUTH = "/api/v1/accounts/auth/"
PROFILE = "/api/v1/accounts/profile/"

# Données de base d'un pays de test (le code et le nom sont passés à make_country).
COUNTRY_DATA = {"currency": "XOF", "networks": ["MTN"], "commission_rate": "12.00", "minimum_payout": 1000}

PASSWORD = "StrongPass123!"

MEDIA_TEST_ROOT = tempfile.mkdtemp(prefix="accounts_tests_media_")
atexit.register(shutil.rmtree, MEDIA_TEST_ROOT, ignore_errors=True)


def make_country(code="BJ", name="Bénin", is_active=True):
    """Un pays de test. Actif par défaut : il a alors forcément une passerelle."""
    Country = apps.get_model("core", "Country")
    Gateway = apps.get_model("core", "PaymentGateway")
    gateway = Gateway.objects.get_or_create(
        provider="test-gateway", defaults={"name": "Passerelle de test", "is_active": True}
    )[0]
    country = Country.objects.get_or_create(
        code=code, defaults={**COUNTRY_DATA, "name": name, "is_active": is_active}
    )[0]
    country.country_gateways.get_or_create(gateway=gateway, defaults={"networks": ["MTN"]})
    return country


def make_png(name="photo.png"):
    buffer = BytesIO()
    Image.new("RGB", (4, 4), "red").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def complete_profile(user):
    profile = user.profile
    profile.country = make_country()
    profile.last_name = "Kossou"
    profile.first_name = "Ama"
    profile.phone = "+22997000000"
    profile.save()


@override_settings(MEDIA_ROOT=MEDIA_TEST_ROOT)
class BaseAPITestCase(APITestCase):
    def setUp(self):
        cache.clear()
        self.country = make_country()

    def make_user(self, email="owner@test.com", verified=True, complete=False, password=PASSWORD):
        user = User.objects.create_user(email=email, password=password)
        if verified:
            user.is_verify = True
            user.save(update_fields=["is_verify"])
        if complete:
            complete_profile(user)
        return user

    def authenticate(self, user):
        access = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    def register_payload(self, **overrides):
        payload = {"email": "new@test.com", "password": PASSWORD}
        payload.update(overrides)
        return payload


# ─── Modèles et signaux ──────────────────────────────────────────────────

class ModelTests(BaseAPITestCase):
    def test_profile_created_automatically_and_empty(self):
        user = self.make_user()
        profile = user.profile
        self.assertEqual((profile.last_name, profile.first_name, profile.phone), ("", "", ""))
        self.assertIsNone(profile.country)
        self.assertFalse(profile.photo)

    def test_profile_id_format(self):
        profile = self.make_user().profile
        self.assertEqual(len(profile.profile_id), PUBLIC_ID_LENGTH)
        self.assertTrue(all(c in PUBLIC_ID_ALPHABET for c in profile.profile_id))

    def test_profile_ids_are_unique(self):
        a = self.make_user("a@test.com").profile.profile_id
        b = self.make_user("b@test.com").profile.profile_id
        self.assertNotEqual(a, b)

    def test_alphabet_has_no_ambiguous_characters(self):
        for char in "0O1I":
            self.assertNotIn(char, PUBLIC_ID_ALPHABET)

    def test_user_can_exist_without_country(self):
        # Le pays est renseigné plus tard, dans le profil : la base ne l'exige pas.
        user = User.objects.create_user(email="nopays@test.com", password=PASSWORD)
        self.assertIsNone(user.profile.country)

    def test_user_has_no_country_field(self):
        self.assertFalse(hasattr(User, "country"))

    def test_superuser_without_country_allowed_and_verified(self):
        admin = User.objects.create_superuser(email="admin@test.com", password=PASSWORD)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_verify)
        self.assertIsNone(admin.profile.country)
        self.assertTrue(UserProfile.objects.filter(user=admin).exists())


# ─── Inscription ─────────────────────────────────────────────────────────

class PasswordValidationTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        patcher = patch("accounts.services.send_otp", return_value="123456")
        patcher.start()
        self.addCleanup(patcher.stop)

    def register(self, password):
        return self.client.post(
            AUTH + "register/", self.register_payload(password=password), format="json"
        )

    def test_password_too_short(self):
        resp = self.register("Short1!")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("8", str(resp.data))

    def test_password_no_uppercase(self):
        resp = self.register("lowercase123!")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("majuscule", str(resp.data))

    def test_password_no_lowercase(self):
        resp = self.register("UPPERCASE123!")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("minuscule", str(resp.data))

    def test_password_no_digit(self):
        resp = self.register("NoDigitPass!")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("chiffre", str(resp.data))

    def test_password_no_special_char(self):
        resp = self.register("NoSpecial123")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("spécial", str(resp.data))

    def test_long_password_accepted(self):
        self.assertEqual(self.register("VeryLongPassword123!").status_code, 201)

    def test_valid_password_accepted(self):
        self.assertEqual(self.register("ValidPass123!").status_code, 201)


class RegisterTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        patcher = patch("accounts.services.send_otp", return_value="123456")
        self.mock_send_otp = patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, **overrides):
        return self.client.post(
            AUTH + "register/", self.register_payload(**overrides), format="json"
        )

    def test_register_creates_unverified_user_without_country(self):
        resp = self.post()
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(resp.data["email_sent"])
        user = User.objects.get(email="new@test.com")
        self.assertFalse(user.is_verify)
        self.assertIsNone(user.profile.country)

    def test_register_creates_empty_profile(self):
        self.post()
        profile = User.objects.get(email="new@test.com").profile
        self.assertFalse(check_profile_completion(profile.user)["is_complete"])

    def test_register_does_not_ask_for_country(self):
        self.assertNotIn("country", self.register_payload())
        self.assertEqual(self.post().status_code, 201)

    def test_register_ignores_country_if_sent(self):
        self.assertEqual(self.post(country=self.country.pk).status_code, 201)
        self.assertIsNone(User.objects.get(email="new@test.com").profile.country)

    def test_register_rejects_duplicate_email_ignoring_case(self):
        self.assertEqual(self.post(email="dup@test.com").status_code, 201)
        resp = self.post(email="DUP@test.com")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("email", resp.data)

    def test_register_normalizes_email_to_lowercase(self):
        self.post(email="MiXed@Test.com")
        self.assertTrue(User.objects.filter(email="mixed@test.com").exists())

    def test_register_keeps_account_when_email_fails(self):
        self.mock_send_otp.return_value = None
        resp = self.post()
        self.assertEqual(resp.status_code, 201)
        self.assertFalse(resp.data["email_sent"])
        user = User.objects.get(email="new@test.com")
        self.assertTrue(user.is_active)

    def test_register_keeps_account_when_email_raises(self):
        self.mock_send_otp.side_effect = RuntimeError("smtp down")
        resp = self.post()
        self.assertEqual(resp.status_code, 201)
        self.assertFalse(resp.data["email_sent"])
        self.assertTrue(User.objects.get(email="new@test.com").is_active)


# ─── Vérification de l'email ─────────────────────────────────────────────

class VerifyTests(BaseAPITestCase):
    @patch("accounts.services.verify_otp")
    def test_verify_code_sets_is_verify_true(self, mock_verify_otp):
        mock_verify_otp.return_value = (True, None)
        user = self.make_user(verified=False)

        success, _ = verify_code(user, "123456")

        mock_verify_otp.assert_called_once_with("email", user.email, "123456")
        self.assertTrue(success)
        user.refresh_from_db()
        self.assertTrue(user.is_verify)

    @patch("accounts.services.verify_otp")
    def test_verify_code_failure_leaves_user_unverified(self, mock_verify_otp):
        mock_verify_otp.return_value = (False, "Code incorrect.")
        user = self.make_user(verified=False)

        success, error = verify_code(user, "000000")

        self.assertFalse(success)
        self.assertEqual(error, "Code incorrect.")
        user.refresh_from_db()
        self.assertFalse(user.is_verify)

    @patch("accounts.services.verify_otp")
    def test_verify_endpoint_redirects_to_profile_when_incomplete(self, mock_verify_otp):
        mock_verify_otp.return_value = (True, None)
        user = self.make_user(verified=False)

        resp = self.client.post(
            AUTH + "verify/", {"email": user.email, "code": "123456"}, format="json"
        )

        self.assertEqual(resp.status_code, 200)
        self.assertIn("access", resp.data)
        self.assertIn("refresh", resp.data)
        self.assertEqual(resp.data["redirect"], "/profile/setup")
        self.assertFalse(resp.data["profile_status"]["is_complete"])

    @patch("accounts.services.verify_otp")
    def test_verify_endpoint_redirects_to_dashboard_when_complete(self, mock_verify_otp):
        mock_verify_otp.return_value = (True, None)
        user = self.make_user(verified=False, complete=True)

        resp = self.client.post(
            AUTH + "verify/", {"email": user.email, "code": "123456"}, format="json"
        )

        self.assertEqual(resp.data["redirect"], "/dashboard")

    @patch("accounts.services.verify_otp")
    def test_verify_endpoint_wrong_code(self, mock_verify_otp):
        mock_verify_otp.return_value = (False, "Code incorrect.")
        user = self.make_user(verified=False)

        resp = self.client.post(
            AUTH + "verify/", {"email": user.email, "code": "000000"}, format="json"
        )

        self.assertEqual(resp.status_code, 400)
        self.assertNotIn("access", resp.data)

    def test_verify_endpoint_unknown_email_is_generic(self):
        resp = self.client.post(
            AUTH + "verify/", {"email": "ghost@test.com", "code": "123456"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["error"], "Code invalide ou expiré.")

    def test_verify_rejects_non_digit_code(self):
        resp = self.client.post(
            AUTH + "verify/", {"email": "a@test.com", "code": "12ab56"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

    @patch("accounts.services.check_resend_rate_limit", return_value=True)
    @patch("accounts.services.send_otp", return_value="123456")
    def test_resend_code_sends_for_unverified_user(self, mock_send_otp, _rate):
        user = self.make_user(verified=False)
        resp = self.client.post(AUTH + "resend_code/", {"email": user.email}, format="json")
        self.assertEqual(resp.status_code, 200)
        mock_send_otp.assert_called_once()

    @patch("accounts.services.check_resend_rate_limit", return_value=True)
    @patch("accounts.services.send_otp", return_value="123456")
    def test_resend_code_is_silent_for_unknown_or_verified(self, mock_send_otp, _rate):
        verified = self.make_user("ok@test.com", verified=True)
        for email in ("ghost@test.com", verified.email):
            resp = self.client.post(AUTH + "resend_code/", {"email": email}, format="json")
            self.assertEqual(resp.status_code, 200)
        mock_send_otp.assert_not_called()

    @patch("accounts.services.check_resend_rate_limit", return_value=False)
    def test_resend_code_rate_limited(self, _rate):
        user = self.make_user(verified=False)
        success, message = resend_verification_code(user)
        self.assertFalse(success)
        self.assertIn("60", message)

        resp = self.client.post(AUTH + "resend_code/", {"email": user.email}, format="json")
        self.assertEqual(resp.status_code, 429)


# ─── Connexion ───────────────────────────────────────────────────────────

class LoginTests(BaseAPITestCase):
    @patch("accounts.services.send_otp", return_value="123456")
    def test_login_unverified_is_blocked_and_resends_code(self, mock_send_otp):
        user = self.make_user(verified=False)
        resp = self.client.post(
            AUTH + "login/", {"email": user.email, "password": PASSWORD}, format="json"
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["redirect"], "/verify-email")
        self.assertEqual(resp.data["email"], user.email)
        self.assertNotIn("access", resp.data)
        mock_send_otp.assert_called_once()

    def test_login_incomplete_profile_redirects_to_profile(self):
        user = self.make_user()
        resp = self.client.post(
            AUTH + "login/", {"email": user.email, "password": PASSWORD}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("access", resp.data)
        self.assertEqual(resp.data["redirect"], "/profile/setup")

    def test_login_complete_profile_redirects_to_dashboard(self):
        user = self.make_user(complete=True)
        resp = self.client.post(
            AUTH + "login/", {"email": user.email, "password": PASSWORD}, format="json"
        )
        self.assertEqual(resp.data["redirect"], "/dashboard")

    def test_login_ignores_email_case(self):
        user = self.make_user(complete=True)
        resp = self.client.post(
            AUTH + "login/", {"email": user.email.upper(), "password": PASSWORD}, format="json"
        )
        self.assertEqual(resp.status_code, 200)

    def test_login_wrong_password(self):
        user = self.make_user()
        resp = self.client.post(
            AUTH + "login/", {"email": user.email, "password": "Wrong123!"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

    def test_login_unknown_email_same_error_as_wrong_password(self):
        user = self.make_user()
        wrong = self.client.post(
            AUTH + "login/", {"email": user.email, "password": "Wrong123!"}, format="json"
        )
        unknown = self.client.post(
            AUTH + "login/", {"email": "ghost@test.com", "password": "Wrong123!"}, format="json"
        )
        self.assertEqual(wrong.data, unknown.data)

    def test_logout_blacklists_refresh_token(self):
        user = self.make_user()
        refresh = RefreshToken.for_user(user)
        self.authenticate(user)

        resp = self.client.post(AUTH + "logout/", {"refresh": str(refresh)}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(BlacklistedToken.objects.filter(token__user=user).exists())

        again = self.client.post(AUTH + "logout/", {"refresh": str(refresh)}, format="json")
        self.assertEqual(again.status_code, 400)

    def test_logout_requires_auth(self):
        resp = self.client.post(AUTH + "logout/", {"refresh": "x"}, format="json")
        self.assertIn(resp.status_code, (401, 403))


# ─── Profil obligatoire ──────────────────────────────────────────────────

class ProtectedView(APIView):
    """Vue factice qui simule n'importe quel endpoint du reste de l'application."""

    permission_classes = [IsAuthenticated, IsProfileComplete]

    def get(self, request):
        return Response({"ok": True})


class ProfileGateTests(BaseAPITestCase):
    def call(self, user=None):
        request = APIRequestFactory().get("/protected/")
        if user is not None:
            force_authenticate(request, user=user)
        return ProtectedView.as_view()(request)

    def test_anonymous_refused(self):
        self.assertIn(self.call().status_code, (401, 403))

    def test_incomplete_profile_refused(self):
        self.assertEqual(self.call(self.make_user()).status_code, 403)

    def test_partially_filled_profile_refused(self):
        user = self.make_user()
        user.profile.last_name = "Kossou"
        user.profile.save()
        self.assertEqual(self.call(user).status_code, 403)

    def test_complete_profile_allowed(self):
        self.assertEqual(self.call(self.make_user(complete=True)).status_code, 200)

    def test_unverified_user_refused_even_if_complete(self):
        user = self.make_user(verified=False, complete=True)
        self.assertEqual(self.call(user).status_code, 403)

    def test_staff_exempt(self):
        admin = User.objects.create_superuser(email="admin@test.com", password=PASSWORD)
        self.assertEqual(self.call(admin).status_code, 200)

    def test_completion_does_not_require_photo(self):
        user = self.make_user(complete=True)
        self.assertFalse(user.profile.photo)
        self.assertTrue(check_profile_completion(user)["is_complete"])

    def test_completion_reports_missing_fields(self):
        user = self.make_user()
        user.profile.last_name = "Kossou"
        user.profile.save()
        result = check_profile_completion(user)
        self.assertFalse(result["is_complete"])
        self.assertEqual(set(result["missing_fields"]), {"first_name", "phone", "country"})
        self.assertEqual(result["completion_percentage"], 25)

    def test_profile_without_country_is_incomplete(self):
        user = self.make_user(complete=True)
        user.profile.country = None
        user.profile.save()
        result = check_profile_completion(user)
        self.assertFalse(result["is_complete"])
        self.assertEqual(result["missing_fields"], ["country"])
        self.assertEqual(self.call(user).status_code, 403)


# ─── Profil ──────────────────────────────────────────────────────────────

class ProfileTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user()
        self.authenticate(self.user)

    def test_profile_requires_auth(self):
        self.client.credentials()
        self.assertIn(self.client.get(PROFILE + "me/").status_code, (401, 403))

    def test_incomplete_profile_can_still_reach_profile_endpoint(self):
        resp = self.client.get(PROFILE + "me/")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data["profile_status"]["is_complete"])
        self.assertEqual(resp.data["redirect"], "/profile/setup")
        self.assertEqual(resp.data["profile"]["profile_id"], self.user.profile.profile_id)
        self.assertIsNone(resp.data["profile"]["photo_url"])

    def test_partial_update_keeps_profile_incomplete(self):
        resp = self.client.patch(PROFILE + "me/", {"last_name": "Kossou"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data["profile_status"]["is_complete"])
        self.assertEqual(resp.data["redirect"], "/profile/setup")

    def test_full_update_completes_profile(self):
        resp = self.client.patch(
            PROFILE + "me/",
            {
                "last_name": "Kossou",
                "first_name": "Ama",
                "phone": "+229 97 00 00 00",
                "country": self.country.pk,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["profile_status"]["is_complete"])
        self.assertEqual(resp.data["redirect"], "/dashboard")
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.phone, "+22997000000")

    def test_country_can_be_set_in_profile(self):
        resp = self.client.patch(PROFILE + "me/", {"country": self.country.pk}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.country, self.country)
        self.assertEqual(resp.data["profile"]["country"], self.country.pk)

    def test_unknown_country_rejected(self):
        resp = self.client.patch(PROFILE + "me/", {"country": 999999}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("country", resp.data)

    def test_country_cannot_be_removed(self):
        self.client.patch(PROFILE + "me/", {"country": self.country.pk}, format="json")
        resp = self.client.patch(PROFILE + "me/", {"country": None}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("country", resp.data)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.country, self.country)

    def test_country_user_data_comes_from_profile(self):
        self.client.patch(PROFILE + "me/", {"country": self.country.pk}, format="json")
        resp = self.client.get(PROFILE + "me/")
        self.assertEqual(resp.data["user"]["country"], self.country.pk)

    def test_country_change_allowed_while_not_locked(self):
        other = make_country("TG", "Togo")
        self.client.patch(PROFILE + "me/", {"country": self.country.pk}, format="json")
        resp = self.client.patch(PROFILE + "me/", {"country": other.pk}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.country, other)

    def test_country_change_refused_once_locked(self):
        other = make_country("TG", "Togo")
        self.client.patch(PROFILE + "me/", {"country": self.country.pk}, format="json")
        with patch("accounts.serializers.country_is_locked", return_value=True):
            resp = self.client.patch(PROFILE + "me/", {"country": other.pk}, format="json")
            same = self.client.patch(PROFILE + "me/", {"country": self.country.pk}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("country", resp.data)
        # Renvoyer le pays déjà enregistré n'est pas un changement.
        self.assertEqual(same.status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.country, self.country)

    def test_inactive_country_is_rejected(self):
        inactive = make_country("NE", "Niger", is_active=False)
        resp = self.client.patch(PROFILE + "me/", {"country": inactive.pk}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("country", resp.data)
        self.user.profile.refresh_from_db()
        self.assertIsNone(self.user.profile.country)

    def test_current_country_still_accepted_after_deactivation(self):
        self.client.patch(PROFILE + "me/", {"country": self.country.pk}, format="json")
        self.country.is_active = False
        self.country.save()
        resp = self.client.patch(
            PROFILE + "me/", {"country": self.country.pk, "last_name": "Kossou"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)

    def test_deactivated_country_cannot_be_chosen_by_someone_else(self):
        self.country.is_active = False
        self.country.save()
        resp = self.client.patch(PROFILE + "me/", {"country": self.country.pk}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_invalid_phone_rejected(self):
        resp = self.client.patch(PROFILE + "me/", {"phone": "abc"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("phone", resp.data)

    def test_profile_id_cannot_be_modified(self):
        original = self.user.profile.profile_id
        self.client.patch(PROFILE + "me/", {"profile_id": "HACKED12"}, format="json")
        self.user.profile.refresh_from_db()
        self.assertEqual(self.user.profile.profile_id, original)

    def test_status_endpoint(self):
        resp = self.client.get(PROFILE + "status/")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.data["is_complete"])

    def test_photo_upload_valid_image(self):
        resp = self.client.patch(PROFILE + "me/", {"photo": make_png()}, format="multipart")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data["profile"]["photo_url"])

    def test_photo_rejects_non_image(self):
        fake = SimpleUploadedFile("fake.png", b"not an image", content_type="image/png")
        resp = self.client.patch(PROFILE + "me/", {"photo": fake}, format="multipart")
        self.assertEqual(resp.status_code, 400)

    def test_photo_size_limit(self):
        too_big = SimpleNamespace(size=6 * 1024 * 1024, content_type="image/png")
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            UserProfileSerializer().validate_photo(too_big)

    def test_photo_format_limit(self):
        from rest_framework.exceptions import ValidationError
        gif = SimpleNamespace(size=1024, content_type="image/gif")
        with self.assertRaises(ValidationError):
            UserProfileSerializer().validate_photo(gif)

    def test_replaced_photo_is_deleted_from_storage(self):
        profile = self.user.profile
        profile.photo.save("old.png", make_png("old.png"), save=True)
        old_name = profile.photo.name
        storage = profile.photo.storage
        self.assertTrue(storage.exists(old_name))

        with self.captureOnCommitCallbacks(execute=True):
            resp = self.client.patch(PROFILE + "me/", {"photo": make_png("new.png")}, format="multipart")
        self.assertEqual(resp.status_code, 200)

        self.assertFalse(storage.exists(old_name))
        profile.refresh_from_db()
        self.assertTrue(storage.exists(profile.photo.name))

    def test_photo_deleted_with_profile(self):
        profile = self.user.profile
        profile.photo.save("gone.png", make_png("gone.png"), save=True)
        name, storage = profile.photo.name, profile.photo.storage

        with self.captureOnCommitCallbacks(execute=True):
            profile.delete()

        self.assertFalse(storage.exists(name))


# ─── Mot de passe ────────────────────────────────────────────────────────

class PasswordManagementTests(BaseAPITestCase):
    @patch("accounts.services.send_otp", return_value="123456")
    def test_forgot_password_sends_code_without_leaking_user_id(self, mock_send_otp):
        user = self.make_user()
        resp = self.client.post(AUTH + "forgot_password/", {"email": user.email}, format="json")

        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("user_id", resp.data)
        call_args, call_kwargs = mock_send_otp.call_args
        self.assertEqual(call_args, ("email", user.email))
        self.assertEqual(call_kwargs["context"], "password_reset")

    @patch("accounts.services.send_otp", return_value="123456")
    def test_forgot_password_same_answer_for_unknown_email(self, mock_send_otp):
        known = self.make_user()
        a = self.client.post(AUTH + "forgot_password/", {"email": known.email}, format="json")
        mock_send_otp.reset_mock()
        b = self.client.post(AUTH + "forgot_password/", {"email": "ghost@test.com"}, format="json")

        self.assertEqual(b.status_code, 200)
        self.assertEqual(a.data, b.data)
        mock_send_otp.assert_not_called()

    @patch("accounts.services.verify_otp", return_value=(True, None))
    def test_reset_password_with_valid_code(self, _verify):
        user = self.make_user(verified=False)
        refresh = RefreshToken.for_user(user)

        resp = self.client.post(
            AUTH + "reset_password/",
            {"email": user.email, "code": "123456", "new_password": "NewPass123!"},
            format="json",
        )

        self.assertEqual(resp.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password("NewPass123!"))
        self.assertTrue(user.is_verify)
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists())

    @patch("accounts.services.verify_otp", return_value=(False, "Code incorrect."))
    def test_reset_password_with_invalid_code(self, _verify):
        user = self.make_user()
        resp = self.client.post(
            AUTH + "reset_password/",
            {"email": user.email, "code": "000000", "new_password": "NewPass123!"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        user.refresh_from_db()
        self.assertTrue(user.check_password(PASSWORD))

    def test_reset_password_unknown_email_is_generic(self):
        resp = self.client.post(
            AUTH + "reset_password/",
            {"email": "ghost@test.com", "code": "123456", "new_password": "NewPass123!"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["error"], "Code invalide ou expiré.")

    def test_reset_password_rejects_weak_password(self):
        resp = self.client.post(
            AUTH + "reset_password/",
            {"email": "a@test.com", "code": "123456", "new_password": "weakpassword"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_change_password_with_correct_old(self):
        user = self.make_user()
        old_refresh = RefreshToken.for_user(user)
        self.authenticate(user)

        resp = self.client.post(
            AUTH + "change_password/",
            {"old_password": PASSWORD, "new_password": "NewPass123!"},
            format="json",
        )

        self.assertEqual(resp.status_code, 200)
        self.assertIn("access", resp.data)
        self.assertIn("refresh", resp.data)
        user.refresh_from_db()
        self.assertTrue(user.check_password("NewPass123!"))
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=old_refresh["jti"]).exists())

    def test_change_password_with_wrong_old(self):
        user = self.make_user()
        self.authenticate(user)
        resp = self.client.post(
            AUTH + "change_password/",
            {"old_password": "Wrong123!", "new_password": "NewPass123!"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        user.refresh_from_db()
        self.assertTrue(user.check_password(PASSWORD))

    def test_change_password_requires_auth(self):
        resp = self.client.post(
            AUTH + "change_password/",
            {"old_password": PASSWORD, "new_password": "NewPass123!"},
            format="json",
        )
        self.assertIn(resp.status_code, (401, 403))

    def test_change_password_available_with_incomplete_profile(self):
        user = self.make_user()
        self.assertFalse(check_profile_completion(user)["is_complete"])
        self.authenticate(user)
        resp = self.client.post(
            AUTH + "change_password/",
            {"old_password": PASSWORD, "new_password": "NewPass123!"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)


# ─── Changement d'email ──────────────────────────────────────────────────

class EmailChangeTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.user = self.make_user("owner@test.com", complete=True)
        self.authenticate(self.user)

    def request_change(self, new_email="nouveau@test.com", password=PASSWORD):
        return self.client.post(
            AUTH + "change_email/",
            {"new_email": new_email, "password": password},
            format="json",
        )

    @patch("accounts.services.send_otp", return_value="111222")
    def test_change_email_sends_otp_to_new_address(self, mock_send_otp):
        resp = self.request_change("Nouveau@Test.com")

        self.assertEqual(resp.status_code, 200)
        call_args, call_kwargs = mock_send_otp.call_args
        self.assertEqual(call_args, ("email", "nouveau@test.com"))
        self.assertEqual(call_kwargs["context"], "change_email")
        self.assertEqual(cache.get(f"change_email_pending_{self.user.id}"), "nouveau@test.com")

    @patch("accounts.services.send_otp", return_value="111222")
    def test_change_email_requires_current_password(self, mock_send_otp):
        resp = self.request_change(password="Wrong123!")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("password", resp.data)
        mock_send_otp.assert_not_called()

    def test_change_email_rejects_already_used_email_ignoring_case(self):
        self.make_user("pris@test.com")
        resp = self.request_change("PRIS@test.com")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("new_email", resp.data)

    @patch("accounts.services.send_otp", return_value=None)
    def test_change_email_reports_send_failure(self, _send):
        resp = self.request_change()
        self.assertEqual(resp.status_code, 503)
        self.assertIsNone(cache.get(f"change_email_pending_{self.user.id}"))

    def test_change_email_requires_auth(self):
        self.client.credentials()
        self.assertIn(self.request_change().status_code, (401, 403))

    @patch("accounts.services.verify_otp", return_value=(True, None))
    def test_confirm_email_applies_change_and_revokes_sessions(self, _verify):
        old_refresh = RefreshToken.for_user(self.user)
        cache.set(f"change_email_pending_{self.user.id}", "nouveau@test.com", 600)

        resp = self.client.post(AUTH + "confirm_email/", {"code": "123456"}, format="json")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["new_email"], "nouveau@test.com")
        self.assertIn("access", resp.data)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "nouveau@test.com")
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=old_refresh["jti"]).exists())
        self.assertIsNone(cache.get(f"change_email_pending_{self.user.id}"))

    @patch("accounts.services.verify_otp", return_value=(True, None))
    def test_confirm_email_fails_if_address_taken_meanwhile(self, _verify):
        cache.set(f"change_email_pending_{self.user.id}", "course@test.com", 600)
        self.make_user("course@test.com")

        resp = self.client.post(AUTH + "confirm_email/", {"code": "123456"}, format="json")

        self.assertEqual(resp.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "owner@test.com")

    def test_confirm_email_fails_without_pending_request(self):
        resp = self.client.post(AUTH + "confirm_email/", {"code": "123456"}, format="json")
        self.assertEqual(resp.status_code, 400)

    @patch("accounts.services.verify_otp", return_value=(False, "Code incorrect."))
    def test_confirm_email_rejects_wrong_code(self, _verify):
        cache.set(f"change_email_pending_{self.user.id}", "nouveau@test.com", 600)
        resp = self.client.post(AUTH + "confirm_email/", {"code": "000000"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "owner@test.com")

    def test_confirm_email_rejects_invalid_code_format(self):
        resp = self.client.post(AUTH + "confirm_email/", {"code": "abc"}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_confirm_email_requires_auth(self):
        self.client.credentials()
        resp = self.client.post(AUTH + "confirm_email/", {"code": "123456"}, format="json")
        self.assertIn(resp.status_code, (401, 403))


# ─── Services ────────────────────────────────────────────────────────────

class ServiceTests(BaseAPITestCase):
    @patch("accounts.services.send_otp", return_value="123456")
    def test_send_verification_code_delegates_to_send_otp(self, mock_send_otp):
        user = self.make_user()
        result = send_verification_code(user)

        self.assertEqual(result, "123456")
        call_args, call_kwargs = mock_send_otp.call_args
        self.assertEqual(call_args, ("email", user.email))
        self.assertEqual(call_kwargs["context"], "email_verification")
        self.assertTrue(callable(call_kwargs["message_builder"]))

    def test_revoke_all_sessions_blacklists_every_token(self):
        user = self.make_user()
        other = self.make_user("other@test.com")
        for _ in range(3):
            RefreshToken.for_user(user)
        RefreshToken.for_user(other)

        revoke_all_sessions(user)

        self.assertEqual(BlacklistedToken.objects.filter(token__user=user).count(), 3)
        self.assertEqual(BlacklistedToken.objects.filter(token__user=other).count(), 0)

    def test_revoke_all_sessions_is_idempotent(self):
        user = self.make_user()
        RefreshToken.for_user(user)
        revoke_all_sessions(user)
        revoke_all_sessions(user)
        self.assertEqual(BlacklistedToken.objects.filter(token__user=user).count(), 1)

    def test_get_user_country(self):
        user = self.make_user()
        self.assertIsNone(get_user_country(user))
        complete_profile(user)
        user.refresh_from_db()
        self.assertEqual(get_user_country(user), self.country)

    def test_country_is_not_locked_before_any_order_exists(self):
        self.assertFalse(country_is_locked(self.make_user(complete=True)))


# ─── Administration ──────────────────────────────────────────────────────

class AdminTests(BaseAPITestCase):
    def setUp(self):
        super().setUp()
        self.superuser = User.objects.create_superuser(email="root@test.com", password=PASSWORD)
        self.staff = User.objects.create_user(email="staff@test.com", password=PASSWORD, is_staff=True)
        from django.contrib.auth.models import Permission
        self.staff.user_permissions.add(
            *Permission.objects.filter(
                content_type__app_label="accounts", codename__in=["view_user", "change_user"]
            )
        )
        self.owner = self.make_user("owner@test.com", complete=True)
        self.client.force_login(self.superuser)

    def url(self, name, *args):
        from django.urls import reverse
        return reverse(f"admin:accounts_user_{name}", args=args)

    def test_changelist_loads_and_search_by_profile_id(self):
        resp = self.client.get(self.url("changelist"), {"q": self.owner.profile.profile_id})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "owner@test.com")
        self.assertNotContains(resp, "staff@test.com")

    def test_change_page_loads_with_profile_and_country(self):
        resp = self.client.get(self.url("change", self.owner.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.owner.profile.profile_id)

    def test_add_page_loads_without_profile_form(self):
        resp = self.client.get(self.url("add"))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "profile-0-nom")

    def test_user_created_in_admin_is_verified_staff_with_lowercase_email(self):
        resp = self.client.post(
            self.url("add"),
            {"email": "New.Admin@Test.com", "password1": PASSWORD, "password2": PASSWORD},
        )
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(email="new.admin@test.com")
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_verify)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertTrue(UserProfile.objects.filter(user=user).exists())

    def test_nobody_can_delete_users_from_admin(self):
        resp = self.client.post(self.url("delete", self.owner.pk), {"post": "yes"})
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())

    def test_deactivate_action_revokes_sessions(self):
        RefreshToken.for_user(self.owner)
        resp = self.client.post(
            self.url("changelist"),
            {"action": "desactiver_comptes", "_selected_action": [self.owner.pk]},
        )
        self.assertEqual(resp.status_code, 302)
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.is_active)
        self.assertEqual(BlacklistedToken.objects.filter(token__user=self.owner).count(), 1)

    def test_deactivate_action_skips_own_account(self):
        self.client.post(
            self.url("changelist"),
            {"action": "desactiver_comptes", "_selected_action": [self.superuser.pk]},
        )
        self.superuser.refresh_from_db()
        self.assertTrue(self.superuser.is_active)

    def test_password_change_in_admin_revokes_sessions(self):
        RefreshToken.for_user(self.owner)
        new_password = "AnotherPass456!"
        from django.urls import reverse
        resp = self.client.post(
            reverse("admin:auth_user_password_change", args=[self.owner.pk]),
            {"password1": new_password, "password2": new_password},
        )
        self.assertEqual(resp.status_code, 302)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(new_password))
        self.assertEqual(BlacklistedToken.objects.filter(token__user=self.owner).count(), 1)

    def test_staff_cannot_edit_rights_nor_superusers(self):
        self.client.force_login(self.staff)
        # Consulter un superutilisateur reste possible, le modifier non.
        resp = self.client.post(self.url("change", self.superuser.pk), {"email": "hack@test.com"})
        self.assertEqual(resp.status_code, 403)
        self.superuser.refresh_from_db()
        self.assertEqual(self.superuser.email, "root@test.com")

        resp = self.client.get(self.url("change", self.owner.pk))
        self.assertEqual(resp.status_code, 200)
        form_fields = resp.context["adminform"].form.fields
        self.assertNotIn("is_superuser", form_fields)
        self.assertNotIn("is_staff", form_fields)
