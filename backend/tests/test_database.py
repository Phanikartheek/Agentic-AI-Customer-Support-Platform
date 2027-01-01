"""Comprehensive PostgreSQL, SQLAlchemy, pgvector, FTS, and Alembic tests."""

import asyncio
import os
import re
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import pytest
import pytest_asyncio
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

import app.models  # noqa: F401
from alembic import command
from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import check_db_health, create_db_engine, create_session_factory, get_db
from app.models import (
    AIExecutionLog,
    AuditLog,
    Conversation,
    Document,
    DocumentChunk,
    Embedding,
    Feedback,
    Message,
    Order,
    OrderItem,
    Product,
    Refund,
    Role,
    Ticket,
    TicketMessage,
    User,
)

pytestmark = pytest.mark.postgres

BACKEND_DIR = Path(__file__).resolve().parent.parent
_DISPOSABLE_DB_PATTERN = re.compile(r"^supportiq_tmp_test_[0-9a-f]{12}$")
_PROTECTED_DB_NAMES = frozenset(
    {
        "postgres",
        "template0",
        "template1",
        "supportiq",
        "supportiq_db",
        "prod",
        "production",
        "staging",
        "dev",
    }
)


def _get_admin_db_url() -> str:
    env_test_url = os.getenv("TEST_DATABASE_ADMIN_URL")
    if env_test_url:
        return env_test_url
    settings = get_settings()
    assert settings.database_url, "DATABASE_URL must be set in .env for database tests."
    return settings.database_url


def _extract_db_name(dsn: str) -> str:
    return dsn.rsplit("/", 1)[1].split("?", 1)[0]


def _replace_db_name(dsn: str, new_db: str) -> str:
    base, _ = dsn.rsplit("/", 1)
    return f"{base}/{new_db}"


def _to_asyncpg_dsn(sqlalchemy_dsn: str) -> str:
    return sqlalchemy_dsn.replace("postgresql+asyncpg://", "postgresql://", 1)


def _generate_disposable_db_name() -> str:
    return f"supportiq_tmp_test_{uuid.uuid4().hex[:12]}"


def _validate_disposable_db_name(db_name: str, admin_dsn: str) -> None:
    protected = _PROTECTED_DB_NAMES | {_extract_db_name(admin_dsn).lower()}
    if db_name.lower() in protected:
        raise ValueError(f"Refusing to operate on protected database: {db_name}")
    if not _DISPOSABLE_DB_PATTERN.fullmatch(db_name):
        raise ValueError(f"Invalid disposable test database name: {db_name}")


async def _create_disposable_db(admin_dsn: str, db_name: str, created_registry: set[str]) -> None:
    _validate_disposable_db_name(db_name, admin_dsn)
    conn = await asyncpg.connect(_to_asyncpg_dsn(admin_dsn))
    try:
        await conn.execute(f'CREATE DATABASE "{db_name}"')
        created_registry.add(db_name)
    finally:
        await conn.close()


async def _drop_disposable_db(admin_dsn: str, db_name: str, created_registry: set[str]) -> None:
    _validate_disposable_db_name(db_name, admin_dsn)
    if db_name not in created_registry:
        raise RuntimeError(f"Refusing to drop database not created by this run: {db_name}")
    conn = await asyncpg.connect(_to_asyncpg_dsn(admin_dsn))
    try:
        await conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = $1 AND pid <> pg_backend_pid()",
            db_name,
        )
        await conn.execute(f'DROP DATABASE "{db_name}"')
        created_registry.discard(db_name)
    finally:
        await conn.close()


@asynccontextmanager
async def disposable_database(admin_dsn: str) -> AsyncGenerator[tuple[str, str]]:
    """Create a unique per-run disposable DB and always clean it up on exit."""
    created_registry: set[str] = set()
    db_name = _generate_disposable_db_name()
    db_url = _replace_db_name(admin_dsn, db_name)
    await _create_disposable_db(admin_dsn, db_name, created_registry)
    try:
        yield db_name, db_url
    finally:
        if db_name in created_registry:
            await _drop_disposable_db(admin_dsn, db_name, created_registry)


def _run_alembic(db_url: str, action: str, target: str = "head") -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    if action == "upgrade":
        command.upgrade(cfg, target)
    elif action == "downgrade":
        command.downgrade(cfg, target)


