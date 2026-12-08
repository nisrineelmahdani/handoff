# Null profile demo

Import `incident.log` into Handoff. The synthetic logs show that the profile was null and that reading `displayName` threw. They do not explain why the profile was null.

- Null input should return status 400 with body `{ "error": "PROFILE_REQUIRED" }` without throwing.
- A valid profile such as `{ "displayName": "Demo" }` should return status 200 with body `{ "displayName": "Demo" }`.

The Python baseline in `profile.py` reads `profile.displayName` from an object such as `SimpleNamespace(displayName="Demo")`. Passing `None` raises `AttributeError`. The shared synthetic log uses JavaScript's wording for the equivalent failure.
