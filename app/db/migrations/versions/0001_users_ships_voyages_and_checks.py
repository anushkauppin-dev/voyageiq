"""users ships voyages and checks"""
import sqlalchemy as sa
from alembic import op

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('role', sa.String(length=16), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('token_version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("role IN ('user', 'admin')", name=op.f('ck_users_role')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_table('ships',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('owner_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('vessel_type', sa.String(length=32), nullable=False),
    sa.Column('dwt', sa.Double(), nullable=True),
    sa.Column('power_kw', sa.Double(), nullable=True),
    sa.Column('draft_m', sa.Double(), nullable=True),
    sa.Column('breadth_m', sa.Double(), nullable=True),
    sa.Column('vessel_max_speed_knots', sa.Double(), nullable=True),
    sa.Column('max_wave_height_m', sa.Double(), nullable=True),
    sa.Column('max_wind_speed_ms', sa.Double(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_ships_owner_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ships'))
    )
    with op.batch_alter_table('ships', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_ships_owner_id'), ['owner_id'], unique=False)

    op.create_table('voyages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('owner_id', sa.Integer(), nullable=False),
    sa.Column('ship_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('coordinates', sa.JSON(), nullable=False),
    sa.Column('total_distance_km', sa.Double(), nullable=False),
    sa.Column('planned_speed_knots', sa.Double(), nullable=True),
    sa.Column('departure_time', sa.DateTime(timezone=True), nullable=False),
    sa.Column('eta_hours', sa.Double(), nullable=False),
    sa.Column('fuel_consumption_tonnes', sa.Double(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('next_check_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_checked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('risk_level', sa.String(length=16), nullable=False),
    sa.CheckConstraint("status IN ('planned', 'active', 'completed', 'cancelled')", name=op.f('ck_voyages_status')),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_voyages_owner_id')),
    sa.ForeignKeyConstraint(['ship_id'], ['ships.id'], name=op.f('fk_voyages_ship_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voyages'))
    )
    with op.batch_alter_table('voyages', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_voyages_owner_id_id'), ['owner_id', 'id'], unique=False)
        batch_op.create_index(batch_op.f('ix_voyages_ship_id'), ['ship_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_voyages_status_next_check_at'), ['status', 'next_check_at'], unique=False)

    op.create_table('voyage_checks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('voyage_id', sa.Integer(), nullable=False),
    sa.Column('scheduled_for', sa.DateTime(timezone=True), nullable=False),
    sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('succeeded', sa.Boolean(), nullable=False),
    sa.Column('risk_level', sa.String(length=16), nullable=False),
    sa.Column('alert', sa.Boolean(), nullable=False),
    sa.Column('weather_status', sa.String(length=16), nullable=True),
    sa.Column('risk', sa.JSON(), nullable=True),
    sa.ForeignKeyConstraint(['voyage_id'], ['voyages.id'], name=op.f('fk_voyage_checks_voyage_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_voyage_checks')),
    sa.UniqueConstraint('voyage_id', 'scheduled_for', name=op.f('uq_voyage_checks_voyage_id_scheduled_for'))
    )


def downgrade() -> None:
    op.drop_table('voyage_checks')
    with op.batch_alter_table('voyages', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_voyages_status_next_check_at'))
        batch_op.drop_index(batch_op.f('ix_voyages_ship_id'))
        batch_op.drop_index(batch_op.f('ix_voyages_owner_id_id'))

    op.drop_table('voyages')
    with op.batch_alter_table('ships', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_ships_owner_id'))

    op.drop_table('ships')
    op.drop_table('users')
