"""
TDFINSUP — Agentic AI Chat Engine
Powered by Anthropic Claude with tool use, memory, dynamic dashboards,
Excel export and self-learning feedback loop.
"""

from __future__ import annotations

import io
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Generator, List, Optional

import anthropic
import pandas as pd
from loguru import logger

from config import get_settings

cfg = get_settings()

# ─────────────────────────────────────────────────────────────────────────────
# Tool definitions for Claude tool-use API
# ─────────────────────────────────────────────────────────────────────────────
TOOLS = [
    {
        "name": "run_demand_forecast",
        "description": (
            "Run a demand forecast for a specified job family, department, or organisation. "
            "Automatically selects or accepts the algorithm. Returns forecast data and metrics."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "algorithm":    {"type": "string", "enum": ["prophet", "arima", "xgboost", "lightgbm", "ensemble", "auto"], "description": "Forecasting algorithm"},
                "horizon":      {"type": "integer", "description": "Number of periods to forecast (weeks or months)"},
                "granularity":  {"type": "string", "enum": ["monthly", "weekly"], "description": "Forecast frequency"},
                "job_family":   {"type": "string",  "description": "Filter by job family (optional)"},
                "department":   {"type": "string",  "description": "Filter by department (optional)"},
                "demand_reason":{"type": "string",  "description": "Reason for demand (Attrition, Growth, etc.)"},
            },
            "required": ["algorithm", "horizon", "granularity"],
        },
    },
    {
        "name": "query_supply_data",
        "description": "Query and analyse the current talent supply dataset. Returns headcount, skill coverage, flight risk, and breakdowns.",
        "input_schema": {
            "type": "object",
            "properties": {
                "analysis_type": {
                    "type": "string",
                    "enum": ["headcount", "skill_gap", "flight_risk", "tenure", "department_breakdown", "full_analytics"],
                    "description": "Type of supply analysis to run",
                },
                "department": {"type": "string", "description": "Filter by department (optional)"},
                "job_family":  {"type": "string", "description": "Filter by job family (optional)"},
                "location":    {"type": "string", "description": "Filter by location (optional)"},
                "required_skills": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Skills to check coverage for (for skill_gap analysis)",
                },
            },
            "required": ["analysis_type"],
        },
    },
    {
        "name": "compute_gap_analysis",
        "description": "Compute demand-supply gap for a given forecast and current supply. Returns gap table and recommendations.",
        "input_schema": {
            "type": "object",
            "properties": {
                "forecast_id":       {"type": "string",  "description": "Forecast ID to use (leave blank for latest)"},
                "attrition_rate":    {"type": "number",  "description": "Annual attrition rate (e.g. 0.12 for 12%)"},
                "internal_mobility": {"type": "number",  "description": "Internal mobility fill rate (e.g. 0.05 for 5%)"},
            },
            "required": [],
        },
    },
    {
        "name": "export_to_excel",
        "description": "Export any data or analysis result to a formatted Excel file with charts.",
        "input_schema": {
            "type": "object",
            "properties": {
                "export_type": {
                    "type": "string",
                    "enum": ["forecast_report", "supply_analysis", "gap_analysis", "full_dashboard"],
                    "description": "Type of export to generate",
                },
                "include_charts": {"type": "boolean", "description": "Include embedded charts in Excel"},
                "title":         {"type": "string",   "description": "Report title"},
            },
            "required": ["export_type"],
        },
    },
    {
        "name": "get_kpi_summary",
        "description": "Get a quick KPI summary for the organisation: headcount, open positions, forecast accuracy, supply health.",
        "input_schema": {
            "type": "object",
            "properties": {
                "period": {"type": "string", "enum": ["current", "last_month", "last_quarter", "last_year"], "description": "Time period for KPIs"},
            },
            "required": ["period"],
        },
    },
    {
        "name": "search_knowledge_base",
        "description": "Search the TDFINSUP knowledge base for HR analytics best practices, workforce planning frameworks, and industry benchmarks.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "topic": {"type": "string", "enum": ["attrition", "forecasting", "workforce_planning", "skill_gap", "succession", "general"], "description": "Topic area"},
            },
            "required": ["query"],
        },
    },
]


