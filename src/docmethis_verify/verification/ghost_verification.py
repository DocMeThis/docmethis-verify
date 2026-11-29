# Copyright (c) 2026 DocMeThis SAS. All rights reserved.

"""Ghost claims requiring the complete existence facts supplied by Extract."""

from keyword import iskeyword

from docmethis_extract_python.api import ClassRecord, FunctionRecord, ReturnValueStatus

from docmethis_verify.dmt import DMT_3002, DMT_5102
from docmethis_verify.models.contracts import VerificationError, VerificationRequest
from docmethis_verify.models.enums import PatchGranularity, VerificationErrorType
from docmethis_verify.return_annotations import ReturnAnnotationKind, classify_return_annotation

__all__ = ["verify_attributes_ghosts", "verify_returns_ghosts"]


def verify_attributes_ghosts(request: VerificationRequest) -> list[VerificationError]:
    """Compare explicit attribute names only when the effective inventory is complete.

    Parameters
    ----------
    request : VerificationRequest
        Class facts and canonical documented attributes, without an emission policy.

    Returns
    -------
    list[VerificationError]
        One entry-level finding per absent name, or no finding for incomplete facts.

    """
    record = request.function_record
    if not isinstance(record, ClassRecord) or record.effective_attribute_inventory is None:
        return []
    known = set(record.effective_attribute_inventory)
    seen: set[str] = set()
    errors: list[VerificationError] = []
    for attribute in request.generated_docstring.attributes:
        name = attribute.name
        if not name.isidentifier() or iskeyword(name) or name in known or name in seen:
            continue
        seen.add(name)
        errors.append(
            VerificationError(
                error_type=VerificationErrorType.ATTRIBUTE_GHOST,
                section="Attributes",
                granularity=PatchGranularity.ENTRY,
                detail=f"attribute '{name}' is documented but absent from the effective class inventory",
                attribute_name=name,
                observed=name,
                dmt_code=DMT_5102,
            ),
        )
    return errors


def verify_returns_ghosts(request: VerificationRequest) -> list[VerificationError]:
    """Report a typed value promise only when the implementation cannot produce one.

    Parameters
    ----------
    request : VerificationRequest
        Function facts, documented return and optional module context for type aliases.

    Returns
    -------
    list[VerificationError]
        A section-level finding, excluding explicit no-value documentation and unknown claims.

    """
    record = request.function_record
    documented = request.generated_docstring.returns
    if not isinstance(record, FunctionRecord) or record.return_value_status is not ReturnValueStatus.PROVEN_ABSENT:
        return []
    if record.parent_class is not None and not _known_method_binding(request, record):
        return []
    if documented is None or documented.annotation is None:
        return []
    annotation = documented.annotation
    name, separator, type_text = annotation.partition(":")
    if separator and all(part.strip().isidentifier() and not iskeyword(part.strip()) for part in name.split(",")):
        annotation = type_text.strip()
    kind = classify_return_annotation(annotation, module=request.module_record)
    if kind not in {ReturnAnnotationKind.VALUE, ReturnAnnotationKind.NULLABLE}:
        return []
    return [
        VerificationError(
            error_type=VerificationErrorType.RETURNS_GHOST,
            section="Returns",
            granularity=PatchGranularity.SECTION,
            detail=f"return value '{documented.annotation}' is documented but no non-None value can be produced",
            expected="no_value",
            observed=documented.annotation,
            dmt_code=DMT_3002,
        ),
    ]


def _known_method_binding(request: VerificationRequest, record: FunctionRecord) -> bool:
    """Require a known class binding before inferring an exposed method's behavior.

    Parameters
    ----------
    request : VerificationRequest
        Request supplying the matching module and class context.
    record : FunctionRecord
        Method whose lexical definition is compared with its owning class's bindings.

    Returns
    -------
    bool
        Whether the owner has a complete effective inventory and no recorded attribute shadows the method.

    """
    if request.module_record is None:
        return False
    owner = next(
        (
            class_
            for class_ in request.module_record.classes
            if class_.qualified_name == record.parent_class and class_.line_start <= record.line_start <= class_.line_end
        ),
        None,
    )
    name = record.qualified_name.rsplit(".", maxsplit=1)[-1]
    return (
        owner is not None
        and owner.effective_attribute_inventory is not None
        and name not in owner.class_attributes
        and name not in owner.instance_attributes
    )
