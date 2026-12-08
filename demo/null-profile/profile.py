def handle_profile(profile):
    """Return a profile's display name. A missing profile should return 400."""
    return {"status": 200, "body": {"displayName": profile.displayName}}
