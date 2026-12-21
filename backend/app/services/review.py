"""Verification status state machine (doc section 6.3). Independent of processing_status."""

from app.models import NormalizedDocument, ReviewRecord
from app.schemas.enums import VerificationStatus as V

ALLOWED_TRANSITIONS: dict[V, set[V]] = {
    V.UNVERIFIED: {V.UNDER_REVIEW, V.EXCLUDED},
    V.UNDER_REVIEW: {V.CORROBORATED, V.DISPUTED, V.EXCLUDED, V.UNVERIFIED},
    V.CORROBORATED: {V.UNDER_REVIEW},
    V.DISPUTED: {V.UNDER_REVIEW},
    V.EXCLUDED: {V.UNDER_REVIEW},
}

# Final decisions need a written reason, so the review trail is meaningful.
REQUIRES_COMMENT = {V.CORROBORATED, V.DISPUTED, V.EXCLUDED}


class InvalidTransition(ValueError):
    pass


def apply_review(
    doc: NormalizedDocument, to_status: V, *, reviewer: str, comment: str | None
) -> ReviewRecord:
    current = doc.verification_status
    if to_status not in ALLOWED_TRANSITIONS[current]:
        allowed = ", ".join(sorted(s.value for s in ALLOWED_TRANSITIONS[current]))
        raise InvalidTransition(
            f"cannot move from {current.value} to {to_status.value} (allowed: {allowed})"
        )
    if to_status in REQUIRES_COMMENT and not (comment and comment.strip()):
        raise InvalidTransition(f"a comment is required to set {to_status.value}")
    doc.verification_status = to_status
    return ReviewRecord(
        document_id=doc.document_id,
        reviewer=reviewer,
        from_status=current,
        to_status=to_status,
        comment=comment,
    )