@pytest_asyncio.fixture(scope="module")
async def db_engine() -> AsyncGenerator[AsyncEngine]:
    """Provision an isolated disposable PostgreSQL DB with migrations applied."""
    admin_dsn = _get_admin_db_url()
    async with disposable_database(admin_dsn) as (_, test_db_url):
        await asyncio.to_thread(_run_alembic, test_db_url, "upgrade", "head")
        test_settings = Settings(_env_file=None, database_url=test_db_url, app_env="test")
        engine = create_db_engine(test_settings)
        try:
            yield engine
        finally:
            await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncGenerator[AsyncSession]:
    """Provide an AsyncSession that rolls back after each test."""
    factory = create_session_factory(db_engine)
    async with factory() as session:
        yield session
        await session.rollback()


def test_all_16_models_registered_in_metadata() -> None:
    """Verify Base.metadata contains all 16 documented tables."""
    expected = {
        "roles",
        "users",
        "products",
        "orders",
        "order_items",
        "refunds",
        "conversations",
        "messages",
        "tickets",
        "ticket_messages",
        "documents",
        "document_chunks",
        "embeddings",
        "feedback",
        "audit_logs",
        "ai_execution_logs",
    }
    assert expected == set(Base.metadata.tables.keys())


@pytest.mark.asyncio
async def test_database_connection_and_all_16_tables_exist(db_engine: AsyncEngine) -> None:
    """Verify SELECT 1 health check and presence of all 16 tables + alembic_version."""
    assert await check_db_health(db_engine) is True

    async with db_engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
            )
        )
        tables = {row[0] for row in result.fetchall()}

    assert "alembic_version" in tables
    assert set(Base.metadata.tables.keys()).issubset(tables)


@pytest.mark.asyncio
async def test_transaction_commit_and_rollback(db_engine: AsyncEngine) -> None:
    """Verify committed rows persist and rolled-back rows do not."""
    factory = create_session_factory(db_engine)
    committed_role_name = f"role_commit_{uuid.uuid4().hex[:8]}"
    rolled_back_role_name = f"role_rollback_{uuid.uuid4().hex[:8]}"

    async with factory() as session:
        session.add(Role(name=committed_role_name, description="Committed"))
        await session.commit()

    async with factory() as session:
        session.add(Role(name=rolled_back_role_name, description="Rolled back"))
        await session.rollback()

    async with factory() as session:
        res1 = await session.scalar(select(Role).where(Role.name == committed_role_name))
        res2 = await session.scalar(select(Role).where(Role.name == rolled_back_role_name))
        assert res1 is not None
        assert res2 is None
        await session.delete(res1)
        await session.commit()


@pytest.mark.asyncio
async def test_constraints_reject_invalid_data(db_session: AsyncSession) -> None:
    """Verify unique, FK, NOT NULL, and CHECK constraints reject invalid records."""
    role = Role(name=f"cust_{uuid.uuid4().hex[:8]}")
    db_session.add(role)
    await db_session.flush()

    user = User(
        role_id=role.id,
        email=f"user_{uuid.uuid4().hex[:8]}@shopease.synthetic",
        password_hash="synthetic_hash",
        full_name="Synthetic User",
    )
    db_session.add(user)
    await db_session.flush()

    # Duplicate email violates unique constraint
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                User(
                    role_id=role.id,
                    email=user.email,
                    password_hash="synthetic_hash",
                    full_name="Duplicate",
                )
            )
            await db_session.flush()

    # Negative product price violates CHECK (price >= 0)
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Product(
                    sku=f"SKU-{uuid.uuid4().hex[:6]}",
                    name="Bad Price",
                    category="electronics",
                    price=Decimal("-5.00"),
                    is_returnable=True,
                    stock_qty=1,
                )
            )
            await db_session.flush()

    # Invalid feedback rating violates CHECK (rating IN (-1, 1))
    conv = Conversation(user_id=user.id, status="active")
    db_session.add(conv)
    await db_session.flush()
    msg = Message(conversation_id=conv.id, sender_type="ai", content="Hello")
    db_session.add(msg)
    await db_session.flush()

    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(Feedback(message_id=msg.id, user_id=user.id, rating=5))
            await db_session.flush()


