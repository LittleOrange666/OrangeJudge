"""widen simple_result to 300

Revision ID: 168211d17a55
Revises: b65c4a560b1c
Create Date: 2026-12-05 07:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '168211d17a55'
down_revision = 'b65c4a560b1c'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('submissions', schema=None) as batch_op:
        batch_op.alter_column('simple_result',
               existing_type=sa.String(length=100),
               type_=sa.String(length=300),
               existing_nullable=True)


def downgrade():
    with op.batch_alter_table('submissions', schema=None) as batch_op:
        batch_op.alter_column('simple_result',
               existing_type=sa.String(length=300),
               type_=sa.String(length=100),
               existing_nullable=True)
