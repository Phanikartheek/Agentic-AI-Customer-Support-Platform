"""Synthetic user generation (customers, agents, admins, and demo accounts)."""

import random
from datetime import timedelta
from typing import Any

from faker import Faker

from app.core.security import hash_password
from app.seeding.config import (
    SYNTHETIC_EMAIL_DOMAIN,
    SeedConfig,
    deterministic_uuid,
)

DEMO_CUSTOMER_A_EMAIL = f"maya.demo@{SYNTHETIC_EMAIL_DOMAIN}"
DEMO_CUSTOMER_B_EMAIL = f"arjun.demo@{SYNTHETIC_EMAIL_DOMAIN}"
DEMO_AGENT_EMAIL = f"priya.agent@{SYNTHETIC_EMAIL_DOMAIN}"
DEMO_ADMIN_EMAIL = f"marcus.admin@{SYNTHETIC_EMAIL_DOMAIN}"


def generate_users(
    config: SeedConfig,
    role_ids: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Generate deterministic synthetic customers, agents, admins, and demo accounts."""
    for label, pw in (
        ("DEMO_CUSTOMER_PASSWORD", config.demo_customer_password),
        ("DEMO_AGENT_PASSWORD", config.demo_agent_password),
        ("DEMO_ADMIN_PASSWORD", config.demo_admin_password),
    ):
        if len(pw) < 8:
            raise RuntimeError(f"{label} must be set (min 8 chars) in environment/.env to seed.")

    faker = Faker("en_IN")
    faker.seed_instance(config.seed)
    rng = random.Random(config.seed)

    demo_cust_hash = hash_password(config.demo_customer_password)
    demo_agent_hash = hash_password(config.demo_agent_password)
    demo_admin_hash = hash_password(config.demo_admin_password)
    bulk_synth_hash = hash_password(f"SyntheticBulk-{config.seed}-Pass9!")

    counts = config.counts
    users: list[dict[str, Any]] = []
    customers: list[dict[str, Any]] = []
    agents: list[dict[str, Any]] = []
    admins: list[dict[str, Any]] = []

    def _add_user(
        *,
        entity: str,
        idx: int,
        role_name: str,
        email: str,
        full_name: str,
        pw_hash: str,
        is_active: bool = True,
    ) -> dict[str, Any]:
        row = {
            "id": deterministic_uuid(config.seed, config.profile, entity, idx),
            "role_id": role_ids[role_name],
            "email": email.lower(),
            "password_hash": pw_hash,
            "full_name": full_name,
            "is_active": is_active,
            "created_at": config.reference_time - timedelta(days=rng.randint(30, 365)),
        }
        users.append(row)
        return row

    # Designated development demo accounts
    cust_a = _add_user(
        entity="demo_customer",
        idx=1,
        role_name="customer",
        email=DEMO_CUSTOMER_A_EMAIL,
        full_name="Maya Nair",
        pw_hash=demo_cust_hash,
    )
    cust_b = _add_user(
        entity="demo_customer",
        idx=2,
        role_name="customer",
        email=DEMO_CUSTOMER_B_EMAIL,
        full_name="Arjun Verma",
        pw_hash=demo_cust_hash,
    )
    customers.extend([cust_a, cust_b])

    demo_agent = _add_user(
        entity="demo_agent",
        idx=1,
        role_name="agent",
        email=DEMO_AGENT_EMAIL,
        full_name="Priya Deshmukh",
        pw_hash=demo_agent_hash,
    )
    agents.append(demo_agent)

    demo_admin = _add_user(
        entity="demo_admin",
        idx=1,
        role_name="admin",
        email=DEMO_ADMIN_EMAIL,
        full_name="Marcus Kulkarni",
        pw_hash=demo_admin_hash,
    )
    admins.append(demo_admin)

    # Bulk synthetic customers
    for i in range(3, counts.customers + 1):
        name = faker.name()
        row = _add_user(
            entity="customer",
            idx=i,
            role_name="customer",
            email=f"customer.{config.seed}.{i:04d}@{SYNTHETIC_EMAIL_DOMAIN}",
            full_name=name,
            pw_hash=bulk_synth_hash,
        )
        customers.append(row)

    # Bulk synthetic agents
    for i in range(2, counts.agents + 1):
        row = _add_user(
            entity="agent",
            idx=i,
            role_name="agent",
            email=f"agent.{config.seed}.{i:03d}@{SYNTHETIC_EMAIL_DOMAIN}",
            full_name=faker.name(),
            pw_hash=bulk_synth_hash,
        )
        agents.append(row)

    # Bulk synthetic admins
    for i in range(2, counts.admins + 1):
        row = _add_user(
            entity="admin",
            idx=i,
            role_name="admin",
            email=f"admin.{config.seed}.{i:02d}@{SYNTHETIC_EMAIL_DOMAIN}",
            full_name=faker.name(),
            pw_hash=bulk_synth_hash,
        )
        admins.append(row)

    return users, {"customers": customers, "agents": agents, "admins": admins}
