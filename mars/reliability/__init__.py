"""Small shared reliability vocabulary; execution remains owned by TaskManager."""

from mars.reliability.policy import FailureClassification, RetryPolicy, classify_failure

__all__ = ["FailureClassification", "RetryPolicy", "classify_failure"]
