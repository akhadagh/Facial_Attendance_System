"""academic profile details: programme duration/type and staff contact fields

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-07

Additive only. Every new column is nullable, so existing academic rows are preserved.
No email address, phone number, staff number or photo is filled by this migration; the
seed only stores values that were published by KTU.
"""

from alembic import op
import sqlalchemy as sa


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("programmes") as batch:
        batch.add_column(sa.Column("programme_type", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("duration_years", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("description", sa.Text(), nullable=True))
        batch.add_column(sa.Column("verification_note", sa.String(length=255), nullable=True))

    with op.batch_alter_table("lecturer_profiles") as batch:
        batch.add_column(sa.Column("staff_id", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("email", sa.String(length=255), nullable=True))
        batch.add_column(sa.Column("phone_number", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("research_interests", sa.Text(), nullable=True))
        batch.add_column(sa.Column("employment_status", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("verification_note", sa.String(length=255), nullable=True))


def downgrade():
    with op.batch_alter_table("lecturer_profiles") as batch:
        batch.drop_column("verification_note")
        batch.drop_column("employment_status")
        batch.drop_column("research_interests")
        batch.drop_column("phone_number")
        batch.drop_column("email")
        batch.drop_column("staff_id")

    with op.batch_alter_table("programmes") as batch:
        batch.drop_column("verification_note")
        batch.drop_column("description")
        batch.drop_column("duration_years")
        batch.drop_column("programme_type")
