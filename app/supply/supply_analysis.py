"""
TDFINSUP — Supply Planning & Gap Analysis Engine
Analyses existing talent supply against demand forecast,
computes gaps, generates recommendations and scenario plans.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from loguru import logger

from config import get_settings

cfg = get_settings()


# ─────────────────────────────────────────────────────────────────────────────
# Supply Analyser
# ─────────────────────────────────────────────────────────────────────────────
class SupplyPlanningEngine:
    def __init__(self) -> None:
        from app.database.bigquery_client import get_bq_client
        self.bq = get_bq_client()

    # ── Load supply data ──────────────────────────────────────────────────
    def get_supply_snapshot(
        self,
        org_id: str,
        as_of_date: Optional[str] = None,
        filters: Optional[Dict[str, str]] = None,
    ) -> pd.DataFrame:
        """Retrieve latest talent supply data from BigQuery."""
        date_filter = f"AND as_of_date = '{as_of_date}'" if as_of_date else \
                      "AND as_of_date = (SELECT MAX(as_of_date) FROM `{p}.{s}.talent_supply` WHERE org_id = @oid)".format(
                          p=cfg.GCP_PROJECT_ID, s=cfg.BQ_DATASET_SUPPLY)

        extra = ""
        if filters:
            for col, val in filters.items():
                if val:
                    extra += f" AND {col} = '{val}'"

        sql = f"""
        SELECT employee_id, full_name, job_title, job_family, job_level,
               department, cost_center, location, country, skills_json,
               hire_date, tenure_months, employment_type, status,
               performance_rating, flight_risk_score, salary_band, manager_id,
               as_of_date, ingested_at
        FROM `{cfg.GCP_PROJECT_ID}.{cfg.BQ_DATASET_SUPPLY}.talent_supply`
        WHERE org_id = @oid
          AND status = 'Active'
          {date_filter}
          {extra}
        ORDER BY job_family, department
        """
        try:
            return self.bq.query_to_df(sql, {"oid": org_id})
        except Exception as exc:
            logger.warning(f"Supply query failed: {exc}. Using demo data.")
            return self._demo_supply_data()

    # ── Gap analysis ──────────────────────────────────────────────────────
    def compute_gap_analysis(
        self,
        supply_df: pd.DataFrame,
        forecast_df: pd.DataFrame,          # ds, yhat columns
        group_by: str = "job_family",
        attrition_rate: float = 0.12,       # annual
        internal_mobility_rate: float = 0.05,
    ) -> pd.DataFrame:
        """
        Compute demand-supply gap for each forecast period.
        Returns a DataFrame: ds, demand, supply_start, attrition_loss,
                             internal_fill, net_supply, gap, gap_pct, action
        """
        current_supply = len(supply_df)
        rows = []

        for _, row in forecast_df.iterrows():
            demand = max(0, round(float(row["yhat"])))
            # Monthly attrition
            monthly_attrition = current_supply * (attrition_rate / 12)
            internal_fill = current_supply * (internal_mobility_rate / 12)
            net_supply = max(0, current_supply - monthly_attrition + internal_fill)
            gap = demand - net_supply
            gap_pct = (gap / demand * 100) if demand > 0 else 0

            if gap > 0:
                action = "🔴 Hire" if gap_pct > 10 else "🟡 Hire"
            elif gap < -5:
                action = "🟢 Surplus"
            else:
                action = "✅ Balanced"

            rows.append({
                "Period":          str(row["ds"])[:10],
                "Demand":          demand,
                "Supply (Start)":  round(current_supply),
                "Attrition Loss":  round(monthly_attrition),
                "Internal Fill":   round(internal_fill),
                "Net Supply":      round(net_supply),
                "Gap":             round(gap),
                "Gap %":           round(gap_pct, 1),
                "Action":          action,
                "Demand Lower":    round(float(row.get("yhat_lower", row["yhat"] * 0.9))),
                "Demand Upper":    round(float(row.get("yhat_upper", row["yhat"] * 1.1))),
            })
            # Supply evolves: we must hire for positive gaps
            current_supply = net_supply + max(0, gap)  # assumption: gap filled

        return pd.DataFrame(rows)

    # ── Skill gap ─────────────────────────────────────────────────────────
    def compute_skill_gaps(
        self,
        supply_df: pd.DataFrame,
        required_skills: List[str],
        target_coverage_pct: float = 80.0,
    ) -> pd.DataFrame:
        """Analyse skill coverage across current supply."""
        skill_counts: Dict[str, int] = {sk: 0 for sk in required_skills}
        total_employees = len(supply_df)

        for _, emp in supply_df.iterrows():
            try:
                skills = json.loads(emp.get("skills_json") or "[]")
                if isinstance(skills, dict):
                    skills = list(skills.keys())
            except Exception:
                skills = []
            for sk in required_skills:
                if any(sk.lower() in s.lower() for s in skills):
                    skill_counts[sk] += 1

        rows = []
        for sk, count in skill_counts.items():
            pct = (count / total_employees * 100) if total_employees > 0 else 0
            gap = max(0, target_coverage_pct - pct)
            rows.append({
                "Skill":           sk,
                "Current Count":   count,
                "Coverage %":      round(pct, 1),
                "Target %":        target_coverage_pct,
                "Gap %":           round(gap, 1),
                "Status":          "✅ Met" if pct >= target_coverage_pct else "🔴 Deficit",
                "Priority":        "High" if gap > 30 else ("Medium" if gap > 10 else "Low"),
            })

        return pd.DataFrame(rows).sort_values("Gap %", ascending=False)

    # ── Flight risk analysis ──────────────────────────────────────────────
    def flight_risk_analysis(self, supply_df: pd.DataFrame) -> Dict[str, Any]:
        """Analyse attrition risk across the workforce."""
        if "flight_risk_score" not in supply_df.columns:
            supply_df["flight_risk_score"] = np.random.uniform(0, 1, len(supply_df))

        risk_df = supply_df.copy()
        risk_df["risk_band"] = pd.cut(
            risk_df["flight_risk_score"].fillna(0),
            bins=[0, 0.33, 0.66, 1.01],
            labels=["Low (0-33%)", "Medium (33-66%)", "High (66-100%)"],
        )
        risk_summary = risk_df["risk_band"].value_counts().to_dict()

        high_risk = risk_df[risk_df["flight_risk_score"] >= 0.66].copy()
        high_risk_by_dept = high_risk.groupby("department").size().reset_index(name="High Risk Count") \
            if "department" in high_risk.columns else pd.DataFrame()

        tenure_risk = risk_df.copy()
        tenure_risk["tenure_band"] = pd.cut(
            tenure_risk["tenure_months"].fillna(0),
            bins=[0, 12, 36, 60, 999],
            labels=["<1 yr", "1-3 yrs", "3-5 yrs", "5+ yrs"],
        )

        return {
            "risk_summary":      risk_summary,
            "high_risk_count":   len(high_risk),
            "high_risk_pct":     round(len(high_risk) / max(1, len(supply_df)) * 100, 1),
            "high_risk_by_dept": high_risk_by_dept,
            "risk_df":           risk_df,
            "avg_risk_score":    round(supply_df["flight_risk_score"].mean(), 3),
        }

    # ── Supply scenario planning ──────────────────────────────────────────
    def scenario_planning(
        self,
        supply_df: pd.DataFrame,
        forecast_yhat: List[float],
        scenarios: Optional[List[Dict]] = None,
    ) -> pd.DataFrame:
        """
        Model multiple hiring/attrition scenarios.
        scenarios: [{"name": "Optimistic", "attrition": 0.08, "hire_rate": 0.15}, ...]
        """
        if scenarios is None:
            scenarios = [
                {"name": "Conservative", "attrition": 0.18, "hire_rate": 0.08},
                {"name": "Base Case",    "attrition": 0.12, "hire_rate": 0.12},
                {"name": "Optimistic",   "attrition": 0.08, "hire_rate": 0.18},
            ]

        base_supply = len(supply_df)
        result_rows = []

        for i, demand in enumerate(forecast_yhat):
            row = {"Period": i + 1, "Demand": round(demand)}
            for sc in scenarios:
                attrition_loss = base_supply * (sc["attrition"] / 12)
                hires = base_supply * (sc["hire_rate"] / 12)
                net = max(0, base_supply - attrition_loss + hires)
                row[f"{sc['name']} Supply"] = round(net)
                row[f"{sc['name']} Gap"]    = round(demand - net)
            result_rows.append(row)

        return pd.DataFrame(result_rows)

    # ── Recommendations engine ────────────────────────────────────────────
    def generate_recommendations(
        self,
        gap_df: pd.DataFrame,
        skill_gap_df: Optional[pd.DataFrame] = None,
        flight_risk: Optional[Dict] = None,
    ) -> List[Dict[str, str]]:
        """AI-augmented recommendations based on gap analysis."""
        recs = []

        if gap_df is not None and not gap_df.empty:
            total_gap = gap_df["Gap"].sum()
            max_gap_period = gap_df.loc[gap_df["Gap"].idxmax(), "Period"] if "Gap" in gap_df.columns else "N/A"
            avg_gap_pct = gap_df["Gap %"].mean() if "Gap %" in gap_df.columns else 0

            if total_gap > 0:
                recs.append({
                    "priority": "🔴 Critical",
                    "category": "Talent Acquisition",
                    "action":   f"Initiate hiring pipeline immediately. Peak gap of {gap_df['Gap'].max():.0f} FTEs in period {max_gap_period}.",
                    "timeline": "0-30 days",
                })
            if avg_gap_pct > 15:
                recs.append({
                    "priority": "🔴 Critical",
                    "category": "Workforce Planning",
                    "action":   f"Average demand gap of {avg_gap_pct:.1f}% exceeds threshold. Escalate to CHRO.",
                    "timeline": "Immediate",
                })
            elif avg_gap_pct > 5:
                recs.append({
                    "priority": "🟡 Medium",
                    "category": "Workforce Planning",
                    "action":   f"Moderate gap of {avg_gap_pct:.1f}%. Review internal mobility and promotion pipeline.",
                    "timeline": "30-60 days",
                })

            surplus_periods = gap_df[gap_df["Gap"] < -5]
            if not surplus_periods.empty:
                recs.append({
                    "priority": "🟢 Opportunity",
                    "category": "Internal Mobility",
                    "action":   f"Supply surplus detected in {len(surplus_periods)} periods. Leverage for cross-training and redeployment.",
                    "timeline": "60-90 days",
                })

        if skill_gap_df is not None and not skill_gap_df.empty:
            critical_skills = skill_gap_df[skill_gap_df["Priority"] == "High"]
            if not critical_skills.empty:
                skills_str = ", ".join(critical_skills["Skill"].tolist()[:3])
                recs.append({
                    "priority": "🔴 Critical",
                    "category": "L&D / Upskilling",
                    "action":   f"Critical skill deficits: {skills_str}. Launch accelerated upskilling programs.",
                    "timeline": "30-60 days",
                })

        if flight_risk and flight_risk.get("high_risk_pct", 0) > 15:
            recs.append({
                "priority": "🟡 Medium",
                "category": "Retention",
                "action":   f"{flight_risk['high_risk_pct']}% workforce at high flight risk. Implement targeted retention interventions.",
                "timeline": "Immediate",
            })

        if not recs:
            recs.append({
                "priority": "🟢 Healthy",
                "category": "Status",
                "action":   "Supply and demand are well balanced. Continue monitoring monthly.",
                "timeline": "Ongoing",
            })

        return recs

    # ── Save supply plan ──────────────────────────────────────────────────
    def save_supply_plan(
        self,
        org_id: str,
        user_id: str,
        plan_name: str,
        forecast_id: str,
        gap_df: pd.DataFrame,
        recommendations: List[Dict],
    ) -> str:
        plan_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        row = {
            "plan_id":              plan_id,
            "org_id":               org_id,
            "forecast_id":          forecast_id,
            "created_by":           user_id,
            "plan_name":            plan_name,
            "plan_status":          "active",
            "gap_analysis_json":    gap_df.to_json(orient="records"),
            "recommendations_json": json.dumps(recommendations),
            "created_at":           now,
            "updated_at":           now,
        }
        try:
            self.bq.insert_rows(cfg.BQ_DATASET_FORECAST, "supply_plans", [row])
            logger.success(f"Supply plan saved: {plan_id}")
        except Exception as exc:
            logger.error(f"Failed to save supply plan: {exc}")
        return plan_id

    # ── Supply analytics ──────────────────────────────────────────────────
    def supply_analytics(self, supply_df: pd.DataFrame) -> Dict[str, Any]:
        """Compute workforce analytics KPIs."""
        if supply_df.empty:
            return {}

        analytics = {
            "total_headcount": len(supply_df),
            "avg_tenure_months": round(supply_df["tenure_months"].mean(), 1) if "tenure_months" in supply_df.columns else 0,
            "avg_performance": round(supply_df["performance_rating"].mean(), 2) if "performance_rating" in supply_df.columns else 0,
        }

        if "job_family" in supply_df.columns:
            analytics["by_job_family"] = supply_df["job_family"].value_counts().to_dict()
        if "department" in supply_df.columns:
            analytics["by_department"] = supply_df["department"].value_counts().to_dict()
        if "location" in supply_df.columns:
            analytics["by_location"] = supply_df["location"].value_counts().to_dict()
        if "employment_type" in supply_df.columns:
            analytics["by_employment_type"] = supply_df["employment_type"].value_counts().to_dict()
        if "job_level" in supply_df.columns:
            analytics["by_level"] = supply_df["job_level"].value_counts().to_dict()

        # Tenure distribution
        if "tenure_months" in supply_df.columns:
            bins = [0, 12, 36, 60, 120, 9999]
            labels = ["<1yr", "1-3yr", "3-5yr", "5-10yr", "10+yr"]
            analytics["tenure_distribution"] = pd.cut(
                supply_df["tenure_months"].fillna(0), bins=bins, labels=labels
            ).value_counts().to_dict()

        return analytics

    # ── Demo data ─────────────────────────────────────────────────────────
    @staticmethod
    def _demo_supply_data() -> pd.DataFrame:
        np.random.seed(42)
        n = 500
        job_families = ["Software Engineering", "Data Science", "Product Management",
                        "Sales", "Customer Success", "Finance", "HR", "Operations"]
        departments  = ["Technology", "Commercial", "G&A", "Operations"]
        locations    = ["New York", "London", "Singapore", "Bangalore", "Austin"]
        levels       = ["L3", "L4", "L5", "L6", "L7"]

        return pd.DataFrame({
            "employee_id":      [f"EMP{i:05d}" for i in range(n)],
            "full_name":        [f"Employee {i}" for i in range(n)],
            "job_family":       np.random.choice(job_families, n),
            "job_level":        np.random.choice(levels, n),
            "department":       np.random.choice(departments, n),
            "location":         np.random.choice(locations, n),
            "tenure_months":    np.random.exponential(36, n).astype(int).clip(1, 240),
            "employment_type":  np.random.choice(["Full-Time", "Part-Time", "Contract"], n, p=[0.85, 0.05, 0.10]),
            "status":           ["Active"] * n,
            "performance_rating": np.random.normal(3.5, 0.7, n).clip(1, 5).round(1),
            "flight_risk_score":  np.random.beta(2, 5, n).round(3),
            "salary_band":      np.random.choice(["B1", "B2", "B3", "B4", "B5"], n),
            "skills_json":      ['["Python", "SQL", "Machine Learning"]'] * n,
            "as_of_date":       [datetime.now().date()] * n,
            "ingested_at":      [datetime.now(timezone.utc).isoformat()] * n,
        })
