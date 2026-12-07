"""Initial schema

Revision ID: 0001
Revises: 
Create Date: 2024-01-01 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from alembic.operations.ops import CreateTableOp
from sqlalchemy.engine import Inspector

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def initial_schema() -> sa.MetaData:
    schema = sa.MetaData()
    sa.Table(
        "users",
        schema,
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=True),
        sa.Column("first_name", sa.String(length=255), nullable=True),
        sa.Column("timezone", sa.String(length=50), server_default="UTC", nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    sa.Table(
        "medications",
        schema,
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    sa.Table(
        "medication_schedules",
        schema,
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("medication_id", sa.Integer(), nullable=False),
        sa.Column("frequency_type", sa.String(length=20), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=True),
        sa.Column("dose", sa.Double(), nullable=False),
        sa.Column("time", sa.Time(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["medication_id"], ["medications.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    sa.Table(
        "notification_logs",
        schema,
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("schedule_id", sa.Integer(), nullable=False),
        sa.Column("scheduled_time", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("sent_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["schedule_id"], ["medication_schedules.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    sa.Table(
        "notification_retries",
        schema,
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("notification_log_id", sa.Integer(), nullable=False),
        sa.Column("retry_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.ForeignKeyConstraint(
            ["notification_log_id"], ["notification_logs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    return schema


def validate_existing_table(inspector: Inspector, table: sa.Table) -> None:
    columns = {column["name"]: column for column in inspector.get_columns(table.name)}
    expected_names = set(table.columns.keys())
    if columns.keys() != expected_names:
        missing = ", ".join(sorted(expected_names - columns.keys())) or "none"
        extra = ", ".join(sorted(columns.keys() - expected_names)) or "none"
        raise RuntimeError(f"Existing table {table.name} does not match revision 0001: missing {missing}; extra {extra}.")

    for column in table.columns:
        existing = columns[column.name]
        expected_type = column.type.compile(dialect=inspector.dialect)
        actual_type = existing["type"].compile(dialect=inspector.dialect)
        if actual_type != expected_type or existing["nullable"] != column.nullable:
            raise RuntimeError(
                f"Existing column {table.name}.{column.name} does not match revision 0001 "
                f"(expected {expected_type}, nullable={column.nullable}; "
                f"found {actual_type}, nullable={existing['nullable']})."
            )
        if column.server_default is not None or column.autoincrement is True:
            if existing["default"] is None and existing.get("identity") is None:
                raise RuntimeError(f"Existing column {table.name}.{column.name} is missing a server default.")

    if inspector.get_pk_constraint(table.name)["constrained_columns"] != table.primary_key.columns.keys():
        raise RuntimeError(f"Existing table {table.name} has an unexpected primary key.")

    expected_foreign_keys = {
        (
            tuple(constraint.column_keys),
            constraint.referred_table.name,
            tuple(element.column.name for element in constraint.elements),
            constraint.ondelete,
        )
        for constraint in table.foreign_key_constraints
    }
    actual_foreign_keys = {
        (
            tuple(constraint["constrained_columns"]),
            constraint["referred_table"],
            tuple(constraint["referred_columns"]),
            constraint["options"].get("ondelete"),
        )
        for constraint in inspector.get_foreign_keys(table.name)
    }
    if actual_foreign_keys != expected_foreign_keys:
        raise RuntimeError(f"Existing table {table.name} has unexpected foreign keys.")


def upgrade() -> None:
    schema = initial_schema()
    if not op.get_context().as_sql:
        inspector = sa.inspect(op.get_bind())
        existing_tables = {name for name in schema.tables if inspector.has_table(name)}
        if existing_tables:
            missing = schema.tables.keys() - existing_tables
            if missing:
                raise RuntimeError(f"Incomplete schema for revision 0001. Missing tables: {', '.join(sorted(missing))}.")
            for table in schema.sorted_tables:
                validate_existing_table(inspector, table)
            return

    for table in schema.sorted_tables:
        op.invoke(CreateTableOp.from_table(table))


def downgrade() -> None:
    op.drop_table("notification_retries")
    op.drop_table("notification_logs")
    op.drop_table("medication_schedules")
    op.drop_table("medications")
    op.drop_table("users")
