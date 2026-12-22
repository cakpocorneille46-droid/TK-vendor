from django.test import SimpleTestCase

from .phones import normalize_phone


class NormalizePhoneTests(SimpleTestCase):
    def test_every_way_to_type_a_benin_number(self):
        for typed in ("0197000001", "01 97 00 00 01", "97000001", "+22997000001",
                      "+229 01 97 00 00 01", "0022997000001", "2290197000001"):
            with self.subTest(typed):
                self.assertEqual(normalize_phone(typed, "BJ"), "+2290197000001")

    def test_refuses_anything_else(self):
        for typed in ("", "abc", "0123", "+33612345678", "019700000199", None):
            with self.subTest(typed), self.assertRaises(ValueError):
                normalize_phone(typed, "BJ")
