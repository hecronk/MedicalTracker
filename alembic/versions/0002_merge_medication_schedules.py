"""Merge duplicate medications without losing their schedules or notification history."""
import sqlalchemy as sa
from alembic import op


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("LOCK TABLE medications IN SHARE ROW EXCLUSIVE MODE")
    op.add_column("medication_schedules", sa.Column("instructions", sa.Text(), nullable=True))
    op.add_column(
        "medication_schedules",
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
    )

    op.execute("""
        CREATE TEMP TABLE merged_medications ON COMMIT DROP AS
        WITH named_medications AS (
            SELECT id, description, MIN(id) OVER (
                PARTITION BY user_id, is_active, lower(btrim(regexp_replace(name, '[[:space:]]+', ' ', 'g')))
            ) AS kept_id
            FROM medications
        ), duplicate_groups AS (
            SELECT kept_id, CASE
                WHEN COUNT(description) = COUNT(*) AND MIN(description) = MAX(description)
                THEN MIN(description)
            END AS shared_description
            FROM named_medications
            GROUP BY kept_id
            HAVING COUNT(*) > 1
        )
        SELECT named.*, grouped.shared_description
        FROM named_medications AS named
        JOIN duplicate_groups AS grouped USING (kept_id)
    """)
    op.execute("""
        UPDATE medication_schedules AS schedule
        SET medication_id = merged.kept_id,
            instructions = NULLIF(merged.description, merged.shared_description)
        FROM merged_medications AS merged
        WHERE schedule.medication_id = merged.id
    """)
    op.execute("""
        UPDATE medications AS medication
        SET description = merged.shared_description
        FROM merged_medications AS merged
        WHERE medication.id = merged.id AND merged.id = merged.kept_id
          AND medication.description IS DISTINCT FROM merged.shared_description
    """)

    # Interval schedules can only share a row if they recur on the same calendar days.
    op.execute("""
        CREATE TEMP TABLE merged_schedules ON COMMIT DROP AS
        SELECT id, FIRST_VALUE(id) OVER (
            PARTITION BY medication_id, time, dose, instructions, frequency_type, interval_days, end_date,
                CASE
                    WHEN frequency_type = 'daily' THEN 0
                    WHEN frequency_type = 'interval' AND interval_days > 0
                        THEN (start_date - DATE '0001-01-01') % interval_days
                    ELSE start_date - DATE '0001-01-01'
                END
            ORDER BY start_date, id
        ) AS kept_id
        FROM medication_schedules
        WHERE medication_id IN (SELECT kept_id FROM merged_medications)
    """)
    op.execute("""
        UPDATE notification_logs AS log
        SET schedule_id = merged.kept_id
        FROM merged_schedules AS merged
        WHERE log.schedule_id = merged.id AND merged.id <> merged.kept_id
    """)
    op.execute("""
        DELETE FROM medication_schedules AS schedule
        USING merged_schedules AS merged
        WHERE schedule.id = merged.id AND merged.id <> merged.kept_id
    """)
    op.execute("""
        DELETE FROM medications AS medication
        USING merged_medications AS merged
        WHERE medication.id = merged.id AND merged.id <> merged.kept_id
    """)


def downgrade() -> None:
    raise NotImplementedError("Merged medications cannot be restored by a downgrade.")
