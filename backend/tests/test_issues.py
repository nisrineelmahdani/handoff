import pytest

from backend.issues import issue_link


@pytest.mark.parametrize("value", [
    "http://github.com/o/r/issues/1", "https://github.com.evil/o/r/issues/1",
    "https://github.com/o/r/pull/1", "https://github.com/o/r/issues/01",
    "https://github.com/o/r/issues/2/extra", "https://user@github.com/o/r/issues/1",
    "https://github.com:9090/o/r/issues/1", "not a link", "x" * 301,
])
def test_invalid_issue(value):
    with pytest.raises(ValueError):
        issue_link(value)


def test_issue_normalization():
    assert issue_link("  ") == ""
    assert issue_link(" https://GITHUB.com:443/o/r/issues/4/?x=1#test ") == "https://github.com/o/r/issues/4"
