# Copyright (c) 2026 DocMeThis SAS. All rights reserved.

"""Synthetic C12 claims checked against real, statically extracted facts."""

from __future__ import annotations

from dataclasses import replace
from textwrap import dedent
from typing import TYPE_CHECKING

import pytest
from docmethis_extract_python import api

from docmethis_verify import ReturnAnnotationKind, VerificationRequest, classify_return_annotation
from docmethis_verify.docstring.models import GeneratedDocstring
from docmethis_verify.docstring.numpy_parser import parse_numpy_docstring
from docmethis_verify.docstring.section_parser import find_section, parse_attributes, parse_parameters, parse_raises, parse_return
from docmethis_verify.verification.ghost_verification import verify_attributes_ghosts, verify_returns_ghosts
from docmethis_verify.verification.raises_verification import verify_raises_ghosts
from docmethis_verify.verification.verifier import verify

if TYPE_CHECKING:
    from pathlib import Path


def _request(tmp_path: Path, source: str, symbol: str) -> VerificationRequest:
    """Build the public request from a synthetic module without executing it.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory receiving the module.
    source : str
        Synthetic Python source to dedent and analyze.
    symbol : str
        Class, method or function name relative to the synthetic module.

    Returns
    -------
    VerificationRequest
        Extracted symbol facts and parsed documentation in their matching module context.

    """
    (tmp_path / "module.py").write_text(dedent(source), encoding="utf-8")
    project = api.analyze_project(tmp_path, skip_dynamic=True, write_cache=False)
    module = project.modules[0]
    record = next(
        record for record in [*module.classes, *api.iter_functions([module])] if record.qualified_name == f"module.{symbol}"
    )
    parsed = parse_numpy_docstring(record.existing_docstring or "")
    return VerificationRequest(
        function_record=record,
        module_record=module,
        generated_docstring=GeneratedDocstring(
            summary=parsed.summary or "Example.",
            parameters=parse_parameters(find_section(parsed, "Parameters")),
            attributes=parse_attributes(find_section(parsed, "Attributes")),
            returns=parse_return(find_section(parsed, "Returns")),
            raises=parse_raises(find_section(parsed, "Raises")),
        ),
    )


@pytest.mark.parametrize(
    ("declaration", "expected"),
    [
        ("legacy = 1", []),
        ("def __init__(self):\n        self.legacy = 1", []),
        ("@property\n    def legacy(self):\n        return 1", []),
        ("__slots__ = ('legacy',)", []),
        ("def __getattr__(self, name):\n        return 1", []),
        ("pass", ["legacy"]),
    ],
)
def test_attribute_ghosts_require_complete_absence(tmp_path: Path, declaration: str, expected: list[str]) -> None:
    """Class, instance, property and slot sources all prevent a phantom finding.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.
    declaration : str
        Class implementation controlling whether the documented member is present or unknown.
    expected : list[str]
        Attribute names expected in the ghost findings.

    """
    request = _request(
        tmp_path,
        'class Container:\n    """Container.\n\n    Attributes\n    ----------\n'
        f'    legacy : int\n        Legacy value.\n    """\n    {declaration}\n',
        "Container",
    )
    errors = [error for error in verify(request).errors if error.dmt_code == "DMT-5102"]
    assert [error.attribute_name for error in errors] == expected
    assert all(error.observed == error.attribute_name and error.granularity.value == "entry" for error in errors)


def test_attribute_groups_deduplicate_and_ignore_prose(tmp_path: Path) -> None:
    """Only names, rather than descriptions or parameter-style bullets, become attribute claims.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.

    """
    request = _request(
        tmp_path,
        '''
        class Container:
            """Container.

            Attributes
            ----------
            present, legacy : int
                Values.
            legacy : int
                Repeated entry.
            This is free prose, not an attribute.
            *bullet
            """
            present = 1
        ''',
        "Container",
    )
    errors = verify_attributes_ghosts(request)
    assert [error.attribute_name for error in errors] == ["legacy"]
    unknown = replace(request.function_record, effective_attribute_inventory=None)
    assert verify_attributes_ghosts(replace(request, function_record=unknown)) == []


