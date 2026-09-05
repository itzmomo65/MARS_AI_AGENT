from dataclasses import dataclass
from enum import StrEnum


class FailureClassification(StrEnum):
    TRANSIENT = "transient_failure"
    TIMEOUT = "timeout"
    CANCELLATION = "cancellation"
    VALIDATION = "validation_failure"
    PERMISSION = "permission_failure"
    CONFIRMATION = "confirmation_required"
    TOOL = "tool_failure"
    PERMANENT = "permanent_failure"
    RECOVERY_REQUIRED = "recovery_required"


@dataclass(frozen=True)
class RetryPolicy:
    max_retries: int = 2
    backoff_seconds: float = 0.25

    def delay_for(self, attempt: int) -> float:
        return min(30.0, max(0.0, self.backoff_seconds) * (2 ** max(0, attempt - 1)))


def classify_failure(message: str | None) -> FailureClassification:
    value = (message or "").lower()
    if "time" in value and ("out" in value or "limit" in value): return FailureClassification.TIMEOUT
    if "permission" in value or "denied" in value: return FailureClassification.PERMISSION
    if "confirm" in value: return FailureClassification.CONFIRMATION
    if "valid" in value or "unknown tool" in value: return FailureClassification.VALIDATION
    if "recover" in value or "interrupted" in value: return FailureClassification.RECOVERY_REQUIRED
    if "connection" in value or "temporar" in value or "unavailable" in value: return FailureClassification.TRANSIENT
    return FailureClassification.TOOL