@pytest.mark.asyncio
async def test_relationships_ownership_jsonb_and_cascades(db_session: AsyncSession) -> None:
    """Verify multi-FK relationships, ownership isolation, JSONB fields, and cascades."""
    cust_role = Role(name=f"customer_{uuid.uuid4().hex[:6]}")
    agent_role = Role(name=f"agent_{uuid.uuid4().hex[:6]}")
    db_session.add_all([cust_role, agent_role])
    await db_session.flush()

    alice = User(
        role_id=cust_role.id,
        email=f"alice_{uuid.uuid4().hex[:6]}@shopease.synthetic",
        password_hash="hash",
        full_name="Alice Synthetic",
    )
    bob = User(
        role_id=cust_role.id,
        email=f"bob_{uuid.uuid4().hex[:6]}@shopease.synthetic",
        password_hash="hash",
        full_name="Bob Synthetic",
    )
    agent = User(
        role_id=agent_role.id,
        email=f"agent_{uuid.uuid4().hex[:6]}@shopease.synthetic",
        password_hash="hash",
        full_name="Priya Synthetic",
    )
    db_session.add_all([alice, bob, agent])
    await db_session.flush()

    product = Product(
        sku=f"SKU-{uuid.uuid4().hex[:6]}",
        name="Wireless Headphones",
        category="electronics",
        price=Decimal("99.99"),
        is_returnable=True,
        specs_json={"battery_hours": 30, "bluetooth": "5.3"},
        stock_qty=10,
    )
    db_session.add(product)
    await db_session.flush()

    alice_order = Order(
        order_number=f"ORD-{uuid.uuid4().hex[:6]}",
        user_id=alice.id,
        status="delivered",
        total_amount=Decimal("99.99"),
    )
    db_session.add(alice_order)
    await db_session.flush()

    item = OrderItem(
        order_id=alice_order.id,
        product_id=product.id,
        quantity=1,
        unit_price=Decimal("99.99"),
        category_snapshot="electronics",
    )
    refund = Refund(
        refund_number=f"REF-{uuid.uuid4().hex[:6]}",
        order_id=alice_order.id,
        user_id=alice.id,
        amount=Decimal("99.99"),
        status="approved",
        approved_by_agent_id=agent.id,
    )
    conv = Conversation(user_id=alice.id, status="escalated")
    db_session.add_all([item, refund, conv])
    await db_session.flush()

    msg = Message(
        conversation_id=conv.id,
        sender_type="ai",
        content="Escalating to agent.",
        citations_json=[{"doc": "return_policy", "chunk": 0}],
    )
    ticket = Ticket(
        ticket_number=f"TKT-{uuid.uuid4().hex[:6]}",
        conversation_id=conv.id,
        user_id=alice.id,
        assigned_agent_id=agent.id,
        order_id=alice_order.id,
        category="complaints",
        escalation_reason="damaged_product",
        ai_summary="Customer reported damaged headphones.",
        status="open",
    )
    db_session.add_all([msg, ticket])
    await db_session.flush()

    t_msg = TicketMessage(
        ticket_id=ticket.id,
        sender_id=agent.id,
        sender_role="agent",
        content="Reviewing your case.",
    )
    audit = AuditLog(
        actor_user_id=alice.id,
        action="order.view",
        resource_type="order",
        resource_id=alice_order.order_number,
        outcome="success",
        details_json={"source": "chat"},
    )
    ai_log = AIExecutionLog(
        conversation_id=conv.id,
        prompt_version="v1.0",
        provider="gemini",
        model_id="gemini-2.0-flash",
        latency_ms=420,
        validation_passed=True,
        escalated=True,
    )
    db_session.add_all([t_msg, audit, ai_log])
    await db_session.flush()

    # Customer ownership isolation check: Bob cannot query Alice's order, refund, or ticket
    bob_lookup = await db_session.scalar(
        select(Order).where(Order.order_number == alice_order.order_number, Order.user_id == bob.id)
    )
    assert bob_lookup is None
    bob_refund = await db_session.scalar(
        select(Refund).where(Refund.refund_number == refund.refund_number, Refund.user_id == bob.id)
    )
    assert bob_refund is None
    bob_ticket = await db_session.scalar(
        select(Ticket).where(Ticket.ticket_number == ticket.ticket_number, Ticket.user_id == bob.id)
    )
    assert bob_ticket is None

    # JSONB verification
    loaded_product = await db_session.scalar(select(Product).where(Product.id == product.id))
    assert loaded_product is not None
    assert loaded_product.specs_json == {"battery_hours": 30, "bluetooth": "5.3"}

    # Cascade delete verification: deleting Order cascades to OrderItem
    await db_session.delete(refund)
    await db_session.delete(ticket)
    await db_session.flush()
    await db_session.delete(alice_order)
    await db_session.flush()

    remaining_item = await db_session.scalar(select(OrderItem).where(OrderItem.id == item.id))
    assert remaining_item is None


