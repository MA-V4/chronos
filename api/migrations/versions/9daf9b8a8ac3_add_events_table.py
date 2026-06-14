"""add events table

Revision ID: 9daf9b8a8ac3
Revises: 2f50b5812d6b
Create Date: 2026-06-13 17:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '9daf9b8a8ac3'
down_revision: Union[str, None] = '2f50b5812d6b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'events',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('event_type', sa.String(), nullable=False),
        sa.Column('job_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('worker_id', postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.text('now()')),
    )
    op.create_index('ix_events_created_at', 'events', ['created_at'])
    op.create_index('ix_events_job_id', 'events', ['job_id'])
    op.create_index('ix_events_worker_id', 'events', ['worker_id'])


def downgrade() -> None:
    op.drop_index('ix_events_worker_id', table_name='events')
    op.drop_index('ix_events_job_id', table_name='events')
    op.drop_index('ix_events_created_at', table_name='events')
    op.drop_table('events')