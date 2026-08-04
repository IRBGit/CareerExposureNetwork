from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class VerificationResult:
    """Result returned by a real or mocked identity provider."""

    status: str
    reference_token: str
    notes: str = ""


class VerificationProvider(ABC):
    """Interface that every verification provider must implement."""

    @abstractmethod
    def submit(
        self,
        user_id: int,
        document_uploaded: bool,
    ) -> VerificationResult:
        raise NotImplementedError

    @abstractmethod
    def check_status(
        self,
        reference_token: str,
    ) -> VerificationResult:
        raise NotImplementedError


class MockVerificationProvider(VerificationProvider):
    """
    Mock provider used for the classroom MVP.

    It does not store the uploaded identity document. It only returns
    a status and an opaque reference token.
    """

    def submit(
        self,
        user_id: int,
        document_uploaded: bool,
    ) -> VerificationResult:
        timestamp = int(datetime.now(timezone.utc).timestamp())
        reference_token = f"mock-{user_id}-{timestamp}"

        if document_uploaded:
            return VerificationResult(
                status="verified",
                reference_token=reference_token,
                notes=(
                    "Identity automatically approved by the "
                    "mock verification provider."
                ),
            )

        return VerificationResult(
            status="pending",
            reference_token=reference_token,
            notes="No identity document was submitted.",
        )

    def check_status(
        self,
        reference_token: str,
    ) -> VerificationResult:
        return VerificationResult(
            status="verified",
            reference_token=reference_token,
            notes=(
                "Identity approved by the mock "
                "verification provider."
            ),
        )


def get_verification_provider() -> VerificationProvider:
    """
    Return the currently active verification provider.

    A real provider can replace this mock provider later without
    changing the registration and login routes.
    """

    return MockVerificationProvider()