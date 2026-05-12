"""
TDFINSUP — BigQuery Client
Handles all BigQuery operations: DDL, DML, incremental loads, queries.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from google.api_core.exceptions import GoogleAPIError, NotFound
from google.cloud import bigquery
from google.oauth2 import service_account
from loguru import logger

from config import get_settings

cfg = get_settings()


# ─────────────────────────────────────────────────────────────────────────────
# BigQuery Schema Definitions
# ─────────────────────────────────────────────────────────────────────────────
SCHEMAS: Dict[str, List[bigquery.SchemaField]] = {
    # ── Organisations ──────────────────────────────────────────────────────
    "organisations": [
        bigquery.SchemaField("org_id",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("org_name",        "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("industry",        "STRING"),
        bigquery.SchemaField("country",         "STRING"),
        bigquery.SchemaField("timezone",        "STRING"),
        bigquery.SchemaField("logo_url",        "STRING"),
        bigquery.SchemaField("max_users",       "INTEGER"),
        bigquery.SchemaField("plan_type",       "STRING"),
        bigquery.SchemaField("is_active",       "BOOL",      mode="REQUIRED"),
        bigquery.SchemaField("created_at",      "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("updated_at",      "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("created_by",      "STRING"),
        bigquery.SchemaField("settings_json",   "JSON"),
    ],
    # ── Users ──────────────────────────────────────────────────────────────
    "users": [
        bigquery.SchemaField("user_id",         "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("org_id",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("email",           "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("full_name",       "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("role",            "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("hashed_password", "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("is_active",       "BOOL",      mode="REQUIRED"),
        bigquery.SchemaField("last_login",      "TIMESTAMP"),
        bigquery.SchemaField("created_at",      "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("updated_at",      "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("created_by",      "STRING"),
        bigquery.SchemaField("preferences_json","JSON"),
        bigquery.SchemaField("mfa_enabled",     "BOOL"),
        bigquery.SchemaField("password_changed_at","TIMESTAMP"),
    ],
    # ── Source Systems ─────────────────────────────────────────────────────
    "source_systems": [
        bigquery.SchemaField("system_id",       "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("org_id",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("system_name",     "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("system_type",     "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("connection_config","JSON"),
        bigquery.SchemaField("last_sync_at",    "TIMESTAMP"),
        bigquery.SchemaField("last_sync_status","STRING"),
        bigquery.SchemaField("sync_frequency",  "STRING"),
        bigquery.SchemaField("is_active",       "BOOL",      mode="REQUIRED"),
        bigquery.SchemaField("incremental_key", "STRING"),
        bigquery.SchemaField("watermark_value", "STRING"),
        bigquery.SchemaField("total_records_loaded","INTEGER"),
        bigquery.SchemaField("created_at",      "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("updated_at",      "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("created_by",      "STRING"),
    ],
    # ── Ingestion Logs ─────────────────────────────────────────────────────
    "ingestion_logs": [
        bigquery.SchemaField("log_id",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("system_id",       "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("org_id",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("run_at",          "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("status",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("records_fetched", "INTEGER"),
        bigquery.SchemaField("records_inserted","INTEGER"),
        bigquery.SchemaField("records_updated", "INTEGER"),
        bigquery.SchemaField("duration_seconds","FLOAT"),
        bigquery.SchemaField("error_message",   "STRING"),
        bigquery.SchemaField("watermark_from",  "STRING"),
        bigquery.SchemaField("watermark_to",    "STRING"),
    ],
    # ── Talent Supply Data ─────────────────────────────────────────────────
    "talent_supply": [
        bigquery.SchemaField("record_id",       "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("org_id",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("system_id",       "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("employee_id",     "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("full_name",       "STRING"),
        bigquery.SchemaField("job_title",       "STRING"),
        bigquery.SchemaField("job_family",      "STRING"),
        bigquery.SchemaField("job_level",       "STRING"),
        bigquery.SchemaField("department",      "STRING"),
        bigquery.SchemaField("cost_center",     "STRING"),
        bigquery.SchemaField("location",        "STRING"),
        bigquery.SchemaField("country",         "STRING"),
        bigquery.SchemaField("skills_json",     "JSON"),
        bigquery.SchemaField("hire_date",       "DATE"),
        bigquery.SchemaField("tenure_months",   "INTEGER"),
        bigquery.SchemaField("employment_type", "STRING"),
        bigquery.SchemaField("status",          "STRING"),
        bigquery.SchemaField("performance_rating","FLOAT"),
        bigquery.SchemaField("flight_risk_score","FLOAT"),
        bigquery.SchemaField("salary_band",     "STRING"),
        bigquery.SchemaField("manager_id",      "STRING"),
        bigquery.SchemaField("as_of_date",      "DATE",      mode="REQUIRED"),
        bigquery.SchemaField("ingested_at",     "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("source_updated_at","TIMESTAMP"),
    ],
    # ── Demand Forecasts ───────────────────────────────────────────────────
    "demand_forecasts": [
        bigquery.SchemaField("forecast_id",     "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("org_id",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("created_by",      "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("forecast_name",   "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("demand_reason",   "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("job_family",      "STRING"),
        bigquery.SchemaField("job_level",       "STRING"),
        bigquery.SchemaField("department",      "STRING"),
        bigquery.SchemaField("location",        "STRING"),
        bigquery.SchemaField("algorithm",       "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("forecast_horizon","INTEGER"),
        bigquery.SchemaField("granularity",     "STRING"),
        bigquery.SchemaField("mape_score",      "FLOAT"),
        bigquery.SchemaField("rmse_score",      "FLOAT"),
        bigquery.SchemaField("r2_score",        "FLOAT"),
        bigquery.SchemaField("status",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("forecast_json",   "JSON"),
        bigquery.SchemaField("model_params_json","JSON"),
        bigquery.SchemaField("created_at",      "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("completed_at",    "TIMESTAMP"),
        bigquery.SchemaField("notes",           "STRING"),
    ],
    # ── Supply Plans ──────────────────────────────────────────────────────
    "supply_plans": [
        bigquery.SchemaField("plan_id",         "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("org_id",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("forecast_id",     "STRING"),
        bigquery.SchemaField("created_by",      "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("plan_name",       "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("plan_status",     "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("gap_analysis_json","JSON"),
        bigquery.SchemaField("recommendations_json","JSON"),
        bigquery.SchemaField("created_at",      "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("updated_at",      "TIMESTAMP", mode="REQUIRED"),
    ],
    # ── Audit Logs ────────────────────────────────────────────────────────
    "audit_logs": [
        bigquery.SchemaField("audit_id",        "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("org_id",          "STRING"),
        bigquery.SchemaField("user_id",         "STRING"),
        bigquery.SchemaField("action",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("resource_type",   "STRING"),
        bigquery.SchemaField("resource_id",     "STRING"),
        bigquery.SchemaField("details_json",    "JSON"),
        bigquery.SchemaField("ip_address",      "STRING"),
        bigquery.SchemaField("user_agent",      "STRING"),
        bigquery.SchemaField("timestamp",       "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("status",          "STRING"),
    ],
    # ── AI Chat History ───────────────────────────────────────────────────
    "chat_history": [
        bigquery.SchemaField("message_id",      "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("session_id",      "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("org_id",          "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("user_id",         "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("role",            "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("content",         "STRING",    mode="REQUIRED"),
        bigquery.SchemaField("tool_calls_json", "JSON"),
        bigquery.SchemaField("timestamp",       "TIMESTAMP", mode="REQUIRED"),
        bigquery.SchemaField("tokens_used",     "INTEGER"),
    ],
}


# ─────────────────────────────────────────────────────────────────────────────
# Client
# ─────────────────────────────────────────────────────────────────────────────
class BigQueryClient:
    """Thread-safe BigQuery client wrapper with helper methods."""

    def __init__(self) -> None:
        self._client: Optional[bigquery.Client] = None

    def _get_client(self) -> bigquery.Client:
        if self._client is None:
            creds_path = cfg.GOOGLE_APPLICATION_CREDENTIALS
            if creds_path and creds_path != "" and __import__("os").path.exists(creds_path):
                creds = service_account.Credentials.from_service_account_file(creds_path)
                self._client = bigquery.Client(project=cfg.GCP_PROJECT_ID, credentials=creds)
            else:
                # Use ADC (Application Default Credentials) for Cloud Run / GKE
                self._client = bigquery.Client(project=cfg.GCP_PROJECT_ID)
        return self._client

    @property
    def client(self) -> bigquery.Client:
        return self._get_client()

    # ── Dataset helpers ──────────────────────────────────────────────────
    def ensure_dataset(self, dataset_id: str) -> None:
        """Create dataset if it doesn't exist."""
        full_id = f"{cfg.GCP_PROJECT_ID}.{dataset_id}"
        try:
            self.client.get_dataset(full_id)
        except NotFound:
            ds = bigquery.Dataset(full_id)
            ds.location = cfg.BQ_LOCATION
            self.client.create_dataset(ds, exists_ok=True)
            logger.info(f"Created BigQuery dataset: {full_id}")

    def ensure_all_datasets(self) -> None:
        for ds in [cfg.BQ_DATASET_TDFINSUP, cfg.BQ_DATASET_FORECAST,
                   cfg.BQ_DATASET_SUPPLY, cfg.BQ_DATASET_AUDIT]:
            self.ensure_dataset(ds)

    # ── Table helpers ────────────────────────────────────────────────────
    def _table_ref(self, dataset: str, table: str) -> str:
        return f"{cfg.GCP_PROJECT_ID}.{dataset}.{table}"

    def ensure_table(self, dataset: str, table: str, schema: List[bigquery.SchemaField]) -> None:
        ref = self._table_ref(dataset, table)
        try:
            self.client.get_table(ref)
        except NotFound:
            tbl = bigquery.Table(ref, schema=schema)
            self.client.create_table(tbl, exists_ok=True)
            logger.info(f"Created BigQuery table: {ref}")

    def initialise_schema(self) -> None:
        """Create all required datasets and tables on first run."""
        self.ensure_all_datasets()
        dataset_map = {
            "organisations":    cfg.BQ_DATASET_TDFINSUP,
            "users":            cfg.BQ_DATASET_TDFINSUP,
            "source_systems":   cfg.BQ_DATASET_TDFINSUP,
            "ingestion_logs":   cfg.BQ_DATASET_TDFINSUP,
            "talent_supply":    cfg.BQ_DATASET_SUPPLY,
            "demand_forecasts": cfg.BQ_DATASET_FORECAST,
            "supply_plans":     cfg.BQ_DATASET_FORECAST,
            "audit_logs":       cfg.BQ_DATASET_AUDIT,
            "chat_history":     cfg.BQ_DATASET_TDFINSUP,
        }
        for table, dataset in dataset_map.items():
            self.ensure_table(dataset, table, SCHEMAS[table])
        logger.success("BigQuery schema initialised ✅")

    # ── CRUD helpers ─────────────────────────────────────────────────────
    def insert_rows(self, dataset: str, table: str, rows: List[Dict[str, Any]]) -> None:
        """Insert rows into a BigQuery table (streaming insert)."""
        ref = self._table_ref(dataset, table)
        errors = self.client.insert_rows_json(ref, rows)
        if errors:
            raise RuntimeError(f"BigQuery insert errors: {errors}")

    def query_to_df(self, sql: str, params: Optional[Dict] = None) -> pd.DataFrame:
        """Execute SQL and return a DataFrame."""
        job_config = bigquery.QueryJobConfig()
        if params:
            job_config.query_parameters = [
                bigquery.ScalarQueryParameter(k, "STRING", v)
                for k, v in params.items()
            ]
        job = self.client.query(sql, job_config=job_config)
        return job.result().to_dataframe()

    def run_query(self, sql: str) -> bigquery.QueryJob:
        return self.client.query(sql)

    # ── Upsert (merge) ───────────────────────────────────────────────────
    def upsert(
        self,
        dataset: str,
        table: str,
        df: pd.DataFrame,
        key_columns: List[str],
    ) -> int:
        """Upsert a DataFrame into BigQuery using a temp table + MERGE."""
        tmp_table = f"tmp_{table}_{uuid.uuid4().hex[:8]}"
        tmp_ref = self._table_ref(dataset, tmp_table)
        full_ref = self._table_ref(dataset, table)

        # Upload staging table
        job_config = bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE")
        job = self.client.load_table_from_dataframe(df, tmp_ref, job_config=job_config)
        job.result()

        on_clause = " AND ".join(f"T.{c} = S.{c}" for c in key_columns)
        update_cols = [c for c in df.columns if c not in key_columns]
        update_clause = ", ".join(f"T.{c} = S.{c}" for c in update_cols)
        insert_cols = ", ".join(df.columns)
        insert_vals = ", ".join(f"S.{c}" for c in df.columns)

        merge_sql = f"""
        MERGE `{full_ref}` AS T
        USING `{tmp_ref}` AS S
        ON {on_clause}
        WHEN MATCHED THEN
          UPDATE SET {update_clause}
        WHEN NOT MATCHED THEN
          INSERT ({insert_cols}) VALUES ({insert_vals})
        """
        job = self.client.query(merge_sql)
        job.result()
        # Clean up temp table
        self.client.delete_table(tmp_ref, not_found_ok=True)
        return len(df)

    # ── Incremental load helpers ─────────────────────────────────────────
    def get_watermark(self, system_id: str) -> Optional[str]:
        sql = f"""
        SELECT watermark_value
        FROM `{self._table_ref(cfg.BQ_DATASET_TDFINSUP, 'source_systems')}`
        WHERE system_id = @system_id
        LIMIT 1
        """
        df = self.query_to_df(sql, {"system_id": system_id})
        if df.empty:
            return None
        return str(df.iloc[0]["watermark_value"])

    def update_watermark(self, system_id: str, watermark: str) -> None:
        sql = f"""
        UPDATE `{self._table_ref(cfg.BQ_DATASET_TDFINSUP, 'source_systems')}`
        SET watermark_value = @wm, updated_at = CURRENT_TIMESTAMP()
        WHERE system_id = @sid
        """
        job_config = bigquery.QueryJobConfig(
            query_parameters=[
                bigquery.ScalarQueryParameter("wm", "STRING", watermark),
                bigquery.ScalarQueryParameter("sid", "STRING", system_id),
            ]
        )
        self.client.query(sql, job_config=job_config).result()

    # ── Audit helpers ────────────────────────────────────────────────────
    def log_audit(
        self,
        action: str,
        user_id: str = "",
        org_id: str = "",
        resource_type: str = "",
        resource_id: str = "",
        details: Optional[Dict] = None,
        status: str = "success",
    ) -> None:
        row = {
            "audit_id":      str(uuid.uuid4()),
            "org_id":        org_id,
            "user_id":       user_id,
            "action":        action,
            "resource_type": resource_type,
            "resource_id":   resource_id,
            "details_json":  json.dumps(details or {}),
            "timestamp":     datetime.now(timezone.utc).isoformat(),
            "status":        status,
        }
        try:
            self.insert_rows(cfg.BQ_DATASET_AUDIT, "audit_logs", [row])
        except Exception as exc:
            logger.warning(f"Audit log failed: {exc}")


# ── Singleton ────────────────────────────────────────────────────────────────
_bq_client: Optional[BigQueryClient] = None


def get_bq_client() -> BigQueryClient:
    global _bq_client
    if _bq_client is None:
        _bq_client = BigQueryClient()
    return _bq_client
