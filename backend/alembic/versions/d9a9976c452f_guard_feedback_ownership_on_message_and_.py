"""guard feedback ownership on message and conversation updates

Revision ID: d9a9976c452f
Revises: a6996798858e
Create Date: 2026-12-29 11:50:56.279577
"""

from collections.abc import Sequence

import pgvector.sqlalchemy  # noqa: F401

from alembic import op

revision: str = "d9a9976c452f"
down_revision: str | Sequence[str] | None = "a6996798858e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Guard feedback ownership when messages or conversations are reassigned."""
    op.execute(
        """
        DO $$
        BEGIN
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

    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_message_feedback_ownership()
        RETURNS TRIGGER AS $$
        DECLARE
            new_conv_owner UUID;
        BEGIN
            IF NEW.conversation_id IS DISTINCT FROM OLD.conversation_id THEN
                SELECT c.user_id INTO new_conv_owner
                FROM conversations c
                WHERE c.id = NEW.conversation_id;

                IF EXISTS (
                    SELECT 1 FROM feedback f
                    WHERE f.message_id = NEW.id AND f.user_id <> new_conv_owner
                ) THEN
                    RAISE EXCEPTION
                        'Cannot move message to conversation with different feedback owner'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_messages_feedback_ownership_check
        BEFORE UPDATE OF conversation_id ON messages
        FOR EACH ROW
        EXECUTE FUNCTION enforce_message_feedback_ownership();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_conversation_feedback_ownership()
        RETURNS TRIGGER AS $$
        BEGIN
            IF NEW.user_id IS DISTINCT FROM OLD.user_id THEN
                IF EXISTS (
                    SELECT 1 FROM feedback f
                    JOIN messages m ON m.id = f.message_id
                    WHERE m.conversation_id = NEW.id AND f.user_id <> NEW.user_id
                ) THEN
                    RAISE EXCEPTION
                        'Cannot change conversation owner when feedback belongs to another user'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_conversations_feedback_ownership_check
        BEFORE UPDATE OF user_id ON conversations
        FOR EACH ROW
        EXECUTE FUNCTION enforce_conversation_feedback_ownership();
        """
    )


def downgrade() -> None:
    """Revert message and conversation feedback ownership triggers."""
    op.execute(
        "DROP TRIGGER IF EXISTS trg_conversations_feedback_ownership_check ON conversations;"
    )
    op.execute("DROP FUNCTION IF EXISTS enforce_conversation_feedback_ownership();")
    op.execute("DROP TRIGGER IF EXISTS trg_messages_feedback_ownership_check ON messages;")
    op.execute("DROP FUNCTION IF EXISTS enforce_message_feedback_ownership();")
