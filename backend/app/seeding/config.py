"""Configuration and dataset profile definitions for synthetic data seeding."""

import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from app.core.config import Settings

SEED_NAMESPACE = uuid.UUID("c4b7c92a-6e1b-4c4e-9b1f-9a2d6b4c8e01")
SYNTHETIC_EMAIL_DOMAIN = "shopease.synthetic"
DEFAULT_REFERENCE_TIME = datetime(2026, 12, 29, 12, 0, 0, tzinfo=UTC)


class SeedProfile(StrEnum):
    """Supported synthetic dataset size profiles."""

    SMALL = "small"
    STANDARD = "standard"
    LARGE = "large"


@dataclass(frozen=True)
class ProfileCounts:
    """Exact target record counts for a seeding profile."""

    customers: int
    agents: int
    admins: int
    products: int
    orders: int
    refunds: int
    conversations: int
    tickets: int
    feedback: int


PROFILE_COUNTS: dict[SeedProfile, ProfileCounts] = {
    SeedProfile.SMALL: ProfileCounts(
        customers=20,
        agents=3,
        admins=1,
        products=25,
        orders=40,
        refunds=10,
        conversations=20,
        tickets=10,
        feedback=15,
    ),
    SeedProfile.STANDARD: ProfileCounts(
        customers=1000,
        agents=20,
        admins=2,
        products=500,
        orders=5000,
        refunds=750,
        conversations=2000,
        tickets=500,
        feedback=1000,
    ),
    SeedProfile.LARGE: ProfileCounts(
        customers=2000,
        agents=40,
        admins=4,
        products=1000,
        orders=10000,
        refunds=1500,
        conversations=4000,
        tickets=1000,
        feedback=2000,
    ),
}


@dataclass(frozen=True)
class SeedConfig:
    """Runtime configuration for synthetic data generation and validation."""

    profile: SeedProfile = SeedProfile.STANDARD
    seed: int = 42
    reference_time: datetime = DEFAULT_REFERENCE_TIME
    demo_customer_password: str = ""
    demo_agent_password: str = ""
    demo_admin_password: str = ""

    @property
    def counts(self) -> ProfileCounts:
        """Return target counts for the active profile."""
        return PROFILE_COUNTS[self.profile]

    @classmethod
    def from_env(
        cls,
        *,
        profile: SeedProfile = SeedProfile.STANDARD,
        seed: int = 42,
        reference_time: datetime = DEFAULT_REFERENCE_TIME,
    ) -> "SeedConfig":
        """Load demo account passwords from local environment variables."""
        return cls(
            profile=profile,
            seed=seed,
            reference_time=reference_time,
            demo_customer_password=os.getenv("DEMO_CUSTOMER_PASSWORD", ""),
            demo_agent_password=os.getenv("DEMO_AGENT_PASSWORD", ""),
            demo_admin_password=os.getenv("DEMO_ADMIN_PASSWORD", ""),
        )


def deterministic_uuid(seed: int, profile: SeedProfile, entity: str, index: int | str) -> uuid.UUID:
    """Generate a reproducible UUIDv5 for idempotent seeding."""
    return uuid.uuid5(SEED_NAMESPACE, f"supportiq:{seed}:{profile.value}:{entity}:{index}")


def ensure_safe_seed_environment(settings: Settings) -> None:
    """Block synthetic seeding in production or non-local/non-test environments."""
    if settings.app_env not in {"local", "dev", "test"}:
        raise RuntimeError(f"Refusing to seed synthetic data in APP_ENV='{settings.app_env}'.")
    if settings.database_url:
        db_name = settings.database_url.rsplit("/", 1)[-1].split("?", 1)[0].lower()
        if "prod" in db_name or "production" in db_name:
            raise RuntimeError(f"Refusing to seed production-named database: {db_name}")