@pytest.mark.asyncio
async def test_pgvector_similarity_and_full_text_search(db_session: AsyncSession) -> None:
    """Verify pgvector insertion, cosine similarity search, and GIN full-text search."""
    role = Role(name=f"admin_{uuid.uuid4().hex[:6]}")
    db_session.add(role)
    await db_session.flush()

    admin = User(
        role_id=role.id,
        email=f"admin_{uuid.uuid4().hex[:6]}@shopease.synthetic",
        password_hash="hash",
        full_name="Admin",
    )
    db_session.add(admin)
    await db_session.flush()

    doc = Document(
        title="ShopEase Return Policy",
        doc_type="return_policy",
        uploaded_by=admin.id,
    )
    db_session.add(doc)
    await db_session.flush()

    chunk_elec = DocumentChunk(
        document_id=doc.id,
        chunk_index=0,
        content="Electronics items must be returned within 7 days of delivery.",
        token_count=11,
        metadata_json={"category": "electronics"},
    )
    chunk_cloth = DocumentChunk(
        document_id=doc.id,
        chunk_index=1,
        content="Clothing and footwear have a 14 day return window.",
        token_count=10,
        metadata_json={"category": "clothing"},
    )
    db_session.add_all([chunk_elec, chunk_cloth])
    await db_session.flush()

    vec_elec = [1.0] + [0.0] * 767
    vec_cloth = [0.0, 1.0] + [0.0] * 766
    db_session.add_all(
        [
            Embedding(chunk_id=chunk_elec.id, model_name="synthetic-test", embedding=vec_elec),
            Embedding(chunk_id=chunk_cloth.id, model_name="synthetic-test", embedding=vec_cloth),
        ]
    )
    await db_session.flush()

    # Vector cosine similarity search
    query_vec = [0.95, 0.05] + [0.0] * 766
    nearest = (
        await db_session.execute(
            select(Embedding.chunk_id, Embedding.embedding.cosine_distance(query_vec).label("dist"))
            .order_by("dist")
            .limit(1)
        )
    ).first()
    assert nearest is not None
    assert nearest.chunk_id == chunk_elec.id

    # Full-text search via generated tsvector
    fts_hits = (
        await db_session.scalars(
            select(DocumentChunk).where(
                DocumentChunk.search_tsv.op("@@")(
                    func.plainto_tsquery("english", "footwear return")
                )
            )
        )
    ).all()
    assert len(fts_hits) == 1
    assert fts_hits[0].id == chunk_cloth.id


@pytest.mark.asyncio
async def test_alembic_upgrade_downgrade_reupgrade_on_disposable_db() -> None:
    """Verify full Alembic upgrade -> downgrade -> re-upgrade cycle on an isolated DB."""
    admin_dsn = _get_admin_db_url()
    async with disposable_database(admin_dsn) as (_, mig_url):
        await asyncio.to_thread(_run_alembic, mig_url, "upgrade", "head")
        await asyncio.to_thread(_run_alembic, mig_url, "downgrade", "base")
        await asyncio.to_thread(_run_alembic, mig_url, "upgrade", "head")

        conn = await asyncpg.connect(_to_asyncpg_dsn(mig_url))
        try:
            rows = await conn.fetch(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
            )
            table_names = {r["table_name"] for r in rows}
            assert set(Base.metadata.tables.keys()).issubset(table_names)
        finally:
            await conn.close()


@pytest.mark.asyncio
async def test_concurrent_db_queries_and_pool_cleanup(db_engine: AsyncEngine) -> None:
    """Verify concurrent async sessions execute cleanly without pool exhaustion."""
    factory = create_session_factory(db_engine)

    async def _ping(index: int) -> int:
        async with factory() as session:
            val = await session.scalar(text("SELECT CAST(:n AS INTEGER)"), {"n": index})
            assert val == index
            return int(val)

    results = await asyncio.gather(*(_ping(i) for i in range(10)))
    assert results == list(range(10))


