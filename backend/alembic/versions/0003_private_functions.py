"""Keep new functions private.

PostgreSQL lets every role execute a new function. From here on, a function that quantora_migrator
creates in this database belongs to its owner alone, so a later migration must grant what the
application needs. Revision 0001 already revoked its own three functions.

The right to create temporary tables belongs to the database owner, so Compose removes that one.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

DEFAULTS = "ALTER DEFAULT PRIVILEGES FOR ROLE quantora_migrator"


def upgrade() -> None:
    op.execute(f"{DEFAULTS} REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC")


def downgrade() -> None:
    """Restores the PostgreSQL default. Functions that exist by then keep their own rights."""
    op.execute(f"{DEFAULTS} GRANT EXECUTE ON FUNCTIONS TO PUBLIC")