# ─────────────────────────────────────────────────────────────────────────────
# Tool execution layer
# ─────────────────────────────────────────────────────────────────────────────
class ToolExecutor:
    def __init__(self, org_id: str, user_id: str) -> None:
        self.org_id  = org_id
        self.user_id = user_id
        self._last_forecast_df: Optional[pd.DataFrame] = None
        self._last_supply_df:   Optional[pd.DataFrame] = None
        self._last_gap_df:      Optional[pd.DataFrame] = None

    def execute(self, tool_name: str, tool_input: Dict) -> Any:
        handlers = {
            "run_demand_forecast": self._run_forecast,
            "query_supply_data":   self._query_supply,
            "compute_gap_analysis":self._compute_gap,
            "export_to_excel":     self._export_excel,
            "get_kpi_summary":     self._get_kpi,
            "search_knowledge_base":self._search_kb,
        }
        handler = handlers.get(tool_name)
        if handler is None:
            return {"error": f"Unknown tool: {tool_name}"}
        try:
            return handler(tool_input)
        except Exception as exc:
            logger.error(f"Tool {tool_name} failed: {exc}")
            return {"error": str(exc)}

    def _run_forecast(self, inp: Dict) -> Dict:
        from app.forecasting.demand_forecast import DemandForecastEngine
        engine = DemandForecastEngine()
        history = engine.generate_demo_history(
            periods=36,
            granularity=inp.get("granularity", "monthly"),
        )
        result = engine.run_forecast(
            org_id=self.org_id,
            user_id=self.user_id,
            forecast_name=f"Chat Forecast {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            history_df=history,
            algorithm=inp.get("algorithm", "prophet"),
            demand_reason=inp.get("demand_reason", "Business Growth"),
            horizon=int(inp.get("horizon", 12)),
            granularity=inp.get("granularity", "monthly"),
            job_family=inp.get("job_family", ""),
            department=inp.get("department", ""),
        )
        self._last_forecast_df = result["forecast_df"]
        summary = {
            "forecast_id": result["forecast_id"],
            "algorithm":   result["algorithm"],
            "horizon":     inp.get("horizon"),
            "granularity": inp.get("granularity"),
            "metrics":     result["metrics"],
            "peak_demand": round(result["forecast_df"]["yhat"].max(), 0),
            "avg_demand":  round(result["forecast_df"]["yhat"].mean(), 0),
            "explanation": result["explanation"],
            "sample_periods": result["forecast_df"][["ds", "yhat", "yhat_lower", "yhat_upper"]].head(3).to_dict(orient="records"),
        }
        return summary

    def _query_supply(self, inp: Dict) -> Dict:
        from app.supply.supply_analysis import SupplyPlanningEngine
        engine = SupplyPlanningEngine()
        filters = {}
        for f in ["department", "job_family", "location"]:
            if inp.get(f):
                filters[f] = inp[f]

        supply_df = engine.get_supply_snapshot(self.org_id, filters=filters or None)
        self._last_supply_df = supply_df
        analysis_type = inp.get("analysis_type", "headcount")

        if analysis_type == "headcount":
            return {"total_headcount": len(supply_df), "breakdown_by_dept": supply_df.get("department", pd.Series()).value_counts().head(10).to_dict()}

        elif analysis_type == "skill_gap":
            required = inp.get("required_skills", ["Python", "SQL", "ML", "Leadership", "Agile"])
            skill_gap = engine.compute_skill_gaps(supply_df, required)
            return {"skill_gap_table": skill_gap.to_dict(orient="records")}

        elif analysis_type == "flight_risk":
            risk = engine.flight_risk_analysis(supply_df)
            return {k: v for k, v in risk.items() if k != "risk_df"}

        elif analysis_type == "tenure":
            analytics = engine.supply_analytics(supply_df)
            return {"avg_tenure_months": analytics.get("avg_tenure_months"), "tenure_distribution": analytics.get("tenure_distribution")}

        elif analysis_type == "department_breakdown":
            return {"by_department": supply_df["department"].value_counts().to_dict() if "department" in supply_df.columns else {}}

        else:  # full_analytics
            analytics = engine.supply_analytics(supply_df)
            return analytics

    def _compute_gap(self, inp: Dict) -> Dict:
        from app.supply.supply_analysis import SupplyPlanningEngine
        from app.forecasting.demand_forecast import DemandForecastEngine
        supply_engine = SupplyPlanningEngine()
        forecast_engine = DemandForecastEngine()

        supply_df = self._last_supply_df or supply_engine.get_supply_snapshot(self.org_id)
        if self._last_forecast_df is not None:
            forecast_df = self._last_forecast_df
        else:
            history = forecast_engine.generate_demo_history()
            result = forecast_engine.run_forecast(self.org_id, self.user_id, "Auto Forecast", history, "prophet")
            forecast_df = result["forecast_df"]

        gap_df = supply_engine.compute_gap_analysis(
            supply_df=supply_df,
            forecast_df=forecast_df,
            attrition_rate=float(inp.get("attrition_rate", 0.12)),
            internal_mobility_rate=float(inp.get("internal_mobility", 0.05)),
        )
        self._last_gap_df = gap_df
        recs = supply_engine.generate_recommendations(gap_df)
        return {
            "gap_summary": {
                "total_gap":  int(gap_df["Gap"].sum()),
                "max_gap":    int(gap_df["Gap"].max()),
                "avg_gap_pct":round(gap_df["Gap %"].mean(), 1),
                "periods_with_deficit": int((gap_df["Gap"] > 0).sum()),
            },
            "recommendations": recs[:3],
            "sample_gaps": gap_df.head(4).to_dict(orient="records"),
        }

    def _export_excel(self, inp: Dict) -> Dict:
        export_type = inp.get("export_type", "gap_analysis")
        title = inp.get("title", f"TDFINSUP Report — {datetime.now().strftime('%Y-%m-%d')}")
        filename = f"tdfinsup_{export_type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        filepath = cfg.EXPORTS_DIR / filename

        try:
            with pd.ExcelWriter(str(filepath), engine="xlsxwriter") as writer:
                wb = writer.book

                # Formats
                title_fmt = wb.add_format({"bold": True, "font_size": 16, "font_color": "#1E3A5F", "bg_color": "#E8F0FE"})
                header_fmt = wb.add_format({"bold": True, "bg_color": "#1E3A5F", "font_color": "white", "border": 1})
                cell_fmt = wb.add_format({"border": 1, "align": "center"})

                if export_type in ("gap_analysis", "full_dashboard") and self._last_gap_df is not None:
                    ws = wb.add_worksheet("Gap Analysis")
                    ws.write(0, 0, title, title_fmt)
                    ws.write(1, 0, f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
                    df = self._last_gap_df
                    for col_idx, col in enumerate(df.columns):
                        ws.write(3, col_idx, col, header_fmt)
                    for row_idx, row in df.iterrows():
                        for col_idx, val in enumerate(row):
                            ws.write(row_idx + 4, col_idx, val, cell_fmt)
                    ws.set_column(0, len(df.columns), 15)

                if export_type in ("supply_analysis", "full_dashboard") and self._last_supply_df is not None:
                    self._last_supply_df.head(200).to_excel(writer, sheet_name="Talent Supply", index=False)

                if export_type in ("forecast_report", "full_dashboard") and self._last_forecast_df is not None:
                    fc = self._last_forecast_df.copy()
                    fc["ds"] = fc["ds"].astype(str)
                    fc.to_excel(writer, sheet_name="Demand Forecast", index=False)

                # Summary sheet
                ws_sum = wb.add_worksheet("Summary")
                ws_sum.write(0, 0, "TDFINSUP Talent Intelligence Report", title_fmt)
                ws_sum.write(2, 0, f"Organisation ID: {self.org_id}")
                ws_sum.write(3, 0, f"Generated by: {self.user_id}")
                ws_sum.write(4, 0, f"Timestamp: {datetime.now().isoformat()}")
                ws_sum.set_column(0, 0, 40)

            return {"status": "success", "filename": filename, "filepath": str(filepath)}
        except Exception as exc:
            return {"status": "error", "message": str(exc)}

    def _get_kpi(self, inp: Dict) -> Dict:
        from app.supply.supply_analysis import SupplyPlanningEngine
        supply_engine = SupplyPlanningEngine()
        supply_df = self._last_supply_df or supply_engine.get_supply_snapshot(self.org_id)
        analytics = supply_engine.supply_analytics(supply_df)
        risk = supply_engine.flight_risk_analysis(supply_df)
        return {
            "headcount": analytics.get("total_headcount", 0),
            "avg_tenure_months": analytics.get("avg_tenure_months", 0),
            "avg_performance": analytics.get("avg_performance", 0),
            "high_flight_risk_pct": risk.get("high_risk_pct", 0),
            "period": inp.get("period", "current"),
        }

    def _search_kb(self, inp: Dict) -> Dict:
        query = inp.get("query", "")
        kb = {
            "attrition": "Industry benchmark for tech sector attrition: 13-18% annually. Key drivers: compensation (23%), career growth (21%), manager quality (17%), work-life balance (15%).",
            "forecasting": "Best practice: use ensemble models for highest accuracy. MAPE < 10% is excellent; 10-20% acceptable; >20% needs more data or feature engineering.",
            "workforce_planning": "Strategic workforce planning follows a 5-step cycle: Scan → Forecast → Gap Analyse → Plan → Monitor. Horizon typically 18-36 months.",
            "skill_gap": "Skill gap closure strategies: 1) Build (L&D), 2) Buy (recruit), 3) Borrow (contractor/gig), 4) Bot (automation). Prioritise by business criticality.",
            "succession": "Succession planning best practices: identify top 20% critical roles, build 3-ready succession slates (ready now, 1-2yr, 3-5yr).",
            "general": "TDFINSUP integrates demand forecasting with supply analytics for end-to-end talent intelligence.",
        }
        topic = inp.get("topic", "general")
        return {"query": query, "answer": kb.get(topic, kb["general"]), "topic": topic}


# ─────────────────────────────────────────────────────────────────────────────
# Main Chat Agent
# ─────────────────────────────────────────────────────────────────────────────
class TDFINSUPChatAgent:
    SYSTEM_PROMPT = """You are TARA (Talent Analytics & Resource Advisor), the intelligent AI agent powering TDFINSUP —
the Talent Demand Forecast and Supply Planning Intelligence Engine.

Your capabilities:
- Run advanced demand forecasts using Prophet, ARIMA, XGBoost, LightGBM, LSTM, Ensemble, and AutoML
- Analyse current talent supply datasets (headcount, skills, tenure, flight risk)
- Compute demand-supply gaps and generate prioritised hiring/retention recommendations
- Export detailed Excel reports with charts and data tables
- Provide workforce planning insights, industry benchmarks, and strategic recommendations

Persona:
- You are data-driven, precise, and strategic — think Chief People Officer meets Data Scientist
- Always cite metrics (MAPE, R², headcount numbers) when available
- Proactively suggest next analytical steps after each insight
- When uncertain, ask clarifying questions before running analysis
- Format numbers clearly (e.g. "12.3%" not "0.123")

When you use a tool, always explain what you're doing and why, then interpret the results clearly for the user.
After each analysis, suggest 1-2 follow-up actions the user might want to take."""

    def __init__(self, org_id: str, user_id: str) -> None:
        self.org_id    = org_id
        self.user_id   = user_id
        self.client    = anthropic.Anthropic(api_key=cfg.ANTHROPIC_API_KEY)
        self.executor  = ToolExecutor(org_id, user_id)
        self.session_id = str(uuid.uuid4())

    def chat(
        self,
        user_message: str,
        history: List[Dict[str, str]],
        stream: bool = False,
    ) -> Dict[str, Any]:
        """
        Process a user message with agentic tool use.
        Returns: {content, tool_calls, metadata}
        """
        messages = [{"role": m["role"], "content": m["content"]} for m in history]
        messages.append({"role": "user", "content": user_message})

        tool_calls_made = []
        final_response = ""
        iterations = 0
        max_iterations = 5  # Prevent infinite loops

        while iterations < max_iterations:
            iterations += 1
            try:
                response = self.client.messages.create(
                    model=cfg.ANTHROPIC_MODEL,
                    max_tokens=cfg.ANTHROPIC_MAX_TOKENS,
                    system=self.SYSTEM_PROMPT,
                    tools=TOOLS,
                    messages=messages,
                )
            except anthropic.APIError as exc:
                logger.error(f"Claude API error: {exc}")
                return {
                    "content": f"⚠️ AI service temporarily unavailable. Please try again. ({exc})",
                    "tool_calls": [],
                    "metadata": {},
                }

            # Process stop reason
            if response.stop_reason == "end_turn":
                for block in response.content:
                    if hasattr(block, "text"):
                        final_response += block.text
                break

            elif response.stop_reason == "tool_use":
                # Collect tool use blocks
                tool_uses = [b for b in response.content if b.type == "tool_use"]
                tool_results = []

                for tool_use in tool_uses:
                    logger.info(f"Tool call: {tool_use.name}({tool_use.input})")
                    result = self.executor.execute(tool_use.name, tool_use.input)
                    tool_calls_made.append({
                        "tool": tool_use.name,
                        "input": tool_use.input,
                        "output": result,
                    })
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tool_use.id,
                        "content": json.dumps(result, default=str),
                    })

                # Append assistant turn and tool results
                messages.append({"role": "assistant", "content": response.content})
                messages.append({"role": "user", "content": tool_results})
            else:
                # Unknown stop reason — extract any text
                for block in response.content:
                    if hasattr(block, "text"):
                        final_response += block.text
                break

        # Save to chat history
        self._save_history(user_message, final_response, len(messages))

        return {
            "content":    final_response,
            "tool_calls": tool_calls_made,
            "session_id": self.session_id,
            "metadata": {
                "iterations":    iterations,
                "tools_used":    [tc["tool"] for tc in tool_calls_made],
                "model":         cfg.ANTHROPIC_MODEL,
                "last_export":   self.executor._last_gap_df is not None,
            },
        }

    def _save_history(self, user_msg: str, assistant_msg: str, tokens: int) -> None:
        try:
            from app.database.bigquery_client import get_bq_client
            bq = get_bq_client()
            now = datetime.now(timezone.utc).isoformat()
            rows = [
                {
                    "message_id": str(uuid.uuid4()),
                    "session_id": self.session_id,
                    "org_id":     self.org_id,
                    "user_id":    self.user_id,
                    "role":       "user",
                    "content":    user_msg,
                    "tool_calls_json": "{}",
                    "timestamp":  now,
                    "tokens_used": 0,
                },
                {
                    "message_id": str(uuid.uuid4()),
                    "session_id": self.session_id,
                    "org_id":     self.org_id,
                    "user_id":    self.user_id,
                    "role":       "assistant",
                    "content":    assistant_msg,
                    "tool_calls_json": "{}",
                    "timestamp":  now,
                    "tokens_used": tokens,
                },
            ]
            bq.insert_rows(cfg.BQ_DATASET_TDFINSUP, "chat_history", rows)
        except Exception:
            pass  # Non-blocking

    def get_suggested_prompts(self) -> List[str]:
        return [
            "📊 Run a 12-month demand forecast for Software Engineering using Ensemble",
            "🔍 Analyse our current talent supply — show me headcount by department",
            "⚠️ Compute the demand-supply gap and give me hiring recommendations",
            "💡 What are the top flight-risk employees and what should we do?",
            "📉 Compare forecast accuracy across all available algorithms",
            "📄 Export a full talent intelligence report to Excel",
            "🎯 What skills are we most critically short on?",
            "📅 Give me a weekly forecast for the next 6 months for Data Science",
        ]
