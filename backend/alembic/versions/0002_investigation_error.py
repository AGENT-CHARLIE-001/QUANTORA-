"""Record why an investigation failed.

A failed investigation keeps {code, message, retryable} in investigations.error and every other
status keeps SQL NULL. Write status, finished_at and error in one UPDATE, because a finished row
rejects any later change. trace_id stays in its own column.

The database checks shape, not meaning. The service must write fixed safe messages only.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# The contract's Id and Text patterns, with its Unicode whitespace spelt out because \s follows the
# database locale. A CHECK passes on NULL, so a missing key must end as false.
ERROR_CHECK = r"""
CASE WHEN status <> 'failed' THEN error IS NULL
    WHEN jsonb_typeof(error) = 'object' THEN coalesce(
        error - ARRAY['code', 'message', 'retryable'] = '{}'::jsonb
        AND jsonb_typeof(error -> 'code') = 'string'
        AND jsonb_typeof(error -> 'message') = 'string'
        AND jsonb_typeof(error -> 'retryable') = 'boolean'
        AND (error ->> 'code') ~ '^[^\u0001-\u0020\u007f\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]{1,64}$'
        AND (error ->> 'message') ~ '[^\u0009-\u000d\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]'
        AND char_length(error ->> 'message') <= 500, false)
    ELSE false END
"""


def lock() -> None:
    # Lock before looking, or a job that finishes while ALTER waits would be missed. Give up after
    # five seconds rather than queue ahead of the application.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("LOCK TABLE investigations IN ACCESS EXCLUSIVE MODE")


def upgrade() -> None:
    lock()
    op.execute("""
DO $$ BEGIN
    IF EXISTS (SELECT FROM investigations WHERE status = 'failed') THEN
        RAISE EXCEPTION 'a failed investigation has no recorded error, nothing was changed'
            USING HINT = 'Migration 0002 never invents a reason. Decide what to do with these rows';
    END IF;
END $$""")
    op.execute(f"""
ALTER TABLE investigations ADD COLUMN error JSONB,
    ADD CONSTRAINT ck_investigations_error CHECK ({ERROR_CHECK})
""")
    op.execute("GRANT UPDATE (error) ON investigations TO quantora_app")


def downgrade() -> None:
    lock()
    op.execute("""
DO $$ BEGIN
    IF EXISTS (SELECT FROM investigations WHERE error IS NOT NULL) THEN
        RAISE EXCEPTION 'refusing to drop stored investigation errors';
    END IF;
END $$""")
    # Its constraint and grant go with it.
    op.execute("ALTER TABLE investigations DROP COLUMN error")
