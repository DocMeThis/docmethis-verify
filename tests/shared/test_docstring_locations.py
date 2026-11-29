# Copyright (c) 2026 DocMeThis SAS. All rights reserved.

"""Semantic source bounds follow the same section and entry selection as verification."""

import pytest

from docmethis_verify.docstring.locations import find_numpy_docstring_span

_BODY = """Summary mentions legacy and ValueError.

Parameters
----------
current, legacy : int
    Shared argument description.

Returns
-------
int
    Old produced value.

Raises
------
builtins.ValueError
    Old exception source.

Attributes
----------
legacy : int
    Old member.

Notes
-----
legacy : int is only prose here.
"""


@pytest.mark.parametrize(
    ("section", "name", "expected"),
    [
        ("Parameters", "legacy", "current, legacy : int\n    Shared argument description."),
        ("Raises", "builtins.ValueError", "builtins.ValueError\n    Old exception source."),
        ("Attributes", "legacy", "legacy : int\n    Old member."),
        ("Returns", None, "Returns\n-------\nint\n    Old produced value."),
    ],
)
def test_spans_are_section_scoped_and_cover_the_target_block(section: str, name: str | None, expected: str) -> None:
    """Repeated names in summary, other sections and prose cannot steal the location.

    Parameters
    ----------
    section : str
        Canonical section containing the requested target.
    name : str | None
        Entry name, or None when the complete Returns section is targeted.
    expected : str
        Exact normalized text covered by the returned span.

    """
    span = find_numpy_docstring_span(_BODY, section, name=name)
    assert span is not None
    assert _BODY[slice(*span)] == expected
    assert find_numpy_docstring_span(_BODY.replace("\n", "\r\n"), section, name=name) == span


def test_alias_selection_and_repeated_titles_match_the_parser() -> None:
    """Canonical precedence and last exact-title semantics remain unchanged."""
    body = (
        "Summary.\n\nAttributs\n---------\nlegacy : int\n    Alias entry.\n\n"
        "Attributes\n----------\nlegacy : int\n    Old canonical entry.\n\n"
        "Attributes\n----------\nlegacy : int\n    Final canonical entry."
    )
    span = find_numpy_docstring_span(body, "Attributes", name="legacy")
    assert span is not None
    assert body[slice(*span)] == "legacy : int\n    Final canonical entry."

    empty_canonical = "Summary.\n\nAttributs\n---------\nlegacy : int\n    Alias entry.\n\nAttributes\n----------\n"
    span = find_numpy_docstring_span(empty_canonical, "Attributes", name="legacy")
    assert span is not None
    assert empty_canonical[slice(*span)] == "legacy : int\n    Alias entry."


def test_duplicates_and_missing_targets_have_no_invented_span() -> None:
    """A semantic deduplication does not authorize an arbitrary physical occurrence."""
    body = "Summary.\n\nAttributes\n----------\nlegacy : int\n    First.\nlegacy : str\n    Second."
    assert find_numpy_docstring_span(body, "Attributes", name="legacy") is None
    assert find_numpy_docstring_span(_BODY, "Parameters", name="missing") is None
    assert find_numpy_docstring_span(_BODY, "Notes", name="legacy") is None
    assert find_numpy_docstring_span(_BODY, "Raises") is None


def test_varargs_and_grouped_attributes_reuse_entry_normalization() -> None:
    """Entry names come from the canonical parser rather than textual substring matching."""
    body = (
        "Summary.\n\nParameters\n----------\n**options\n    Values.\n\nAttributes\n----------\nfirst, second : int\n    Values."
    )
    for section, name, expected in (
        ("Parameters", "options", "**options\n    Values."),
        ("Attributes", "second", "first, second : int\n    Values."),
    ):
        span = find_numpy_docstring_span(body, section, name=name)
        assert span is not None
        assert body[slice(*span)] == expected
