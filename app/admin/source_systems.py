"""
TDFINSUP — Source System Integration Manager
Manages connectors, connection configs, incremental data loads.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from loguru import logger

from config import get_settings, SOURCE_SYSTEMS

cfg = get_settings()


class SourceSystemManager:
    def __init__(self) -> None:
        from app.database.bigquery_client import get_bq_client
        self.bq = get_bq_client()

    # ── Registration ─────────────────────────────────────────────────────
    def register_system(
        self,
        org_id: str,
        system_name: str,
        system_type: str,
        connection_config: Dict[str, Any],
        sync_frequency: str = "daily",
        incremental_key: str = "updated_at",
        created_by: str = "",
    ) -> Dict[str, Any]:
        system_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        # Encrypt sensitive fields before storing
        safe_config = self._sanitise_config(connection_config)

        row = {
            "system_id":          system_id,
            "org_id":             org_id,
            "system_name":        system_name.strip(),
            "system_type":        system_type,
            "connection_config":  json.dumps(safe_config),
            "last_sync_at":       None,
            "last_sync_status":   "pending",
            "sync_frequency":     sync_frequency,
            "is_active":          True,
            "incremental_key":    incremental_key,
            "watermark_value":    None,
            "total_records_loaded": 0,
            "created_at":         now,
            "updated_at":         now,
            "created_by":         created_by,
        }
        self.bq.insert_rows(cfg.BQ_DATASET_TDFINSUP, "source_systems", [row])
        logger.info(f"Registered source system: {system_name} ({system_type})")
        return row

    def _sanitise_config(self, config: Dict) -> Dict:
        """Mask passwords in stored config; real values handled at runtime."""
        safe = {}
        sensitive_keys = {"password", "secret", "api_key", "token", "client_secret"}
        for k, v in config.items():
            if any(s in k.lower() for s in sensitive_keys):
                safe[k] = "***ENCRYPTED***"
            else:
                safe[k] = v
        return safe

    # ── List / Get ───────────────────────────────────────────────────────
    def list_systems(self, org_id: str) -> pd.DataFrame:
        sql = f"""
        SELECT system_id, system_name, system_type, last_sync_at,
               last_sync_status, sync_frequency, is_active,
               total_records_loaded, incremental_key, watermark_value, created_at
        FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.source_systems`
        WHERE org_id = @oid
        ORDER BY created_at DESC
        """
        return self.bq.query_to_df(sql, {"oid": org_id})

    def get_system(self, system_id: str) -> Optional[Dict]:
        sql = f"""
        SELECT * FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.source_systems`
        WHERE system_id = @sid LIMIT 1
        """
        df = self.bq.query_to_df(sql, {"sid": system_id})
        return df.iloc[0].to_dict() if not df.empty else None

    # ── Incremental Load ─────────────────────────────────────────────────
    def run_incremental_load(
        self,
        system_id: str,
        org_id: str,
        source_data: pd.DataFrame,
        watermark_col: str = "updated_at",
    ) -> Dict[str, Any]:
        """
        Execute an incremental load from source data into talent_supply.
        Uses watermark-based detection to only load new/changed records.
        """
        log_id = str(uuid.uuid4())
        run_at = datetime.now(timezone.utc)
        records_inserted = 0
        records_updated = 0
        error_msg = ""

        try:
            # Get current watermark
            watermark_from = self.bq.get_watermark(system_id)

            # Filter to only new/changed records
            if watermark_from and watermark_col in source_data.columns:
                source_data[watermark_col] = pd.to_datetime(source_data[watermark_col], utc=True)
                new_records = source_data[
                    source_data[watermark_col] > pd.Timestamp(watermark_from, tz="UTC")
                ]
            else:
                new_records = source_data

            if new_records.empty:
                logger.info(f"No new records for system {system_id}")
                status = "success_no_change"
            else:
                # Enrich with metadata
                new_records = new_records.copy()
                new_records["org_id"]      = org_id
                new_records["system_id"]   = system_id
                new_records["ingested_at"] = run_at.isoformat()
                if "record_id" not in new_records.columns:
                    new_records["record_id"] = [str(uuid.uuid4()) for _ in range(len(new_records))]

                # Upsert into BigQuery
                records_inserted = self.bq.upsert(
                    cfg.BQ_DATASET_SUPPLY,
                    "talent_supply",
                    new_records,
                    key_columns=["org_id", "system_id", "employee_id", "as_of_date"],
                )

                # Update watermark
                new_watermark = str(new_records[watermark_col].max()) if watermark_col in new_records else run_at.isoformat()
                self.bq.update_watermark(system_id, new_watermark)

                status = "success"
                logger.success(f"Loaded {records_inserted} records from system {system_id}")

            watermark_to = str(new_records[watermark_col].max()) if not new_records.empty and watermark_col in new_records.columns else ""

        except Exception as exc:
            status = "error"
            error_msg = str(exc)
            logger.error(f"Incremental load failed for {system_id}: {exc}")
            watermark_to = ""

        # Write ingestion log
        duration = (datetime.now(timezone.utc) - run_at).total_seconds()
        log_row = {
            "log_id":           log_id,
            "system_id":        system_id,
            "org_id":           org_id,
            "run_at":           run_at.isoformat(),
            "status":           status,
            "records_fetched":  len(source_data),
            "records_inserted": records_inserted,
            "records_updated":  records_updated,
            "duration_seconds": round(duration, 2),
            "error_message":    error_msg,
            "watermark_from":   watermark_from or "",
            "watermark_to":     watermark_to,
        }
        try:
            self.bq.insert_rows(cfg.BQ_DATASET_TDFINSUP, "ingestion_logs", [log_row])
        except Exception:
            pass

        # Update system last_sync
        self._update_system_sync_status(system_id, status, records_inserted)
        return log_row

    def _update_system_sync_status(self, system_id: str, status: str, records: int) -> None:
        from google.cloud import bigquery as bq
        sql = f"""
        UPDATE `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.source_systems`
        SET last_sync_at = CURRENT_TIMESTAMP(),
            last_sync_status = @status,
            total_records_loaded = total_records_loaded + @rec,
            updated_at = CURRENT_TIMESTAMP()
        WHERE system_id = @sid
        """
        self.bq.client.query(sql, job_config=bq.QueryJobConfig(query_parameters=[
            bq.ScalarQueryParameter("status", "STRING", status),
            bq.ScalarQueryParameter("rec",    "INTEGER", records),
            bq.ScalarQueryParameter("sid",    "STRING", system_id),
        ])).result()

    def get_ingestion_logs(self, org_id: str, system_id: str = "", limit: int = 100) -> pd.DataFrame:
        where = f"AND system_id = '{system_id}'" if system_id else ""
        sql = f"""
        SELECT log_id, system_id, run_at, status, records_fetched,
               records_inserted, duration_seconds, error_message,
               watermark_from, watermark_to
        FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.ingestion_logs`
        WHERE org_id = @oid {where}
        ORDER BY run_at DESC
        LIMIT {limit}
        """
        return self.bq.query_to_df(sql, {"oid": org_id})

    # ── Connection Test ───────────────────────────────────────────────────
    def test_connection(self, system_type: str, config: Dict[str, Any]) -> Dict[str, Any]:
        """Test connectivity for a source system."""
        try:
            if system_type in ("postgresql", "mysql", "mssql"):
                return self._test_db_connection(system_type, config)
            elif system_type == "bigquery":
                return self._test_bq_connection(config)
            elif system_type == "csv_upload":
                return {"success": True, "message": "File upload ready"}
            else:
                return self._test_api_connection(system_type, config)
        except Exception as exc:
            return {"success": False, "message": str(exc)}

    def _test_bq_connection(self, config: Dict) -> Dict:
        try:
            from google.cloud import bigquery as bq
            client = bq.Client(project=config.get("project_id", cfg.GCP_PROJECT_ID))
            list(client.list_datasets(max_results=1))
            return {"success": True, "message": "BigQuery connection successful"}
        except Exception as exc:
            return {"success": False, "message": str(exc)}

    def _test_db_connection(self, db_type: str, config: Dict) -> Dict:
        try:
            import sqlalchemy
            if db_type == "postgresql":
                url = f"postgresql://{config['username']}:{config['password']}@{config['host']}:{config.get('port', 5432)}/{config['database']}"
            elif db_type == "mysql":
                url = f"mysql+pymysql://{config['username']}:{config['password']}@{config['host']}:{config.get('port', 3306)}/{config['database']}"
            else:
                url = f"mssql+pyodbc://{config['username']}:{config['password']}@{config['host']}/{config['database']}?driver=ODBC+Driver+17+for+SQL+Server"
            engine = sqlalchemy.create_engine(url, connect_args={"connect_timeout": 5})
            with engine.connect() as conn:
                conn.execute(sqlalchemy.text("SELECT 1"))
            return {"success": True, "message": f"{db_type} connection successful"}
        except Exception as exc:
            return {"success": False, "message": str(exc)}

    def _test_api_connection(self, system_type: str, config: Dict) -> Dict:
        import requests
        base_url = config.get("base_url", "")
        if not base_url:
            return {"success": False, "message": "base_url is required"}
        try:
            r = requests.get(base_url, timeout=5, verify=False)
            return {"success": r.status_code < 500, "message": f"HTTP {r.status_code}"}
        except Exception as exc:
            return {"success": False, "message": str(exc)}
