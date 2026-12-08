import unittest
from types import SimpleNamespace

from profile import handle_profile


class HandleProfileTests(unittest.TestCase):
    def test_null_profile_returns_validation_error(self):
        self.assertEqual(
            handle_profile(None),
            {"status": 400, "body": {"error": "PROFILE_REQUIRED"}},
        )

    def test_valid_profile_preserves_display_name(self):
        self.assertEqual(
            handle_profile(SimpleNamespace(displayName="Demo")),
            {"status": 200, "body": {"displayName": "Demo"}},
        )