@pytest.mark.parametrize(
    ("imports", "claim", "body", "expected"),
    [
        ("", "int", "return None", True),
        ("", "result : int", "return None", True),
        ("", "first, second : int", "return None", True),
        ("", "int | None", "return", True),
        ("", "None", "return None", False),
        ("", "result : None", "return None", False),
        ("from types import NoneType as Nil", "Nil", "return None", False),
        ("from typing import NoReturn as Exit", "Exit", "raise Error()", False),
        ("from typing import Literal", "Literal[None]", "return None", False),
        ("from typing import Literal", "Literal[None, 1]", "return None", True),
        ("from typing import Literal", "Literal[external]", "return None", False),
        ("from typing import Annotated", "Annotated[None, 'metadata']", "return None", False),
        ("from external import Nil", "Nil", "return None", False),
        ("", "int", "return unknown()", False),
        ("", "int", "return 1", False),
        ("", "int", "yield 1", False),
        ("", "int", "try:\n        return None\n    finally:\n        return 1", False),
        ("", "int", "try:\n        return 1\n    finally:\n        return None", True),
    ],
)
def test_returns_ghosts_use_production_facts_and_resolved_claims(
    tmp_path: Path, imports: str, claim: str, body: str, expected: bool
) -> None:
    """No-value and unresolved claims are not mistaken for documented produced values.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.
    imports : str
        Import statements establishing the return annotation's context.
    claim : str
        Documented NumPy return header.
    body : str
        Function implementation supplying value-production facts.
    expected : bool
        Whether the documented return should produce a ghost finding.

    """
    request = _request(
        tmp_path,
        f'{imports}\ndef operation() -> None:\n    """Operate.\n\n    Returns\n    -------\n'
        f'    {claim}\n        Result.\n    """\n    {body}\n',
        "operation",
    )
    errors = verify_returns_ghosts(request)
    assert bool(errors) is expected
    if errors:
        error = errors[0]
        assert error.dmt_code == "DMT-3002"
        assert error.expected == "no_value"
        assert error.observed == request.generated_docstring.returns.annotation
        assert error.granularity.value == "section"


def test_untyped_no_value_description_does_not_request_a_return_type(tmp_path: Path) -> None:
    """Removing a value promise must not create a contradictory missing-type request.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.

    """
    request = _request(
        tmp_path,
        '''
        def operation() -> int:
            """Operate.

            Returns
            -------
                No value is returned.
            """
            return None
        ''',
        "operation",
    )
    assert not {"DMT-3002", "DMT-3010"} & {error.dmt_code for error in verify(request).errors}


def test_named_multiple_outputs_do_not_hide_a_value_after_none(tmp_path: Path) -> None:
    """The first named output does not define the meaning of the entire Returns section.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.

    """
    request = _request(
        tmp_path,
        '''
        def operation() -> None:
            """Operate.

            Returns
            -------
            absent : None
                First output.
            value : int
                Second output.
            """
            return None
        ''',
        "operation",
    )
    errors = verify_returns_ghosts(request)
    assert [(error.dmt_code, error.observed) for error in errors] == [("DMT-3002", "tuple[None, int]")]


def test_class_raise_scope_distinguishes_unknown_empty_and_exposed(tmp_path: Path) -> None:
    """The caller supplies complete class facts; a missing aggregate is not an empty one.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory containing the class exception source.

    """
    request = _request(
        tmp_path,
        '''
        class Container:
            """Container.

            Raises
            ------
            ValueError
                If invalid.
            """
            def operation(self):
                raise ValueError()
        ''',
        "Container",
    )
    assert verify_raises_ghosts(request) == []
    assert [error.observed for error in verify_raises_ghosts(request, class_exceptions=())] == ["ValueError"]
    exceptions = tuple(request.function_record.methods[0].exceptions)
    assert verify_raises_ghosts(request, class_exceptions=exceptions) == []
    with pytest.raises(TypeError, match="class_exceptions"):
        verify_raises_ghosts(request, class_exceptions=[])
    with pytest.raises(TypeError, match="class_exceptions"):
        verify_raises_ghosts(request, class_exceptions=(object(),))


def test_free_descriptions_are_not_parameter_or_exception_symbols(tmp_path: Path) -> None:
    """Syntax or prose does not produce a ghost entry naming an entire sentence.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.

    """
    request = _request(
        tmp_path,
        '''
        def operation():
            """Operate.

            Parameters
            ----------
            This is free text.

            Raises
            ------
            This is also free text.
            """
            return None
        ''',
        "operation",
    )
    assert not {"DMT-2002", "DMT-4002"} & {error.dmt_code for error in verify(request).errors}


def test_grouped_callable_parameters_keep_the_existing_ghost_rule(tmp_path: Path) -> None:
    """Grouped names reuse DMT-2002 instead of becoming one fictitious combined name.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.

    """
    request = _request(
        tmp_path,
        '''
        def operation(current, other):
            """Operate.

            Parameters
            ----------
            current, other, legacy : int
                Values.
            """
            return None
        ''',
        "operation",
    )
    assert [error.observed for error in verify(request).errors if error.dmt_code == "DMT-2002"] == ["legacy"]


def test_none_only_literal_has_a_distinct_annotation_contract(tmp_path: Path) -> None:
    """DMT-3013 and return-type applicability also reuse the corrected shared classifier.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory containing the Literal import.

    """
    request = _request(tmp_path, "from typing import Literal\ndef operation():\n    return None\n", "operation")
    assert classify_return_annotation("Literal[None]", module=request.module_record) is ReturnAnnotationKind.NONE
    assert classify_return_annotation("Literal[1]", module=request.module_record) is ReturnAnnotationKind.VALUE


