"""Phase 5 continuous monitoring, change detection, alerts, and notifications tables.

Revision ID: 20261214_0005
Revises: 20261214_0004
Create Date: 2026-12-14 21:20:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_0005"
down_revision: str | Sequence[str] | None = "20261214_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "research_executions",
        sa.Column("trigger_source", sa.String(length=32), nullable=False, server_default="manual"),
    )
    op.add_column(
        "research_executions",
        sa.Column("trigger_change_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        op.f("ix_research_executions_trigger_change_id"),
        "research_executions",
        ["trigger_change_id"],
        unique=False,
    )

    op.create_table(
        "monitoring_configurations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_identifiers", sa.JSON(), nullable=False),
        sa.Column("selected_sources", sa.JSON(), nullable=False),
        sa.Column("frequency", sa.String(length=32), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("auto_research_enabled", sa.Boolean(), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_summary", sa.Text(), nullable=True),
        sa.Column("lock_owner", sa.String(length=128), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lock_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "name", name="uq_monitoring_config_org_name"),
    )
    op.create_index(
        "ix_mon_cfg_due_scan",
        "monitoring_configurations",
        ["enabled", "status", "next_run_at"],
        unique=False,
    )
    op.create_index(
        "ix_mon_cfg_org_enabled_next",
        "monitoring_configurations",
        ["organization_id", "enabled", "next_run_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_configurations_created_by_id"),
        "monitoring_configurations",
        ["created_by_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_configurations_market_id"),
        "monitoring_configurations",
        ["market_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_configurations_organization_id"),
        "monitoring_configurations",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "monitoring_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("monitoring_config_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("trigger_mode", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("collection_job_ids", sa.JSON(), nullable=False),
        sa.Column("changes_detected_count", sa.Integer(), nullable=False),
        sa.Column("alerts_generated_count", sa.Integer(), nullable=False),
        sa.Column("research_triggered_count", sa.Integer(), nullable=False),
        sa.Column("source_health", sa.JSON(), nullable=False),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["monitoring_config_id"], ["monitoring_configurations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_mon_exec_cfg_status",
        "monitoring_executions",
        ["monitoring_config_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_mon_exec_org_created",
        "monitoring_executions",
        ["organization_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_executions_monitoring_config_id"),
        "monitoring_executions",
        ["monitoring_config_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_executions_organization_id"),
        "monitoring_executions",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "monitoring_checkpoints",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("monitoring_config_id", sa.Uuid(), nullable=False),
        sa.Column("target_key", sa.String(length=255), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("last_price_amount", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("last_original_price", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("last_currency_code", sa.String(length=8), nullable=True),
        sa.Column("last_is_discounted", sa.Boolean(), nullable=True),
        sa.Column("last_availability", sa.String(length=64), nullable=True),
        sa.Column("last_title", sa.String(length=500), nullable=True),
        sa.Column("last_description_hash", sa.String(length=64), nullable=True),
        sa.Column("last_specs_hash", sa.String(length=64), nullable=True),
        sa.Column("last_specs_snapshot", sa.JSON(), nullable=False),
        sa.Column("last_variants_hash", sa.String(length=64), nullable=True),
        sa.Column("last_catalog_ids", sa.JSON(), nullable=False),
        sa.Column("last_match_confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("last_price_position_rank", sa.Integer(), nullable=True),
        sa.Column("last_source_status", sa.String(length=32), nullable=False),
        sa.Column("last_observation_id", sa.Uuid(), nullable=True),
        sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("evidence_ref", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["monitoring_config_id"], ["monitoring_configurations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "monitoring_config_id", "target_key", name="uq_mon_checkpoint_cfg_target"
        ),
    )
    op.create_index(
        "ix_mon_ckpt_org_cfg",
        "monitoring_checkpoints",
        ["organization_id", "monitoring_config_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_checkpoints_monitoring_config_id"),
        "monitoring_checkpoints",
        ["monitoring_config_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_checkpoints_organization_id"),
        "monitoring_checkpoints",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_monitoring_checkpoints_product_id"),
        "monitoring_checkpoints",
        ["product_id"],
        unique=False,
    )

    op.create_table(
        "detected_changes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("monitoring_config_id", sa.Uuid(), nullable=False),
        sa.Column("monitoring_execution_id", sa.Uuid(), nullable=True),
        sa.Column("target_id", sa.String(length=255), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("change_category", sa.String(length=32), nullable=False),
        sa.Column("change_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("previous_value", sa.JSON(), nullable=True),
        sa.Column("new_value", sa.JSON(), nullable=True),
        sa.Column("absolute_diff", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("percentage_diff", sa.Numeric(precision=9, scale=2), nullable=True),
        sa.Column("currency_code", sa.String(length=8), nullable=True),
        sa.Column("fx_source", sa.String(length=120), nullable=True),
        sa.Column("exchange_rate_used", sa.Numeric(precision=18, scale=8), nullable=True),
        sa.Column("exchange_rate_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("evidence_ref", sa.String(length=500), nullable=True),
        sa.Column("observation_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("change_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["monitoring_config_id"], ["monitoring_configurations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["monitoring_execution_id"], ["monitoring_executions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id", "change_fingerprint", name="uq_detected_change_org_fingerprint"
        ),
    )
    op.create_index(
        "ix_detected_change_org_cat_ts",
        "detected_changes",
        ["organization_id", "change_category", "detected_at"],
        unique=False,
    )
    op.create_index(
        "ix_detected_change_org_sev",
        "detected_changes",
        ["organization_id", "severity", "detected_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_detected_changes_competitor_id"),
        "detected_changes",
        ["competitor_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_detected_changes_market_id"), "detected_changes", ["market_id"], unique=False
    )
    op.create_index(
        op.f("ix_detected_changes_monitoring_config_id"),
        "detected_changes",
        ["monitoring_config_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_detected_changes_monitoring_execution_id"),
        "detected_changes",
        ["monitoring_execution_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_detected_changes_organization_id"),
        "detected_changes",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_detected_changes_product_id"), "detected_changes", ["product_id"], unique=False
    )

    op.create_table(
        "alert_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("monitoring_config_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("rule_name", sa.String(length=200), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=True),
        sa.Column("target_id", sa.String(length=255), nullable=True),
        sa.Column("change_category", sa.String(length=32), nullable=False),
        sa.Column("change_type", sa.String(length=64), nullable=True),
        sa.Column("threshold_value", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("comparison_method", sa.String(length=32), nullable=False),
        sa.Column("severity_override", sa.String(length=32), nullable=True),
        sa.Column("cooldown_minutes", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("auto_trigger_research", sa.Boolean(), nullable=False),
        sa.Column("notification_channels", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["monitoring_config_id"], ["monitoring_configurations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "rule_name", name="uq_alert_rule_org_name"),
    )
    op.create_index(
        "ix_alert_rules_org_enabled_cat",
        "alert_rules",
        ["organization_id", "enabled", "change_category"],
        unique=False,
    )
    op.create_index(
        op.f("ix_alert_rules_monitoring_config_id"),
        "alert_rules",
        ["monitoring_config_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_alert_rules_organization_id"),
        "alert_rules",
        ["organization_id"],
        unique=False,
    )

    op.create_table(
        "alert_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("alert_rule_id", sa.Uuid(), nullable=True),
        sa.Column("monitoring_config_id", sa.Uuid(), nullable=True),
        sa.Column("detected_change_id", sa.Uuid(), nullable=False),
        sa.Column("research_execution_id", sa.Uuid(), nullable=True),
        sa.Column("alert_group_key", sa.String(length=255), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("suppressed_count", sa.Integer(), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("acknowledged_by_id", sa.Uuid(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by_id", sa.Uuid(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["acknowledged_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["alert_rule_id"], ["alert_rules.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["detected_change_id"], ["detected_changes.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["monitoring_config_id"], ["monitoring_configurations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["research_execution_id"], ["research_executions.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["resolved_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_alert_events_org_group_ts",
        "alert_events",
        ["organization_id", "alert_group_key", "triggered_at"],
        unique=False,
    )
    op.create_index(
        "ix_alert_events_org_status_ts",
        "alert_events",
        ["organization_id", "status", "triggered_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_alert_events_alert_rule_id"), "alert_events", ["alert_rule_id"], unique=False
    )
    op.create_index(
        op.f("ix_alert_events_detected_change_id"),
        "alert_events",
        ["detected_change_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_alert_events_monitoring_config_id"),
        "alert_events",
        ["monitoring_config_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_alert_events_organization_id"),
        "alert_events",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_alert_events_research_execution_id"),
        "alert_events",
        ["research_execution_id"],
        unique=False,
    )

    op.create_table(
        "notification_preferences",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("in_app_enabled", sa.Boolean(), nullable=False),
        sa.Column("email_enabled", sa.Boolean(), nullable=False),
        sa.Column("min_severity", sa.String(length=32), nullable=False),
        sa.Column("quiet_hours_start", sa.String(length=5), nullable=True),
        sa.Column("quiet_hours_end", sa.String(length=5), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("daily_digest_enabled", sa.Boolean(), nullable=False),
        sa.Column("daily_digest_hour_utc", sa.Integer(), nullable=False),
        sa.Column("immediate_high_priority", sa.Boolean(), nullable=False),
        sa.Column("email_address_override", sa.String(length=320), nullable=True),
        sa.Column("last_digest_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_notif_pref_org_user"),
    )
    op.create_index(
        op.f("ix_notification_preferences_organization_id"),
        "notification_preferences",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notification_preferences_user_id"),
        "notification_preferences",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("alert_event_id", sa.Uuid(), nullable=True),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("recipient", sa.String(length=320), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivery_status", sa.String(length=32), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["alert_event_id"], ["alert_events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_notif_deliv_org_user_read",
        "notification_deliveries",
        ["organization_id", "user_id", "is_read"],
        unique=False,
    )
    op.create_index(
        "ix_notif_deliv_retry",
        "notification_deliveries",
        ["delivery_status", "next_retry_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notification_deliveries_alert_event_id"),
        "notification_deliveries",
        ["alert_event_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notification_deliveries_organization_id"),
        "notification_deliveries",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notification_deliveries_user_id"),
        "notification_deliveries",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_notification_deliveries_user_id"), table_name="notification_deliveries")
    op.drop_index(
        op.f("ix_notification_deliveries_organization_id"), table_name="notification_deliveries"
    )
    op.drop_index(
        op.f("ix_notification_deliveries_alert_event_id"), table_name="notification_deliveries"
    )
    op.drop_index("ix_notif_deliv_retry", table_name="notification_deliveries")
    op.drop_index("ix_notif_deliv_org_user_read", table_name="notification_deliveries")
    op.drop_table("notification_deliveries")

    op.drop_index(
        op.f("ix_notification_preferences_user_id"), table_name="notification_preferences"
    )
    op.drop_index(
        op.f("ix_notification_preferences_organization_id"),
        table_name="notification_preferences",
    )
    op.drop_table("notification_preferences")

    op.drop_index(op.f("ix_alert_events_research_execution_id"), table_name="alert_events")
    op.drop_index(op.f("ix_alert_events_organization_id"), table_name="alert_events")
    op.drop_index(op.f("ix_alert_events_monitoring_config_id"), table_name="alert_events")
    op.drop_index(op.f("ix_alert_events_detected_change_id"), table_name="alert_events")
    op.drop_index(op.f("ix_alert_events_alert_rule_id"), table_name="alert_events")
    op.drop_index("ix_alert_events_org_status_ts", table_name="alert_events")
    op.drop_index("ix_alert_events_org_group_ts", table_name="alert_events")
    op.drop_table("alert_events")

    op.drop_index(op.f("ix_alert_rules_organization_id"), table_name="alert_rules")
    op.drop_index(op.f("ix_alert_rules_monitoring_config_id"), table_name="alert_rules")
    op.drop_index("ix_alert_rules_org_enabled_cat", table_name="alert_rules")
    op.drop_table("alert_rules")

    op.drop_index(op.f("ix_detected_changes_product_id"), table_name="detected_changes")
    op.drop_index(op.f("ix_detected_changes_organization_id"), table_name="detected_changes")
    op.drop_index(
        op.f("ix_detected_changes_monitoring_execution_id"), table_name="detected_changes"
    )
    op.drop_index(op.f("ix_detected_changes_monitoring_config_id"), table_name="detected_changes")
    op.drop_index(op.f("ix_detected_changes_market_id"), table_name="detected_changes")
    op.drop_index(op.f("ix_detected_changes_competitor_id"), table_name="detected_changes")
    op.drop_index("ix_detected_change_org_sev", table_name="detected_changes")
    op.drop_index("ix_detected_change_org_cat_ts", table_name="detected_changes")
    op.drop_table("detected_changes")

    op.drop_index(op.f("ix_monitoring_checkpoints_product_id"), table_name="monitoring_checkpoints")
    op.drop_index(
        op.f("ix_monitoring_checkpoints_organization_id"), table_name="monitoring_checkpoints"
    )
    op.drop_index(
        op.f("ix_monitoring_checkpoints_monitoring_config_id"),
        table_name="monitoring_checkpoints",
    )
    op.drop_index("ix_mon_ckpt_org_cfg", table_name="monitoring_checkpoints")
    op.drop_table("monitoring_checkpoints")

    op.drop_index(
        op.f("ix_monitoring_executions_organization_id"), table_name="monitoring_executions"
    )
    op.drop_index(
        op.f("ix_monitoring_executions_monitoring_config_id"),
        table_name="monitoring_executions",
    )
    op.drop_index("ix_mon_exec_org_created", table_name="monitoring_executions")
    op.drop_index("ix_mon_exec_cfg_status", table_name="monitoring_executions")
    op.drop_table("monitoring_executions")

    op.drop_index(
        op.f("ix_monitoring_configurations_organization_id"),
        table_name="monitoring_configurations",
    )
    op.drop_index(
        op.f("ix_monitoring_configurations_market_id"), table_name="monitoring_configurations"
    )
    op.drop_index(
        op.f("ix_monitoring_configurations_created_by_id"),
        table_name="monitoring_configurations",
    )
    op.drop_index("ix_mon_cfg_org_enabled_next", table_name="monitoring_configurations")
    op.drop_index("ix_mon_cfg_due_scan", table_name="monitoring_configurations")
    op.drop_table("monitoring_configurations")

    op.drop_index(
        op.f("ix_research_executions_trigger_change_id"), table_name="research_executions"
    )
    op.drop_column("research_executions", "trigger_change_id")
    op.drop_column("research_executions", "trigger_source")
