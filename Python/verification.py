from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass
class VerificationResult:
    """What any provider hands back after a (real or mock) verification check."""
    status: str            # "pending", "verified", or "rejected"
    reference_token: str   # opaque token to store -- never the actual ID document
    notes: str = ""


class VerificationProvider(ABC):
    """Common interface every identity verification provider must implement."""

    @abstractmethod
    def submit(self, user_id: int, document_uploaded: bool) -> VerificationResult:
        """Submit a user for verification. Returns the initial result (usually 'pending')."""
        raise NotImplementedError

    @abstractmethod
    def check_status(self, reference_token: str) -> VerificationResult:
        """Look up the current status for a previously-submitted verification."""
        raise NotImplementedError


class MockVerificationProvider(VerificationProvider):
    """
    Placeholder provider for the MVP. Never touches a real ID document --
    it only ever produces a status and a reference token, per the brief's
    safety requirement to store no sensitive identity documents.
    """

    def submit(self, user_id: int, document_uploaded: bool) -> VerificationResult:
        reference_token = f"mock-{user_id}-{int(datetime.utcnow().timestamp())}"
        notes = (
            "Document submitted; awaiting mock review."
            if document_uploaded
            else "No document submitted."
        )
        return VerificationResult(status="pending", reference_token=reference_token, notes=notes)

    def check_status(self, reference_token: str) -> VerificationResult:
        return VerificationResult(status="pending", reference_token=reference_token)


def get_verification_provider() -> VerificationProvider:
    """
    Single point of control for which provider is active. Swapping to a
    real provider later means adding a new class above and changing the
    return value here -- nothing else in the codebase needs to change.
    """
    return MockVerificationProvider()
