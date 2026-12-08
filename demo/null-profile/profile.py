def handle_profile(profile):
    """Return a profile's display name. A missing profile should return 400."""
    if profile is None:
        return {"status": 400, "body": {"error": "PROFILE_REQUIRED"}}
    return {"status": 200, "body": {"displayName": profile.displayName}}
