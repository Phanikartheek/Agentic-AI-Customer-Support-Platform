"""enforce customer ownership integrity constraints

Revision ID: a6996798858e
Revises: 57df5c18c613
Create Date: 2026-12-29 11:40:23.517425
"""

from collections.abc import Sequence

import pgvector.sqlalchemy  # noqa: F401

from alembic import op

revision: str = "a6996798858e"
down_revision: str | Sequence[str] | None = "57df5c18c613"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply ownership constraints after verifying no conflicting rows exist."""
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM refunds r
                JOIN orders o ON o.id = r.order_id
                WHERE r.user_id <> o.user_id
            ) THEN
                RAISE EXCEPTION 'Conflicting ownership detected in refunds vs orders';
            END IF;

            IF EXISTS (
                SELECT 1 FROM tickets t
                JOIN conversations c ON c.id = t.conversation_id
                WHERE t.user_id <> c.user_id
            ) THEN
                RAISE EXCEPTION 'Conflicting ownership detected in tickets vs conversations';
            END IF;

            IF EXISTS (
                SELECT 1 FROM tickets t
                JOIN orders o ON o.id = t.order_id
                WHERE t.order_id IS NOT NULL AND t.user_id <> o.user_id
            ) THEN
                RAISE EXCEPTION 'Conflicting ownership detected in tickets vs orders';
            END IF;

            IF EXISTS (
                SELECT 1 FROM feedback f
                JOIN messages m ON m.id = f.message_id
                JOIN conversations c ON c.id = m.conversation_id
                WHERE f.user_id <> c.user_id
            ) THEN
                RAISE EXCEPTION 'Conflicting ownership detected in feedback vs conversations';
            END IF;
        END
        $$;
        """
    )

    op.create_unique_constraint("uq_conversations_id_user_id", "conversations", ["id", "user_id"])
    op.create_unique_constraint("uq_orders_id_user_id", "orders", ["id", "user_id"])
    op.create_foreign_key(
        "fk_refunds_order_id_user_id_orders",
        "refunds",
        "orders",
        ["order_id", "user_id"],
        ["id", "user_id"],
    )
    op.create_foreign_key(
        "fk_tickets_order_id_user_id_orders",
        "tickets",
        "orders",
        ["order_id", "user_id"],
        ["id", "user_id"],
    )
    op.create_foreign_key(
        "fk_tickets_conversation_id_user_id_conversations",
        "tickets",
        "conversations",
        ["conversation_id", "user_id"],
        ["id", "user_id"],
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_feedback_ownership()
        RETURNS TRIGGER AS $$
        DECLARE
            conv_owner UUID;
        BEGIN
            SELECT c.user_id INTO conv_owner
            FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            WHERE m.id = NEW.message_id;

            IF conv_owner IS NULL OR conv_owner <> NEW.user_id THEN
                RAISE EXCEPTION 'Feedback user_id must match conversation owner'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_feedback_ownership_check
        BEFORE INSERT OR UPDATE ON feedback
        FOR EACH ROW
        EXECUTE FUNCTION enforce_feedback_ownership();
        """
    )


def downgrade() -> None:
    """Revert ownership constraints and feedback trigger."""
    op.execute("DROP TRIGGER IF EXISTS trg_feedback_ownership_check ON feedback;")
    op.execute("DROP FUNCTION IF EXISTS enforce_feedback_ownership();")
    op.drop_constraint(
        "fk_tickets_conversation_id_user_id_conversations", "tickets", type_="foreignkey"
    )
    op.drop_constraint("fk_tickets_order_id_user_id_orders", "tickets", type_="foreignkey")
    op.drop_constraint("fk_refunds_order_id_user_id_orders", "refunds", type_="foreignkey")
    op.drop_constraint("uq_orders_id_user_id", "orders", type_="unique")
    op.drop_constraint("uq_conversations_id_user_id", "conversations", type_="unique")
