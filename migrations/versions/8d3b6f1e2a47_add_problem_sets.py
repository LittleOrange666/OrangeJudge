"""add problem sets

Revision ID: 8d3b6f1e2a47
Revises: 5f2a9c3e7b14
Create Date: 2026-12-06 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '8d3b6f1e2a47'
down_revision = '5f2a9c3e7b14'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('problem_sets',
                    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
                    sa.Column('name', sa.String(length=120), nullable=False),
                    sa.Column('description', sa.Text(), nullable=False),
                    sa.Column('problems', sa.JSON(), nullable=False),
                    sa.PrimaryKeyConstraint('id'))


def downgrade():
    op.drop_table('problem_sets')
