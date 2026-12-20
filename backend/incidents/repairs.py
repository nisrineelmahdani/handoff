"""Source-specific repairs. No code evaluation is performed."""

def repair(scenario, source):
    if scenario == "profile":
        anchor = '    return {"status": 200,'
        replacement = ('    if profile is None:\n'
                       '        return {"status": 400, "body": {"error": "PROFILE_REQUIRED"}}\n' + anchor)
    elif scenario == "checkout":
        anchor = 'if (orders.has(key)) return { status: 409, message: "Order already exists" };'
        replacement = 'if (orders.has(key)) return { status: 200, order: orders.get(key) };'
    elif scenario == "webhook":
        anchor = '  const record ='
        replacement = ('  const existing = records.find(r => r.eventId === event.id);\n'
                       '  if (existing) {\n    return existing;\n  }\n' + anchor)
    else:
        raise ValueError("No trusted correction for this incident")
    if source.count(anchor) != 1 or replacement in source:
        raise ValueError("Source no longer matches the expected edit")
    return source.replace(anchor, replacement, 1)
