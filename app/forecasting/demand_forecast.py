"""
TDFINSUP — Demand Forecast Engine
Orchestrates forecasting runs, saves results, manages model registry.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from loguru import logger

from config import get_settings, DEMAND_REASONS
from app.forecasting.algorithms import get_forecaster, ForecastResult

cfg = get_settings()


class DemandForecastEngine:
    def __init__(self) -> None:
        from app.database.bigquery_client import get_bq_client
        self.bq = get_bq_client()

    # ── Main entry point ──────────────────────────────────────────────────
    def run_forecast(
        self,
        org_id: str,
        user_id: str,
        forecast_name: str,
        history_df: pd.DataFrame,          # ds, y columns
        algorithm: str = "prophet",
        demand_reason: str = "Business Growth",
        horizon: int = 12,
        granularity: str = "monthly",
        job_family: str = "",
        department: str = "",
        location: str = "",
        job_level: str = "",
        extra_params: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """
        Execute a forecast run.
        Returns a dict with forecast_id, metrics, forecast_df and explanation.
        """
        forecast_id = str(uuid.uuid4())
        started_at = datetime.now(timezone.utc)
        logger.info(f"Starting forecast [{algorithm}] for org={org_id}, horizon={horizon}, granularity={granularity}")

        # Validate history
        history_df = self._validate_history(history_df, granularity)

        try:
            forecaster = get_forecaster(algorithm)
            kwargs = {"horizon": horizon, "granularity": granularity}
            if extra_params:
                kwargs.update(extra_params)

            result: ForecastResult = forecaster.fit_predict(history_df, **kwargs)
            status = "completed"
            logger.success(f"Forecast {forecast_id} completed — MAPE={result.metrics.get('mape', 'N/A')}%")

        except Exception as exc:
            logger.error(f"Forecast {forecast_id} failed: {exc}")
            # Fallback: simple trend extrapolation
            result = self._fallback_forecast(history_df, horizon, granularity)
            status = "completed_fallback"

        completed_at = datetime.now(timezone.utc)

        # Serialise forecast
        forecast_json = result.forecast_df.copy()
        forecast_json["ds"] = forecast_json["ds"].astype(str)
        forecast_payload = {
            "dates":       forecast_json["ds"].tolist(),
            "yhat":        forecast_json["yhat"].round(2).tolist(),
            "yhat_lower":  forecast_json["yhat_lower"].round(2).tolist(),
            "yhat_upper":  forecast_json["yhat_upper"].round(2).tolist(),
        }

        # Persist to BigQuery
        row = {
            "forecast_id":      forecast_id,
            "org_id":           org_id,
            "created_by":       user_id,
            "forecast_name":    forecast_name,
            "demand_reason":    demand_reason,
            "job_family":       job_family,
            "job_level":        job_level,
            "department":       department,
            "location":         location,
            "algorithm":        algorithm,
            "forecast_horizon": horizon,
            "granularity":      granularity,
            "mape_score":       result.metrics.get("mape"),
            "rmse_score":       result.metrics.get("rmse"),
            "r2_score":         result.metrics.get("r2"),
            "status":           status,
            "forecast_json":    json.dumps(forecast_payload),
            "model_params_json":json.dumps(result.model_params),
            "created_at":       started_at.isoformat(),
            "completed_at":     completed_at.isoformat(),
            "notes":            result.explanation,
        }
        try:
            self.bq.insert_rows(cfg.BQ_DATASET_FORECAST, "demand_forecasts", [row])
        except Exception as exc:
            logger.warning(f"Failed to persist forecast to BigQuery: {exc}")

        return {
            "forecast_id":    forecast_id,
            "status":         status,
            "algorithm":      algorithm,
            "metrics":        result.metrics,
            "forecast_df":    result.forecast_df,
            "explanation":    result.explanation,
            "feature_importance": result.feature_importance,
            "training_history": result.training_history,
            "model_params":   result.model_params,
        }

    # ── Helpers ───────────────────────────────────────────────────────────
    def _validate_history(self, df: pd.DataFrame, granularity: str) -> pd.DataFrame:
        df = df.copy()
        if "ds" not in df.columns or "y" not in df.columns:
            raise ValueError("History DataFrame must have 'ds' and 'y' columns")
        df["ds"] = pd.to_datetime(df["ds"])
        df["y"] = pd.to_numeric(df["y"], errors="coerce").fillna(0).clip(lower=0)
        df = df.sort_values("ds").reset_index(drop=True)
        min_rows = 6 if granularity == "weekly" else 3
        if len(df) < min_rows:
            raise ValueError(f"Need at least {min_rows} historical periods. Got {len(df)}.")
        return df

    def _fallback_forecast(self, history: pd.DataFrame, horizon: int, granularity: str) -> ForecastResult:
        """Simple linear trend extrapolation as fallback."""
        from app.forecasting.algorithms import _add_ci
        y = history["y"].values
        x = np.arange(len(y))
        coeffs = np.polyfit(x, y, 1) if len(y) > 1 else [0, y[-1]]
        last_date = pd.to_datetime(history["ds"].iloc[-1])
        dates, preds = [], []
        for i in range(horizon):
            next_date = last_date + pd.DateOffset(months=i + 1) if granularity == "monthly" \
                        else last_date + pd.DateOffset(weeks=i + 1)
            pred = max(0, coeffs[0] * (len(y) + i) + coeffs[1])
            dates.append(next_date); preds.append(pred)
        forecast_df = _add_ci(pd.DataFrame({"ds": dates, "yhat": preds}))
        from app.forecasting.algorithms import ForecastResult
        return ForecastResult(
            algorithm="linear_trend_fallback",
            forecast_df=forecast_df,
            metrics={},
            model_params={"slope": round(coeffs[0], 4), "intercept": round(coeffs[1], 4)},
            explanation="Linear trend extrapolation (fallback — primary model failed).",
        )

    # ── List / Get forecasts ──────────────────────────────────────────────
    def list_forecasts(self, org_id: str, limit: int = 50) -> pd.DataFrame:
        sql = f"""
        SELECT forecast_id, forecast_name, demand_reason, algorithm,
               granularity, forecast_horizon, mape_score, r2_score,
               status, created_at, completed_at, created_by,
               job_family, department, location
        FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_FORECAST}.demand_forecasts`
        WHERE org_id = @oid
        ORDER BY created_at DESC
        LIMIT {limit}
        """
        return self.bq.query_to_df(sql, {"oid": org_id})

    def get_forecast(self, forecast_id: str) -> Optional[Dict]:
        sql = f"""
        SELECT * FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_FORECAST}.demand_forecasts`
        WHERE forecast_id = @fid LIMIT 1
        """
        df = self.bq.query_to_df(sql, {"fid": forecast_id})
        if df.empty:
            return None
        row = df.iloc[0].to_dict()
        row["forecast_data"] = json.loads(row.get("forecast_json") or "{}")
        row["model_params"]  = json.loads(row.get("model_params_json") or "{}")
        return row

    # ── Demo data generator ───────────────────────────────────────────────
    @staticmethod
    def generate_demo_history(
        periods: int = 36,
        base_demand: int = 100,
        granularity: str = "monthly",
        seed: int = 42,
    ) -> pd.DataFrame:
        """Generate synthetic historical demand data for demos."""
        rng = np.random.default_rng(seed)
        freq = "MS" if granularity == "monthly" else "W"
        dates = pd.date_range(end=datetime.now(), periods=periods, freq=freq)
        trend = np.linspace(0, base_demand * 0.3, periods)
        seasonality = base_demand * 0.15 * np.sin(2 * np.pi * np.arange(periods) / (52 if granularity == "weekly" else 12))
        noise = rng.normal(0, base_demand * 0.05, periods)
        y = base_demand + trend + seasonality + noise
        y = np.clip(y, 0, None).round()
        return pd.DataFrame({"ds": dates, "y": y})

    # ── Accuracy comparison ───────────────────────────────────────────────
    def compare_algorithms(
        self,
        history_df: pd.DataFrame,
        horizon: int = 6,
        granularity: str = "monthly",
        algorithms: Optional[List[str]] = None,
    ) -> pd.DataFrame:
        if algorithms is None:
            algorithms = ["prophet", "arima", "xgboost", "lightgbm"]
        rows = []
        for algo in algorithms:
            try:
                forecaster = get_forecaster(algo)
                result = forecaster.fit_predict(history_df.copy(), horizon=horizon, granularity=granularity)
                rows.append({
                    "Algorithm": algo.upper(),
                    "MAPE (%)":  round(result.metrics.get("mape", 0), 2),
                    "RMSE":      round(result.metrics.get("rmse", 0), 2),
                    "R² Score":  round(result.metrics.get("r2", 0), 4),
                    "MAE":       round(result.metrics.get("mae", 0), 2),
                })
            except Exception as exc:
                logger.warning(f"Compare {algo}: {exc}")
                rows.append({"Algorithm": algo.upper(), "MAPE (%)": None, "RMSE": None, "R² Score": None, "MAE": None})

        df = pd.DataFrame(rows).sort_values("MAPE (%)", ascending=True)
        return df
