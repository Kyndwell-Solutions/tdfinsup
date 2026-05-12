"""
TDFINSUP — Organisation Management
Create, update, list and deactivate organisations.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from loguru import logger

from config import get_settings

cfg = get_settings()


class OrgManager:
    def __init__(self) -> None:
        from app.database.bigquery_client import get_bq_client
        self.bq = get_bq_client()

    def create_org(
        self,
        org_name: str,
        industry: str = "",
        country: str = "",
        timezone_str: str = "UTC",
        plan_type: str = "standard",
        max_users: int = 50,
        created_by: str = "",
    ) -> Dict[str, Any]:
        org_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        row = {
            "org_id":       org_id,
            "org_name":     org_name.strip(),
            "industry":     industry,
            "country":      country,
            "timezone":     timezone_str,
            "logo_url":     "",
            "max_users":    max_users,
            "plan_type":    plan_type,
            "is_active":    True,
            "created_at":   now,
            "updated_at":   now,
            "created_by":   created_by,
            "settings_json": json.dumps({"theme": "default"}),
        }
        self.bq.insert_rows(cfg.BQ_DATASET_TDFINSUP, "organisations", [row])
        logger.info(f"Created organisation: {org_name} ({org_id})")
        return row

    def list_orgs(self, active_only: bool = False) -> pd.DataFrame:
        where = "WHERE is_active = TRUE" if active_only else ""
        sql = f"""
        SELECT org_id, org_name, industry, country, plan_type,
               max_users, is_active, created_at
        FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.organisations`
        {where}
        ORDER BY created_at DESC
        """
        return self.bq.query_to_df(sql)

    def get_org(self, org_id: str) -> Optional[Dict]:
        sql = f"""
        SELECT * FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.organisations`
        WHERE org_id = @org_id LIMIT 1
        """
        df = self.bq.query_to_df(sql, {"org_id": org_id})
        if df.empty:
            return None
        return df.iloc[0].to_dict()

    def update_org(self, org_id: str, updates: Dict[str, Any]) -> None:
        from google.cloud import bigquery as bq
        allowed = {"org_name", "industry", "country", "timezone", "plan_type", "max_users", "logo_url"}
        sets = []
        params = [bq.ScalarQueryParameter("oid", "STRING", org_id)]
        for k, v in updates.items():
            if k in allowed:
                sets.append(f"{k} = @{k}")
                params.append(bq.ScalarQueryParameter(k, "STRING", str(v)))
        if not sets:
            return
        sets.append("updated_at = CURRENT_TIMESTAMP()")
        sql = f"""
        UPDATE `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.organisations`
        SET {", ".join(sets)}
        WHERE org_id = @oid
        """
        self.bq.client.query(sql, job_config=bq.QueryJobConfig(query_parameters=params)).result()

    def toggle_org_active(self, org_id: str, active: bool) -> None:
        from google.cloud import bigquery as bq
        sql = f"""
        UPDATE `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.organisations`
        SET is_active = @active, updated_at = CURRENT_TIMESTAMP()
        WHERE org_id = @oid
        """
        self.bq.client.query(sql, job_config=bq.QueryJobConfig(query_parameters=[
            bq.ScalarQueryParameter("active", "BOOL", active),
            bq.ScalarQueryParameter("oid", "STRING", org_id),
        ])).result()

    def get_org_stats(self, org_id: str) -> Dict[str, Any]:
        sql = f"""
        SELECT
          (SELECT COUNT(*) FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.users`
           WHERE org_id = @oid AND is_active = TRUE) AS active_users,
          (SELECT COUNT(*) FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_TDFINSUP}.source_systems`
           WHERE org_id = @oid AND is_active = TRUE) AS active_sources,
          (SELECT COUNT(*) FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_FORECAST}.demand_forecasts`
           WHERE org_id = @oid) AS total_forecasts,
          (SELECT COUNT(*) FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_SUPPLY}.talent_supply`
           WHERE org_id = @oid) AS supply_records
        """
        df = self.bq.query_to_df(sql, {"oid": org_id})
        return df.iloc[0].to_dict() if not df.empty else {}
