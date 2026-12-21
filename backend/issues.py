"""Normalize issue links before including them in a pull request."""

import re
from urllib.parse import urlsplit


def issue_link(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    if len(value) > 300:
        raise ValueError("Invalid issue.")
    try:
        url = urlsplit(value)
        path = re.fullmatch(r"/([\w.-]+)/([\w.-]+)/issues/([1-9][0-9]*)/?", url.path, re.ASCII)
        if (url.scheme == "https" and url.hostname == "github.com" and url.port in (None, 443)
                and url.username is None and path and not {".", ".."}.intersection(path.groups())):
            return "https://github.com/" + "/".join((*path.groups()[:2], "issues", path[3]))
    except ValueError:
        pass
    raise ValueError("Enter a GitHub issue URL.")