@pytest.mark.parametrize("decorator", ["", "@opaque_wrapper\n"])
def test_method_value_claims_require_known_owner_bindings(tmp_path: Path, decorator: str) -> None:
    """A class transformer can replace a declared method without changing its lexical body.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.
    decorator : str
        Optional opaque class decorator used to make the exposed method binding unknown.

    """
    request = _request(
        tmp_path,
        f'{decorator}class Container:\n    def operation(self):\n        """Operate.\n\n'
        '        Returns\n        -------\n        int\n            Value.\n        """\n        return None\n',
        "Container.operation",
    )
    assert bool(verify_returns_ghosts(request)) is (not decorator)
    assert verify_returns_ghosts(replace(request, module_record=None)) == []


@pytest.mark.parametrize(
    ("body", "ghost"),
    [
        ("raise", False),
        ("raise errors[0]", False),
        ("raise factory().Error()", False),
        ("try:\n        work()\n    except (ValueError, TypeError):\n        raise", False),
        ("try:\n        raise errors[0]\n    except:\n        pass", True),
        ("raise ValueError()", True),
    ],
)
def test_review_unknown_exception_types_require_complete_negative_facts(tmp_path: Path, body: str, *, ghost: bool) -> None:
    """Explicit syntax is not a known type; caught unknowns do not escape the callable.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.
    body : str
        Implementation containing the raise and optional handler.
    ghost : bool
        Whether the documented exception is expected to be outside the established scope.

    """
    request = _request(
        tmp_path,
        'def operation():\n    """Operate.\n\n    Raises\n    ------\n'
        f'    KeyError\n        Possible exception.\n    """\n    {body}\n',
        "operation",
    )
    assert request.function_record.exceptions_confidence is api.Confidence.EXPLICIT
    assert [error.observed for error in verify_raises_ghosts(request)] == (["KeyError"] if ghost else [])


@pytest.mark.parametrize("depth", [0, 1])
def test_review_propagated_unknown_types_respect_documentation_depth(tmp_path: Path, depth: int) -> None:
    """An unknown outside documentary scope does not hide a legitimate out-of-scope claim.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory containing the caller and callee.
    depth : int
        Maximum call distance included in the documentary comparison.

    """
    request = _request(
        tmp_path,
        '''
        def leaf():
            raise errors[0]

        def operation():
            """Operate.

            Raises
            ------
            KeyError
                Possible propagated exception.
            """
            leaf()
        ''',
        "operation",
    )
    assert any(exception.propagation_depth == 1 for exception in request.function_record.exceptions)
    errors = verify_raises_ghosts(replace(request, exception_documentation_depth=depth))
    assert [error.observed for error in errors] == (["KeyError"] if depth == 0 else [])


def test_review_class_object_members_are_not_ghost_attributes(tmp_path: Path) -> None:
    """A class docstring can document type members as well as instance members.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.

    """
    request = _request(
        tmp_path,
        '''
        class Container:
            """Container.

            Attributes
            ----------
            __name__ : str
                Class name.
            __mro__ : tuple
                Method resolution order.
            legacy : int
                Truly absent member.
            """
            pass
        ''',
        "Container",
    )
    assert [error.attribute_name for error in verify_attributes_ghosts(request)] == ["legacy"]


@pytest.mark.parametrize(
    ("prefix", "parameters", "body", "expected"),
    [
        ("", "", "error = ValueError()\n    raise error", []),
        ("", "error", "raise error", []),
        ("def make_error():\n    return ValueError()\n", "", "raise make_error()", []),
        ("", "ValueError", "raise ValueError()", []),
        ("def ValueError():\n    return TypeError()\n", "", "raise ValueError()", []),
        ("from builtins import ValueError as Invalid\n", "", "raise Invalid()", []),
        ("", "", "raise KeyError()", ["ValueError"]),
    ],
)
def test_review2_callable_ghosts_require_a_resolved_exception_type(
    tmp_path: Path, prefix: str, parameters: str, body: str, expected: list[str]
) -> None:
    """A valid expression name is neither an absence proof nor a missing type requirement.

    Parameters
    ----------
    tmp_path : Path
        Temporary project directory.
    prefix : str
        Module declarations controlling visible exception bindings.
    parameters : str
        Function parameter declarations that may shadow those bindings.
    body : str
        Function implementation containing the raised expression.
    expected : list[str]
        Documented exception names expected in the ghost findings.

    """
    request = _request(
        tmp_path,
        f'{prefix}\ndef operation({parameters}):\n    """Operate.\n\n    Raises\n    ------\n'
        f'    ValueError\n        Possible failure.\n    """\n    {body}\n',
        "operation",
    )
    assert [error.observed for error in verify_raises_ghosts(request)] == expected
    if not expected:
        assert not [error for error in verify(request).errors if error.dmt_code == "DMT-4001"]
