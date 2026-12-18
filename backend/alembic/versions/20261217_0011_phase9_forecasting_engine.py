"""Create Phase 9 Predictive Market Intelligence & Forecasting Engine tables.

Revision ID: 20261217_0011
Revises: 20261217_0010
Create Date: 2026-12-17 20:15:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261217_0011"
down_revision: str | Sequence[str] | None = "20261217_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "forecast_model_registry",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("model_key", sa.String(length=64), nullable=False),
        sa.Column("model_version", sa.String(length=32), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("validation_status", sa.String(length=48), nullable=False),
        sa.Column("requires_min_observations", sa.Integer(), nullable=False),
        sa.Column("requires_min_span_days", sa.Integer(), nullable=False),
        sa.Column(
            "supports_seasonality",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("seasonal_period", sa.Integer(), nullable=True),
        sa.Column("hyperparameters_json", sa.JSON(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_key", "model_version", name="uq_forecast_model_key_ver"),
    )
    op.create_index("ix_forecast_model_registry_model_key", "forecast_model_registry", ["model_key"])

    op.create_table(
        "forecast_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("job_type", sa.String(length=48), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("request_payload", sa.JSON(), nullable=False),
        sa.Column("cancellation_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "idempotency_key", name="uq_forecast_jobs_org_idem"),
    )
    op.create_index("ix_forecast_jobs_organization_id", "forecast_jobs", ["organization_id"])
    op.create_index(
        "ix_forecast_jobs_org_status", "forecast_jobs", ["organization_id", "status"]
    )

    op.create_table(
        "forecast_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("product_title_snapshot", sa.String(length=500), nullable=False),
        sa.Column("currency_code", sa.String(length=8), nullable=False),
        sa.Column("target_currency", sa.String(length=8), nullable=True),
        sa.Column("fx_fallback_policy", sa.String(length=32), nullable=False),
        sa.Column("fx_provenance_summary", sa.JSON(), nullable=False),
        sa.Column("model_key", sa.String(length=64), nullable=False),
        sa.Column("model_version", sa.String(length=32), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("training_cutoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("training_window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("training_window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("eligibility_status", sa.String(length=48), nullable=False),
        sa.Column("eligibility_reasons", sa.JSON(), nullable=False),
        sa.Column("confidence_tier", sa.String(length=32), nullable=False),
        sa.Column("confidence_factors", sa.JSON(), nullable=False),
        sa.Column("data_freshness", sa.String(length=32), nullable=False),
        sa.Column("input_observation_count", sa.Integer(), nullable=False),
        sa.Column("input_distinct_days", sa.Integer(), nullable=False),
        sa.Column("input_span_days", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("input_observation_ids", sa.JSON(), nullable=False),
        sa.Column("historical_series_snapshot", sa.JSON(), nullable=False),
        sa.Column("baseline_comparison", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("ai_used", sa.Boolean(), nullable=False),
        sa.Column("ai_provider", sa.String(length=32), nullable=True),
        sa.Column("ai_model", sa.String(length=120), nullable=True),
        sa.Column("narrative_summary", sa.Text(), nullable=False),
        sa.Column("methodology", sa.Text(), nullable=False),
        sa.Column("interval_methodology", sa.Text(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["job_id"], ["forecast_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_forecast_runs_competitor_id", "forecast_runs", ["competitor_id"])
    op.create_index("ix_forecast_runs_job_id", "forecast_runs", ["job_id"])
    op.create_index("ix_forecast_runs_market_id", "forecast_runs", ["market_id"])
    op.create_index("ix_forecast_runs_organization_id", "forecast_runs", ["organization_id"])
    op.create_index("ix_forecast_runs_product_id", "forecast_runs", ["product_id"])
    op.create_index(
        "ix_forecast_runs_org_cutoff", "forecast_runs", ["organization_id", "training_cutoff"]
    )
    op.create_index(
        "ix_forecast_runs_org_prod",
        "forecast_runs",
        ["organization_id", "product_id", "created_at"],
    )

    op.create_table(
        "forecast_predictions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("forecast_run_id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=False),
        sa.Column("predicted_price", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("lower_bound", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("upper_bound", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("currency_code", sa.String(length=8), nullable=False),
        sa.Column("is_baseline_reference", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["forecast_run_id"], ["forecast_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("forecast_run_id", "step_index", name="uq_forecast_pred_run_step"),
    )
    op.create_index(
        "ix_forecast_predictions_forecast_run_id", "forecast_predictions", ["forecast_run_id"]
    )
    op.create_index(
        "ix_forecast_predictions_organization_id", "forecast_predictions", ["organization_id"]
    )
    op.create_index(
        "ix_forecast_pred_run_step", "forecast_predictions", ["forecast_run_id", "step_index"]
    )

    op.create_table(
        "forecast_evaluations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("forecast_run_id", sa.Uuid(), nullable=True),
        sa.Column("currency_code", sa.String(length=8), nullable=False),
        sa.Column("model_key", sa.String(length=64), nullable=False),
        sa.Column("model_version", sa.String(length=32), nullable=False),
        sa.Column("evaluation_methodology", sa.String(length=80), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("training_window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("training_window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("test_window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("test_window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("observation_count", sa.Integer(), nullable=False),
        sa.Column("fold_count", sa.Integer(), nullable=False),
        sa.Column("mae", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("rmse", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("mape", sa.Numeric(precision=9, scale=4), nullable=True),
        sa.Column("mape_note", sa.String(length=300), nullable=True),
        sa.Column("smape", sa.Numeric(precision=9, scale=4), nullable=True),
        sa.Column("wape", sa.Numeric(precision=9, scale=4), nullable=True),
        sa.Column("mean_bias", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("pi_coverage", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("baseline_model_key", sa.String(length=64), nullable=False),
        sa.Column("baseline_mae", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("baseline_rmse", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("beats_baseline", sa.Boolean(), nullable=True),
        sa.Column("validation_status", sa.String(length=48), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column(
            "evaluated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["forecast_run_id"], ["forecast_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_forecast_evaluations_forecast_run_id", "forecast_evaluations", ["forecast_run_id"]
    )
    op.create_index("ix_forecast_evaluations_model_key", "forecast_evaluations", ["model_key"])
    op.create_index(
        "ix_forecast_evaluations_organization_id", "forecast_evaluations", ["organization_id"]
    )
    op.create_index("ix_forecast_evaluations_product_id", "forecast_evaluations", ["product_id"])
    op.create_index(
        "ix_forecast_eval_org_model",
        "forecast_evaluations",
        ["organization_id", "model_key", "evaluated_at"],
    )
    op.create_index(
        "ix_forecast_eval_org_prod",
        "forecast_evaluations",
        ["organization_id", "product_id", "evaluated_at"],
    )

    op.create_table(
        "forecast_feature_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("forecast_run_id", sa.Uuid(), nullable=True),
        sa.Column("currency_code", sa.String(length=8), nullable=False),
        sa.Column("training_cutoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observation_count", sa.Integer(), nullable=False),
        sa.Column("distinct_days", sa.Integer(), nullable=False),
        sa.Column("duplicate_timestamps_count", sa.Integer(), nullable=False),
        sa.Column("missing_periods_count", sa.Integer(), nullable=False),
        sa.Column("interpolated_points_count", sa.Integer(), nullable=False),
        sa.Column("zero_price_count", sa.Integer(), nullable=False),
        sa.Column("sampling_frequency_hours", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("volatility_pct", sa.Numeric(precision=9, scale=4), nullable=True),
        sa.Column("discount_frequency", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("availability_rate", sa.Numeric(precision=5, scale=4), nullable=True),
        sa.Column("feature_summary_json", sa.JSON(), nullable=False),
        sa.Column("source_observation_ids", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["forecast_run_id"], ["forecast_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_forecast_feature_snapshots_forecast_run_id",
        "forecast_feature_snapshots",
        ["forecast_run_id"],
    )
    op.create_index(
        "ix_forecast_feature_snapshots_organization_id",
        "forecast_feature_snapshots",
        ["organization_id"],
    )
    op.create_index(
        "ix_forecast_feature_snapshots_product_id", "forecast_feature_snapshots", ["product_id"]
    )
    op.create_index(
        "ix_forecast_feat_org_prod_cutoff",
        "forecast_feature_snapshots",
        ["organization_id", "product_id", "training_cutoff"],
    )

    op.create_table(
        "market_anomalies",
        sa.Column("id", sa.Uuid(), nullable=False),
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
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("competitor_id", sa.Uuid(), nullable=True),
        sa.Column("market_id", sa.Uuid(), nullable=True),
        sa.Column("price_observation_id", sa.Uuid(), nullable=True),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("alert_event_id", sa.Uuid(), nullable=True),
        sa.Column("dedup_key", sa.String(length=180), nullable=False),
        sa.Column("anomaly_type", sa.String(length=48), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("currency_code", sa.String(length=8), nullable=False),
        sa.Column("observed_price", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("reference_mean", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("reference_median", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("z_score", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column("mad_score", sa.Numeric(precision=10, scale=4), nullable=True),
        sa.Column("pct_change", sa.Numeric(precision=9, scale=2), nullable=True),
        sa.Column("detection_method", sa.String(length=80), nullable=False),
        sa.Column("reference_window_days", sa.Integer(), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("reviewed_by_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["alert_event_id"], ["alert_events.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["competitor_id"], ["competitors.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["evidence_id"], ["raw_evidence_metadata.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["price_observation_id"], ["price_observations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "dedup_key", name="uq_market_anomalies_org_dedup"),
    )
    op.create_index("ix_market_anomalies_competitor_id", "market_anomalies", ["competitor_id"])
    op.create_index("ix_market_anomalies_market_id", "market_anomalies", ["market_id"])
    op.create_index(
        "ix_market_anomalies_organization_id", "market_anomalies", ["organization_id"]
    )
    op.create_index(
        "ix_market_anomalies_price_observation_id",
        "market_anomalies",
        ["price_observation_id"],
    )
    op.create_index("ix_market_anomalies_product_id", "market_anomalies", ["product_id"])
    op.create_index(
        "ix_market_anomalies_org_detected", "market_anomalies", ["organization_id", "detected_at"]
    )
    op.create_index(
        "ix_market_anomalies_org_sev_status",
        "market_anomalies",
        ["organization_id", "severity", "status"],
    )


def downgrade() -> None:
    op.drop_table("market_anomalies")
    op.drop_table("forecast_feature_snapshots")
    op.drop_table("forecast_evaluations")
    op.drop_table("forecast_predictions")
    op.drop_table("forecast_runs")
    op.drop_table("forecast_jobs")
    op.drop_table("forecast_model_registry")
