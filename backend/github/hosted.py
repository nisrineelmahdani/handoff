"""Encrypted, expiring cookies survive serverless instance changes."""
import base64
import json
import time
from cryptography.fernet import Fernet, InvalidToken
from .auth import Config, Problem, canonical


class CookieSessions:
    @staticmethod
    def cipher():
        return Fernet(base64.urlsafe_b64encode(Config.load().secret))

    def put(self, purpose, value, seconds):
        data = self.cipher().encrypt(canonical([purpose, value, time.time() + seconds]))
        if len(data) > 3800:
            raise Problem("GitHub session exceeds the browser cookie limit.", 503)
        return data.decode().rstrip("=")

    def get(self, key, purpose):
        try:
            raw = (key or "").encode()
            label, value, expires = json.loads(self.cipher().decrypt(raw + b"=" * (-len(raw) % 4)))
            if label == purpose and time.time() < expires:
                return value
        except (InvalidToken, ValueError):
            pass
        raise Problem("Sign in with GitHub again.", 401)
