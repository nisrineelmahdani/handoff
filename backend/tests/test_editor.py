import pytest

from backend.incidents.editor import sections, mask, diff, review, MASK
from backend.incidents.engine import preview, utf16_length


def test_section_ranges_ignore_fences_and_include_subheadings():
    source = "# 🍎\n~~~md\n## Expected behavior\n~~~\n## Observed behavior\n"
    body = "crash\n### Scope\nAll users\n"
    fields = sections(source + body + "## Steps to reproduce\n1. **Unknown**")
    assert fields[0]["range"] == dict(start=utf16_length(source), end=utf16_length(source + body))
    assert [f["present"] for f in fields] == [True, False, False]
    assert fields[2]["range"] is None


def test_mask_non_bmp_and_repeated_selection():
    item = preview("🍎 ok\n🍎", "🍎", "🍎")
    start = item["logsStart"]
    result = mask(item, start, start+2, True)
    updated = result["preview"]
    assert updated == dict(preview(MASK+" ok\n"+MASK, MASK, MASK), maskCount=4)
    assert result["lines"] == [1, 2, 5, 8]
    with pytest.raises(ValueError):
        mask(item, start, start+1)


@pytest.mark.parametrize("old,new", [("", "a"), ("a\nb\nc", "a\nc"), ("a\n", "a"),
                                     ("a\n"*1500, "b\n"*1500), ("x\ny", "y\nx")])
def test_diff_can_reconstruct_both_documents(old, new):
    rows = diff(old, new)
    for excluded, expected in [("added", old), ("removed", new)]:
        assert "\n".join(r["text"] for r in rows if r["kind"] != excluded) == expected


def test_diff_applies_only_to_cleaned_candidate():
    result = review("Fixed\nResponse body: invented", "Old")
    assert result["markdown"] == "Fixed"
    assert result["changes"][-1] == dict(kind="added", text="Fixed")
