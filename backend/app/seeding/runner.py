"""Idempotent, batched PostgreSQL seed runner for SupportIQ."""

import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.db.session import create_db_engine, create_session_factory
from app.models.commerce import Order, OrderItem, Product, Refund
from app.models.conversation import Conversation, Feedback, Message, Ticket, TicketMessage
from app.models.user import User
from app.seeding.config import SeedConfig, ensure_safe_seed_environment
from app.seeding.conversations import generate_conversations_and_messages
from app.seeding.feedback import generate_feedback
from app.seeding.orders import generate_orders_and_items
from app.seeding.products import generate_products
from app.seeding.refunds import generate_refunds
from app.seeding.tickets import generate_tickets_and_messages
from app.seeding.users import generate_users
from app.seeding.validators import (
    DataQualityReport,
    validate_database_quality,
    validate_generated_dataset,
)
from app.services.authorization_service import ensure_reference_roles


@dataclass
class SeedReport:
    """Execution summary returned by run_seed()."""

    profile: str
    seed: int
    dry_run: bool
    validate_only: bool
    duration_seconds: float
    quality_report: DataQualityReport


async def _batch_insert_ignore(
    db: AsyncSession,
    model: Any,
    rows: list[dict[str, Any]],
    *,
    conflict_target: list[str],
    batch_size: int = 1000,
) -> None:
    if not rows:
        return
    for start in range(0, len(rows), batch_size):
        chunk = rows[start : start + batch_size]
        stmt = pg_insert(model).values(chunk).on_conflict_do_nothing(index_elements=conflict_target)
        await db.execute(stmt)


async def run_seed(
    settings: Settings,
    config: SeedConfig,
    *,
    dry_run: bool = False,
    validate_only: bool = False,
    engine: AsyncEngine | None = None,
) -> SeedReport:
    """Generate, validate, and idempotently insert synthetic data into PostgreSQL."""
    start_ts = time.perf_counter()
    ensure_safe_seed_environment(settings)

    owns_engine = engine is None
    active_engine = engine or create_db_engine(settings)
    factory = create_session_factory(active_engine)

    try:
        if validate_only:
            async with factory() as session:
                report = await validate_database_quality(session)
            report.duration_seconds = round(time.perf_counter() - start_ts, 3)
            return SeedReport(
                profile=config.profile.value,
                seed=config.seed,
                dry_run=False,
                validate_only=True,
                duration_seconds=report.duration_seconds,
                quality_report=report,
            )

        async with factory() as session:
            roles_map = await ensure_reference_roles(session)
            role_ids = {name: r.id for name, r in roles_map.items()}
            if dry_run:
                await session.rollback()
            else:
                await session.commit()

        users, user_groups = generate_users(config, role_ids)
        products = generate_products(config)
        orders, order_items = generate_orders_and_items(config, user_groups["customers"], products)
        refunds = generate_refunds(config, orders, user_groups["agents"])
        conversations, messages, conv_topics = generate_conversations_and_messages(
            config, user_groups["customers"]
        )
        tickets, ticket_messages = generate_tickets_and_messages(
            config, conversations, orders, user_groups["agents"]
        )
        feedback = generate_feedback(config, conv_topics)

        in_mem_report = validate_generated_dataset(
            config,
            users=users,
            products=products,
            orders=orders,
            order_items=order_items,
            refunds=refunds,
            conversations=conversations,
            messages=messages,
            tickets=tickets,
            ticket_messages=ticket_messages,
            feedback=feedback,
        )
        if not in_mem_report.passed:
            raise RuntimeError(f"Generated dataset validation failed: {in_mem_report.failures}")

        if dry_run:
            elapsed = round(time.perf_counter() - start_ts, 3)
            in_mem_report.duration_seconds = elapsed
            return SeedReport(
                profile=config.profile.value,
                seed=config.seed,
                dry_run=True,
                validate_only=False,
                duration_seconds=elapsed,
                quality_report=in_mem_report,
            )

        async with factory() as session:
            try:
                await _batch_insert_ignore(session, User, users, conflict_target=["email"])
                await _batch_insert_ignore(session, Product, products, conflict_target=["sku"])
                await _batch_insert_ignore(session, Order, orders, conflict_target=["order_number"])
                await _batch_insert_ignore(session, OrderItem, order_items, conflict_target=["id"])
                await _batch_insert_ignore(
                    session, Refund, refunds, conflict_target=["refund_number"]
                )
                await _batch_insert_ignore(
                    session, Conversation, conversations, conflict_target=["id"]
                )
                await _batch_insert_ignore(session, Message, messages, conflict_target=["id"])
                await _batch_insert_ignore(
                    session, Ticket, tickets, conflict_target=["ticket_number"]
                )
                await _batch_insert_ignore(
                    session, TicketMessage, ticket_messages, conflict_target=["id"]
                )
                await _batch_insert_ignore(
                    session, Feedback, feedback, conflict_target=["message_id"]
                )
                await session.commit()
            except Exception:
                await session.rollback()
                raise

            db_report = await validate_database_quality(session)

        elapsed = round(time.perf_counter() - start_ts, 3)
        db_report.duration_seconds = elapsed
        return SeedReport(
            profile=config.profile.value,
            seed=config.seed,
            dry_run=False,
            validate_only=False,
            duration_seconds=elapsed,
            quality_report=db_report,
        )
    finally:
        if owns_engine:
            await active_engine.dispose()
