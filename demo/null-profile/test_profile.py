import unittest
from types import SimpleNamespace

from profile import handle_profile


class HandleProfileTests(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(handle_profile(None),
                         {"status": 400, "body": {"error": "PROFILE_REQUIRED"}})

    def test_valid(self):
        self.assertEqual(handle_profile(SimpleNamespace(displayName="Demo")),
                         {"status": 200, "body": {"displayName": "Demo"}})

    def test_empty_name(self):
        self.assertEqual(handle_profile(SimpleNamespace(displayName=""))["body"]["displayName"], "")


if __name__ == "__main__":
    unittest.main()