@pytest.mark.asyncio
async def test_get_db_dependency_commit_rollback_and_missing_factory(
    db_engine: AsyncEngine,
) -> None:
    """Verify get_db() commits on success, rolls back on error, and fails when uninitialized."""
    uninit_req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    with pytest.raises(RuntimeError, match="not initialized"):
        gen = get_db(uninit_req)  # type: ignore[arg-type]
        await anext(gen)

    factory = create_session_factory(db_engine)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(db_session_factory=factory)))

    # Success path commits
    committed_name = f"dep_ok_{uuid.uuid4().hex[:6]}"
    gen_ok = get_db(req)  # type: ignore[arg-type]
    session_ok = await anext(gen_ok)
    session_ok.add(Role(name=committed_name))
    with pytest.raises(StopAsyncIteration):
        await anext(gen_ok)

    # Failure path rolls back
    rolled_back_name = f"dep_fail_{uuid.uuid4().hex[:6]}"
    gen_fail = get_db(req)  # type: ignore[arg-type]
    session_fail = await anext(gen_fail)
    session_fail.add(Role(name=rolled_back_name))
    with pytest.raises(ValueError, match="boom"):
        await gen_fail.athrow(ValueError("boom"))

    async with factory() as verify_session:
        found_ok = await verify_session.scalar(select(Role).where(Role.name == committed_name))
        found_fail = await verify_session.scalar(select(Role).where(Role.name == rolled_back_name))
        assert found_ok is not None
        assert found_fail is None
        await verify_session.delete(found_ok)
        await verify_session.commit()


def test_create_db_engine_requires_database_url() -> None:
    """Verify create_db_engine raises RuntimeError when DATABASE_URL is missing."""
    settings = Settings(_env_file=None, database_url=None)
    with pytest.raises(RuntimeError, match="DATABASE_URL is not configured"):
        create_db_engine(settings)


@pytest.mark.asyncio
async def test_database_enforces_customer_ownership_constraints(
    db_session: AsyncSession,
) -> None:
    """Verify DB rejects cross-customer writes while allowing valid owner + agent rows."""
    cust_role = Role(name=f"own_cust_{uuid.uuid4().hex[:6]}")
    agent_role = Role(name=f"own_agent_{uuid.uuid4().hex[:6]}")
    db_session.add_all([cust_role, agent_role])
    await db_session.flush()

    alice = User(
        role_id=cust_role.id,
        email=f"own_alice_{uuid.uuid4().hex[:6]}@shopease.synthetic",
        password_hash="hash",
        full_name="Alice Owner",
    )
    bob = User(
        role_id=cust_role.id,
        email=f"own_bob_{uuid.uuid4().hex[:6]}@shopease.synthetic",
        password_hash="hash",
        full_name="Bob Other",
    )
    agent = User(
        role_id=agent_role.id,
        email=f"own_agent_{uuid.uuid4().hex[:6]}@shopease.synthetic",
        password_hash="hash",
        full_name="Agent Reviewer",
    )
    db_session.add_all([alice, bob, agent])
    await db_session.flush()

    alice_order = Order(
        order_number=f"ORD-OWN-{uuid.uuid4().hex[:6]}",
        user_id=alice.id,
        status="delivered",
        total_amount=Decimal("50.00"),
    )
    alice_conv = Conversation(user_id=alice.id, status="active")
    bob_conv = Conversation(user_id=bob.id, status="active")
    db_session.add_all([alice_order, alice_conv, bob_conv])
    await db_session.flush()

    alice_msg = Message(conversation_id=alice_conv.id, sender_type="ai", content="Hello Alice")
    db_session.add(alice_msg)
    await db_session.flush()

    # Negative 1: Bob cannot create a Refund referencing Alice's Order
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Refund(
                    refund_number=f"REF-BAD-{uuid.uuid4().hex[:6]}",
                    order_id=alice_order.id,
                    user_id=bob.id,
                    amount=Decimal("10.00"),
                    status="requested",
                )
            )
            await db_session.flush()

    # Negative 2: Bob cannot create a Ticket referencing Alice's Conversation
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Ticket(
                    ticket_number=f"TKT-BAD1-{uuid.uuid4().hex[:6]}",
                    conversation_id=alice_conv.id,
                    user_id=bob.id,
                    category="complaints",
                    escalation_reason="test",
                    ai_summary="Cross-customer conversation",
                    status="open",
                )
            )
            await db_session.flush()

    # Negative 3: Bob cannot create a Ticket referencing Bob's Conversation + Alice's Order
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Ticket(
                    ticket_number=f"TKT-BAD2-{uuid.uuid4().hex[:6]}",
                    conversation_id=bob_conv.id,
                    user_id=bob.id,
                    order_id=alice_order.id,
                    category="complaints",
                    escalation_reason="test",
                    ai_summary="Cross-customer order",
                    status="open",
                )
            )
            await db_session.flush()

    # Negative 4: Bob cannot submit Feedback for a Message in Alice's Conversation
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            db_session.add(
                Feedback(
                    message_id=alice_msg.id,
                    user_id=bob.id,
                    rating=-1,
                    comment="Cross-customer feedback",
                )
            )
            await db_session.flush()

    # Positive: Alice's own refund, ticket (with agent), and feedback succeed
    valid_refund = Refund(
        refund_number=f"REF-OK-{uuid.uuid4().hex[:6]}",
        order_id=alice_order.id,
        user_id=alice.id,
        amount=Decimal("50.00"),
        status="approved",
        approved_by_agent_id=agent.id,
    )
    valid_ticket = Ticket(
        ticket_number=f"TKT-OK-{uuid.uuid4().hex[:6]}",
        conversation_id=alice_conv.id,
        user_id=alice.id,
        assigned_agent_id=agent.id,
        order_id=alice_order.id,
        category="complaints",
        escalation_reason="damaged_product",
        ai_summary="Valid owner ticket with agent assigned.",
        status="open",
    )
    valid_feedback = Feedback(
        message_id=alice_msg.id,
        user_id=alice.id,
        rating=1,
        comment="Helpful",
    )
    db_session.add_all([valid_refund, valid_ticket, valid_feedback])
    await db_session.flush()


