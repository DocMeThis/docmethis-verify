# Copyright (c) 2026 DocMeThis SAS. All rights reserved.

"""Public ghost-documentation contracts prepared by C12 phase 0."""

import pytest

from docmethis_verify import PatchGranularity, VerificationError, VerificationErrorType, dmt


@pytest.mark.parametrize("code", [dmt.DMT_3002, dmt.DMT_5102])
def test_ghost_codes_are_exported_non_fixable_contracts(code: str) -> None:
    """Consumers can identify the codes without enabling a destructive Fix operation.

    Parameters
    ----------
    code : str
        Ghost diagnostic code whose registry contract is checked.

    """
    entry = dmt.find_code(code)
    export = code.replace("-", "_")

    assert export in dmt.__all__
    assert getattr(dmt, export) == code
    assert code in dmt.KNOWN_CODES
    assert code in dmt.EMITTED_CODES
    assert code not in dmt.DIA_CODES
    assert sum(item.code == code for item in dmt.REGISTRY) == 1
    assert entry.emitter == frozenset({"verify", "check", "audit"})
    assert entry.severity == "warning"
    assert entry.default_enabled is False
    assert dmt.technical_severity(code) == "disabled"
    assert entry.fixable is False
    assert entry.granularity is None


def _ghost_error(error_type: VerificationErrorType, **overrides: object) -> VerificationError:
    """Build a structured finding independently of a future detector.

    Parameters
    ----------
    error_type : VerificationErrorType
        Ghost category selecting the canonical identity and routing fields.
    **overrides : object
        Field values replacing the canonical defaults for a validation case.

    Returns
    -------
    VerificationError
        Structured finding constructed with the requested field overrides.

    """
    fields = (
        {
            "dmt_code": dmt.DMT_3002,
            "section": "Returns",
            "granularity": PatchGranularity.SECTION,
            "expected": "no_value",
            "observed": "int",
        }
        if error_type is VerificationErrorType.RETURNS_GHOST
        else {
            "dmt_code": dmt.DMT_5102,
            "section": "Attributes",
            "granularity": PatchGranularity.ENTRY,
            "attribute_name": "legacy",
            "observed": "legacy",
        }
    )
    return VerificationError(error_type=error_type, detail="Documented element is absent.", **(fields | overrides))


@pytest.mark.parametrize(
    ("error_type", "value"),
    [
        (VerificationErrorType.RETURNS_GHOST, "ReturnsGhost"),
        (VerificationErrorType.ATTRIBUTE_GHOST, "AttributeGhost"),
    ],
)
def test_ghost_identity_and_routing(error_type: VerificationErrorType, value: str) -> None:
    """The native category has a stable wire name and rejects another section or granularity.

    Parameters
    ----------
    error_type : VerificationErrorType
        Ghost category whose structured routing is checked.
    value : str
        Expected serialized category name.

    """
    error = _ghost_error(error_type)

    assert error.error_type.value == value
    assert error.parameter_name is None
    if error_type is VerificationErrorType.RETURNS_GHOST:
        assert (error.expected, error.observed, error.attribute_name) == ("no_value", "int", None)
    else:
        assert (error.attribute_name, error.observed) == ("legacy", "legacy")

    with pytest.raises(ValueError, match="section"):
        _ghost_error(error_type, section="Parameters")
    with pytest.raises(ValueError, match="granularity"):
        _ghost_error(error_type, granularity=PatchGranularity.SPAN)


@pytest.mark.parametrize(
    ("error_type", "field"),
    [
        (VerificationErrorType.RETURNS_GHOST, "expected"),
        (VerificationErrorType.RETURNS_GHOST, "observed"),
        (VerificationErrorType.ATTRIBUTE_GHOST, "attribute_name"),
        (VerificationErrorType.ATTRIBUTE_GHOST, "observed"),
    ],
)
def test_ghost_identity_is_required(error_type: VerificationErrorType, field: str) -> None:
    """Human-readable prose cannot replace the field identifying the documented claim.

    Parameters
    ----------
    error_type : VerificationErrorType
        Ghost category whose identity is validated.
    field : str
        Required identity field replaced with a missing or empty value.

    """
    with pytest.raises(ValueError, match="identity field"):
        _ghost_error(error_type, **{field: None})
    with pytest.raises(ValueError, match=field):
        _ghost_error(error_type, **{field: ""})


def test_existing_ghost_codes_and_normal_return_code_keep_their_meanings() -> None:
    """C12 adds contracts without reallocating an existing code or error category."""
    assert dmt.find_code(dmt.DMT_2002).description == "Documented parameter is absent from the signature."
    assert dmt.find_code(dmt.DMT_3002).description == "Documented return value has no detected return."
    assert dmt.find_code(dmt.DMT_3013).description == (
        "Return annotation permits a value, but no normal return path is detected."
    )
    assert VerificationErrorType.PARAMETER_GHOST.value == "ParameterGhost"
    assert VerificationErrorType.RAISES_GHOST.value == "RaisesGhost"
    assert dmt.find_code(dmt.DMT_2002).fixable is True
    assert dmt.find_code(dmt.DMT_4002).fixable is True

    for error_type, section, code in (
        (VerificationErrorType.PARAMETER_GHOST, "Parameters", dmt.DMT_2002),
        (VerificationErrorType.RAISES_GHOST, "Raises", dmt.DMT_4002),
    ):
        error = VerificationError(
            error_type=error_type,
            dmt_code=code,
            section=section,
            granularity=PatchGranularity.ENTRY,
            parameter_name="legacy" if section == "Parameters" else None,
            observed="legacy",
            detail="Existing ghost finding.",
        )
        assert error.attribute_name is None
