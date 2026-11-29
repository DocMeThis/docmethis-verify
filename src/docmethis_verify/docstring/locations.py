# Copyright (c) 2026 DocMeThis SAS. All rights reserved.

"""Source spans in the LF-normalized docstring body used by Check's hash contract."""

from docmethis_verify.docstring.numpy_parser import _extract_heading, parse_numpy_docstring
from docmethis_verify.docstring.section_parser import find_section_title, parse_attributes, parse_parameters, parse_raises

__all__ = ["find_numpy_docstring_span"]


def find_numpy_docstring_span(docstring: str, section: str, *, name: str | None = None) -> tuple[int, int] | None:
    """Locate a section or uniquely identified entry using the existing NumPy grammar.

    Parameters
    ----------
    docstring : str
        Cleaned body, normalized to LF before offsets are computed.
    section : str
        Canonical ghost section: Parameters, Attributes, Raises or Returns.
    name : str | None = None
        Exact documented name for an entry. Returns targets the complete section.

    Returns
    -------
    tuple[int, int] | None
        Half-open body offsets, or None for an absent, unsupported or ambiguous target.

    """
    body = docstring.replace("\r\n", "\n").replace("\r", "\n")
    title = find_section_title(parse_numpy_docstring(body), section)
    if title is None:
        return None
    lines = body.split("\n")
    offsets: list[int] = []
    offset = 0
    for line in lines:
        offsets.append(offset)
        offset += len(line) + 1
    headers = [(index, _extract_heading(lines, index, strict_headings=False)) for index in range(len(lines))]
    headers = [(index, heading) for index, heading in headers if heading is not None]
    # The parser overwrites repeated exact titles; use its final occurrence too.
    start = next((index for index, heading in reversed(headers) if heading == title), None)
    if start is None:
        return None
    end = next((index for index, _heading in headers if index > start), len(lines))
    if section == "Returns" and name is None:
        return _line_span(lines, offsets, start, end)
    if name is None or section not in {"Parameters", "Attributes", "Raises"}:
        return None
    entries = [index for index in range(start + 2, end) if lines[index] and not lines[index].startswith(" ")]
    matches = [index for index in entries if name in _entry_names(lines[index], section)]
    if len(matches) != 1:
        return None
    entry_start = matches[0]
    entry_end = next((index for index in entries if index > entry_start), end)
    return _line_span(lines, offsets, entry_start, entry_end)


def _entry_names(line: str, section: str) -> set[str]:
    """Reuse canonical entry parsing, including groups, varargs and exact exception spellings.

    Parameters
    ----------
    line : str
        Entry header from the selected section.
    section : str
        Canonical section name selecting parameter, attribute or exception parsing.

    Returns
    -------
    set[str]
        Documented names extracted from the header using the section's normalization rules.

    """
    if section == "Parameters":
        return {entry.name for entry in parse_parameters((line,))}
    if section == "Attributes":
        return {entry.name for entry in parse_attributes((line,))}
    return {entry.exception for entry in parse_raises((line,))}


def _line_span(lines: list[str], offsets: list[int], start: int, end: int) -> tuple[int, int]:
    """Retain entry text and descriptions, excluding trailing blank separators.

    Parameters
    ----------
    lines : list[str]
        Lines of the LF-normalized docstring body.
    offsets : list[int]
        Starting character offset of each line in that body.
    start : int
        Inclusive zero-based index of the target's first line.
    end : int
        Exclusive zero-based line boundary before trimming trailing blanks.

    Returns
    -------
    tuple[int, int]
        Half-open character offsets covering the target text and its descriptions.

    """
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return offsets[start], offsets[end - 1] + len(lines[end - 1])