@pytest.mark.asyncio
async def test_disposable_db_deletion_safety_guards() -> None:
    """Verify protected DBs cannot be dropped and pre-existing DBs are never wiped."""
    admin_dsn = _get_admin_db_url()

    for bad_name in ("supportiq", "postgres", "template1", "production", "supportiq_test_suite"):
        with pytest.raises(ValueError):
            _validate_disposable_db_name(bad_name, admin_dsn)

    untracked_valid_name = _generate_disposable_db_name()
    with pytest.raises(RuntimeError, match="not created by this run"):
        await _drop_disposable_db(admin_dsn, untracked_valid_name, set())

    # Verify duplicate creation fails instead of dropping an existing DB,
    # and cleanup still runs when an error occurs inside disposable_database().
    with pytest.raises(RuntimeError, match="simulated failure"):
        async with disposable_database(admin_dsn) as (created_name, _):
            with pytest.raises(asyncpg.DuplicateDatabaseError):
                await _create_disposable_db(admin_dsn, created_name, set())
            raise RuntimeError("simulated failure")


@pytest.mark.asyncio
async def test_feedback_ownership_preserved_on_message_and_conversation_updates(
    db_session: AsyncSession,
) -> None:
    """Verify DB blocks moving messages or reassigning conversations that break feedback owner."""
    cust_role = Role(name=f"fb_upd_cust_{uuid.uuid4().hex[:6]}")
    db_session.add(cust_role)
    await db_session.flush()

    alice = User(
        role_id=cust_role.id,
        email=f"fb_alice_{uuid.uuid4().hex[:6]}@shopease.synthetic",
        password_hash="hash",
        full_name="Alice",
    )
    bob = User(
        role_id=cust_role.id,
        email=f"fb_bob_{uuid.uuid4().hex[:6]}@shopease.synthetic",
        password_hash="hash",
        full_name="Bob",
    )
    db_session.add_all([alice, bob])
    await db_session.flush()

    alice_conv1 = Conversation(user_id=alice.id, status="active")
    alice_conv2 = Conversation(user_id=alice.id, status="active")
    bob_conv = Conversation(user_id=bob.id, status="active")
    db_session.add_all([alice_conv1, alice_conv2, bob_conv])
    await db_session.flush()

    msg = Message(conversation_id=alice_conv1.id, sender_type="ai", content="Hello")
    db_session.add(msg)
    await db_session.flush()

    fb = Feedback(message_id=msg.id, user_id=alice.id, rating=1, comment="Great")
    db_session.add(fb)
    await db_session.flush()

    # Negative 1: Moving message to Bob's conversation violates feedback ownership
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(
                text("UPDATE messages SET conversation_id = :cid WHERE id = :mid"),
                {"cid": bob_conv.id, "mid": msg.id},
            )

    # Negative 2: Reassigning Alice's conversation owner to Bob violates feedback ownership
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(
                text("UPDATE conversations SET user_id = :uid WHERE id = :cid"),
                {"uid": bob.id, "cid": alice_conv1.id},
            )

    # Positive: Moving message to another conversation owned by Alice succeeds
    await db_session.execute(
        text("UPDATE messages SET conversation_id = :cid WHERE id = :mid"),
        {"cid": alice_conv2.id, "mid": msg.id},
    )
