"""
TDFINSUP — Forecasting Algorithm Library
Supports: Prophet, ARIMA, SARIMA, XGBoost, LightGBM, LSTM, Ensemble, AutoML.
All algorithms return a unified ForecastResult dataclass.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from loguru import logger

warnings.filterwarnings("ignore")


# ─────────────────────────────────────────────────────────────────────────────
# Unified result object
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class ForecastResult:
    algorithm: str
    forecast_df: pd.DataFrame          # columns: ds, yhat, yhat_lower, yhat_upper
    metrics: Dict[str, float]          # mape, rmse, r2, mae
    model_params: Dict[str, Any]
    feature_importance: Optional[pd.DataFrame] = None
    explanation: str = ""
    training_history: Optional[pd.DataFrame] = None


# ─────────────────────────────────────────────────────────────────────────────
# Metric helpers
# ─────────────────────────────────────────────────────────────────────────────
def _mape(actual: np.ndarray, predicted: np.ndarray) -> float:
    mask = actual != 0
    if mask.sum() == 0:
        return 0.0
    return float(np.mean(np.abs((actual[mask] - predicted[mask]) / actual[mask])) * 100)


def _rmse(actual: np.ndarray, predicted: np.ndarray) -> float:
    return float(np.sqrt(np.mean((actual - predicted) ** 2)))


def _r2(actual: np.ndarray, predicted: np.ndarray) -> float:
    ss_res = np.sum((actual - predicted) ** 2)
    ss_tot = np.sum((actual - np.mean(actual)) ** 2)
    return float(1 - ss_res / ss_tot) if ss_tot != 0 else 0.0


def _mae(actual: np.ndarray, predicted: np.ndarray) -> float:
    return float(np.mean(np.abs(actual - predicted)))


def compute_metrics(actual: np.ndarray, predicted: np.ndarray) -> Dict[str, float]:
    return {
        "mape": round(_mape(actual, predicted), 4),
        "rmse": round(_rmse(actual, predicted), 4),
        "r2":   round(_r2(actual, predicted), 4),
        "mae":  round(_mae(actual, predicted), 4),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Helper: add confidence intervals to simple forecasts
# ─────────────────────────────────────────────────────────────────────────────
def _add_ci(df: pd.DataFrame, pct: float = 0.15) -> pd.DataFrame:
    df = df.copy()
    df["yhat_lower"] = (df["yhat"] * (1 - pct)).clip(lower=0)
    df["yhat_upper"] = df["yhat"] * (1 + pct)
    return df


# ─────────────────────────────────────────────────────────────────────────────
# 1. Facebook Prophet
# ─────────────────────────────────────────────────────────────────────────────
class ProphetForecaster:
    name = "prophet"

    def fit_predict(
        self,
        history: pd.DataFrame,         # must have ds (datetime), y (numeric)
        horizon: int = 12,
        granularity: str = "monthly",  # monthly | weekly
        country_holidays: str = "US",
        extra_regressors: Optional[List[str]] = None,
    ) -> ForecastResult:
        try:
            from prophet import Prophet
        except ImportError:
            raise RuntimeError("prophet not installed. Run: pip install prophet")

        freq = "MS" if granularity == "monthly" else "W"
        model = Prophet(
            yearly_seasonality=True,
            weekly_seasonality=(granularity == "weekly"),
            daily_seasonality=False,
            interval_width=0.80,
        )
        try:
            model.add_country_holidays(country_name=country_holidays)
        except Exception:
            pass
        if extra_regressors:
            for reg in extra_regressors:
                if reg in history.columns:
                    model.add_regressor(reg)

        model.fit(history)
        future = model.make_future_dataframe(periods=horizon, freq=freq)
        if extra_regressors:
            for reg in extra_regressors:
                if reg in history.columns:
                    future[reg] = history[reg].iloc[-1]

        forecast = model.predict(future)
        forecast_df = forecast[["ds", "yhat", "yhat_lower", "yhat_upper"]].copy()
        forecast_df["yhat"] = forecast_df["yhat"].clip(lower=0)

        # In-sample metrics
        in_sample = forecast_df[forecast_df["ds"].isin(history["ds"])]
        merged = history.merge(in_sample[["ds", "yhat"]], on="ds", how="inner")
        metrics = compute_metrics(merged["y"].values, merged["yhat"].values) if len(merged) > 0 else {}

        return ForecastResult(
            algorithm="prophet",
            forecast_df=forecast_df.tail(horizon).reset_index(drop=True),
            metrics=metrics,
            model_params={
                "horizon": horizon, "granularity": granularity,
                "holidays": country_holidays, "regressors": extra_regressors or [],
            },
            explanation=(
                "Prophet decomposes the time-series into trend, seasonality (yearly/weekly) "
                "and holiday effects. 80% prediction intervals shown."
            ),
        )


# ─────────────────────────────────────────────────────────────────────────────
# 2. ARIMA
# ─────────────────────────────────────────────────────────────────────────────
class ARIMAForecaster:
    name = "arima"

    def fit_predict(
        self,
        history: pd.DataFrame,
        horizon: int = 12,
        order: Tuple[int, int, int] = (2, 1, 2),
        granularity: str = "monthly",
    ) -> ForecastResult:
        try:
            from statsmodels.tsa.arima.model import ARIMA
        except ImportError:
            raise RuntimeError("statsmodels not installed.")

        y = history["y"].values
        model = ARIMA(y, order=order)
        fit = model.fit()
        forecast = fit.get_forecast(steps=horizon)
        mean = forecast.predicted_mean
        ci = forecast.conf_int(alpha=0.20)

        future_dates = pd.date_range(
            start=pd.to_datetime(history["ds"].iloc[-1]) + pd.DateOffset(months=1 if granularity == "monthly" else 0, weeks=1 if granularity == "weekly" else 0),
            periods=horizon,
            freq="MS" if granularity == "monthly" else "W",
        )
        forecast_df = pd.DataFrame({
            "ds": future_dates,
            "yhat": np.clip(mean, 0, None),
            "yhat_lower": np.clip(ci.iloc[:, 0].values, 0, None),
            "yhat_upper": ci.iloc[:, 1].values,
        })

        # In-sample residuals
        in_sample_pred = fit.fittedvalues
        metrics = compute_metrics(y[len(y)-len(in_sample_pred):], in_sample_pred)

        return ForecastResult(
            algorithm="arima",
            forecast_df=forecast_df,
            metrics=metrics,
            model_params={"order": list(order), "horizon": horizon, "aic": round(fit.aic, 2)},
            explanation=f"ARIMA{order} fitted using MLE. AIC: {fit.aic:.2f}.",
        )


# ─────────────────────────────────────────────────────────────────────────────
# 3. SARIMA
# ─────────────────────────────────────────────────────────────────────────────
class SARIMAForecaster:
    name = "sarima"

    def fit_predict(
        self,
        history: pd.DataFrame,
        horizon: int = 12,
        order: Tuple = (1, 1, 1),
        seasonal_order: Tuple = (1, 1, 1, 12),
        granularity: str = "monthly",
    ) -> ForecastResult:
        try:
            from statsmodels.tsa.statespace.sarimax import SARIMAX
        except ImportError:
            raise RuntimeError("statsmodels not installed.")

        y = history["y"].values
        model = SARIMAX(y, order=order, seasonal_order=seasonal_order,
                        enforce_stationarity=False, enforce_invertibility=False)
        fit = model.fit(disp=False)
        forecast = fit.get_forecast(steps=horizon)
        mean = forecast.predicted_mean
        ci = forecast.conf_int(alpha=0.20)

        future_dates = pd.date_range(
            start=pd.to_datetime(history["ds"].iloc[-1]),
            periods=horizon + 1,
            freq="MS" if granularity == "monthly" else "W",
        )[1:]

        forecast_df = pd.DataFrame({
            "ds": future_dates,
            "yhat": np.clip(mean, 0, None),
            "yhat_lower": np.clip(ci.iloc[:, 0].values, 0, None),
            "yhat_upper": ci.iloc[:, 1].values,
        })
        metrics = compute_metrics(y[-min(len(y), 12):], fit.fittedvalues[-min(len(y), 12):])

        return ForecastResult(
            algorithm="sarima",
            forecast_df=forecast_df,
            metrics=metrics,
            model_params={"order": list(order), "seasonal_order": list(seasonal_order), "aic": round(fit.aic, 2)},
            explanation=f"SARIMA{order}x{seasonal_order} — captures both trend and seasonal patterns. AIC: {fit.aic:.2f}.",
        )


# ─────────────────────────────────────────────────────────────────────────────
# 4. XGBoost
# ─────────────────────────────────────────────────────────────────────────────
class XGBoostForecaster:
    name = "xgboost"

    @staticmethod
    def _create_features(df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df["ds"] = pd.to_datetime(df["ds"])
        df["month"]   = df["ds"].dt.month
        df["quarter"] = df["ds"].dt.quarter
        df["year"]    = df["ds"].dt.year
        df["dayofyear"]= df["ds"].dt.dayofyear
        df["weekofyear"]= df["ds"].dt.isocalendar().week.astype(int)
        # Lag features
        for lag in [1, 2, 3, 6, 12]:
            df[f"lag_{lag}"] = df["y"].shift(lag)
        # Rolling stats
        for window in [3, 6]:
            df[f"rolling_mean_{window}"] = df["y"].rolling(window).mean()
            df[f"rolling_std_{window}"]  = df["y"].rolling(window).std()
        return df

    def fit_predict(
        self,
        history: pd.DataFrame,
        horizon: int = 12,
        granularity: str = "monthly",
        n_estimators: int = 500,
        learning_rate: float = 0.05,
        max_depth: int = 6,
    ) -> ForecastResult:
        try:
            import xgboost as xgb
        except ImportError:
            raise RuntimeError("xgboost not installed.")

        df = self._create_features(history)
        feature_cols = [c for c in df.columns if c not in ["ds", "y"]]
        df = df.dropna()
        X, y_arr = df[feature_cols].values, df["y"].values

        model = xgb.XGBRegressor(
            n_estimators=n_estimators,
            learning_rate=learning_rate,
            max_depth=max_depth,
            subsample=0.8,
            colsample_bytree=0.8,
            objective="reg:squarederror",
            random_state=42,
            verbosity=0,
        )
        model.fit(X, y_arr)

        # Recursive forecast
        last_row = df.iloc[-1].copy()
        preds, dates = [], []
        freq = "MS" if granularity == "monthly" else "W"
        last_date = pd.to_datetime(history["ds"].iloc[-1])

        for i in range(horizon):
            next_date = last_date + pd.DateOffset(months=i + 1) if granularity == "monthly" \
                        else last_date + pd.DateOffset(weeks=i + 1)
            row = {
                "month": next_date.month, "quarter": next_date.quarter,
                "year": next_date.year,   "dayofyear": next_date.dayofyear,
                "weekofyear": next_date.isocalendar()[1],
            }
            for lag in [1, 2, 3, 6, 12]:
                if len(preds) >= lag:
                    row[f"lag_{lag}"] = preds[-lag]
                else:
                    idx = -(lag - len(preds))
                    row[f"lag_{lag}"] = history["y"].iloc[idx] if idx < 0 else history["y"].iloc[-1]
            recent = preds[-3:] if len(preds) >= 3 else history["y"].values[-3+len(preds):].tolist() + preds
            row["rolling_mean_3"] = np.mean(recent) if recent else 0
            row["rolling_std_3"]  = np.std(recent) if recent else 0
            recent6 = preds[-6:] if len(preds) >= 6 else history["y"].values[-6+len(preds):].tolist() + preds
            row["rolling_mean_6"] = np.mean(recent6) if recent6 else 0
            row["rolling_std_6"]  = np.std(recent6) if recent6 else 0

            feat_vec = np.array([row.get(c, 0) for c in feature_cols]).reshape(1, -1)
            pred = max(0, float(model.predict(feat_vec)[0]))
            preds.append(pred)
            dates.append(next_date)

        forecast_df = _add_ci(pd.DataFrame({"ds": dates, "yhat": preds}))
        metrics = compute_metrics(y_arr, model.predict(X))

        # Feature importance
        fi = pd.DataFrame({
            "feature": feature_cols,
            "importance": model.feature_importances_,
        }).sort_values("importance", ascending=False)

        return ForecastResult(
            algorithm="xgboost",
            forecast_df=forecast_df,
            metrics=metrics,
            model_params={"n_estimators": n_estimators, "learning_rate": learning_rate, "max_depth": max_depth},
            feature_importance=fi,
            explanation="XGBoost gradient boosted trees with lag and rolling features for recursive multi-step forecasting.",
        )


# ─────────────────────────────────────────────────────────────────────────────
# 5. LightGBM
# ─────────────────────────────────────────────────────────────────────────────
class LightGBMForecaster:
    name = "lightgbm"

    def fit_predict(
        self,
        history: pd.DataFrame,
        horizon: int = 12,
        granularity: str = "monthly",
        n_estimators: int = 500,
        num_leaves: int = 31,
        learning_rate: float = 0.05,
    ) -> ForecastResult:
        try:
            import lightgbm as lgb
        except ImportError:
            raise RuntimeError("lightgbm not installed.")

        # Reuse XGBoost feature engineering
        xgb_feat = XGBoostForecaster()
        df = xgb_feat._create_features(history).dropna()
        feature_cols = [c for c in df.columns if c not in ["ds", "y"]]
        X, y_arr = df[feature_cols].values, df["y"].values

        model = lgb.LGBMRegressor(
            n_estimators=n_estimators, num_leaves=num_leaves,
            learning_rate=learning_rate, subsample=0.8,
            colsample_bytree=0.8, random_state=42, verbose=-1,
        )
        model.fit(X, y_arr)

        # Recursive forecast (same logic as XGBoost)
        preds, dates = [], []
        last_date = pd.to_datetime(history["ds"].iloc[-1])
        for i in range(horizon):
            next_date = last_date + pd.DateOffset(months=i + 1) if granularity == "monthly" \
                        else last_date + pd.DateOffset(weeks=i + 1)
            row = {
                "month": next_date.month, "quarter": next_date.quarter,
                "year": next_date.year, "dayofyear": next_date.dayofyear,
                "weekofyear": next_date.isocalendar()[1],
            }
            for lag in [1, 2, 3, 6, 12]:
                row[f"lag_{lag}"] = preds[-lag] if len(preds) >= lag else float(history["y"].iloc[-1])
            recent = preds[-3:] if len(preds) >= 3 else history["y"].values.tolist()[-3:]
            row["rolling_mean_3"] = np.mean(recent); row["rolling_std_3"] = np.std(recent)
            recent6 = preds[-6:] if len(preds) >= 6 else history["y"].values.tolist()[-6:]
            row["rolling_mean_6"] = np.mean(recent6); row["rolling_std_6"] = np.std(recent6)
            feat_vec = np.array([row.get(c, 0) for c in feature_cols]).reshape(1, -1)
            pred = max(0, float(model.predict(feat_vec)[0]))
            preds.append(pred); dates.append(next_date)

        forecast_df = _add_ci(pd.DataFrame({"ds": dates, "yhat": preds}))
        metrics = compute_metrics(y_arr, model.predict(X))
        fi = pd.DataFrame({"feature": feature_cols, "importance": model.feature_importances_}).sort_values("importance", ascending=False)

        return ForecastResult(
            algorithm="lightgbm",
            forecast_df=forecast_df,
            metrics=metrics,
            model_params={"n_estimators": n_estimators, "num_leaves": num_leaves, "lr": learning_rate},
            feature_importance=fi,
            explanation="LightGBM — fast gradient boosting optimised for tabular time-series features.",
        )


# ─────────────────────────────────────────────────────────────────────────────
# 6. LSTM
# ─────────────────────────────────────────────────────────────────────────────
class LSTMForecaster:
    name = "lstm"

    def fit_predict(
        self,
        history: pd.DataFrame,
        horizon: int = 12,
        look_back: int = 12,
        epochs: int = 100,
        granularity: str = "monthly",
    ) -> ForecastResult:
        try:
            import tensorflow as tf
            from tensorflow import keras
        except ImportError:
            raise RuntimeError("tensorflow not installed.")

        from sklearn.preprocessing import MinMaxScaler

        scaler = MinMaxScaler()
        y_scaled = scaler.fit_transform(history[["y"]].values)

        # Create sequences
        def make_sequences(data, lb):
            X_lst, y_lst = [], []
            for i in range(lb, len(data)):
                X_lst.append(data[i - lb:i, 0])
                y_lst.append(data[i, 0])
            return np.array(X_lst), np.array(y_lst)

        if len(y_scaled) <= look_back:
            look_back = max(2, len(y_scaled) // 2)

        X_seq, y_seq = make_sequences(y_scaled, look_back)
        X_seq = X_seq.reshape((X_seq.shape[0], X_seq.shape[1], 1))

        model = keras.Sequential([
            keras.layers.LSTM(64, return_sequences=True, input_shape=(look_back, 1)),
            keras.layers.Dropout(0.2),
            keras.layers.LSTM(32, return_sequences=False),
            keras.layers.Dropout(0.2),
            keras.layers.Dense(16, activation="relu"),
            keras.layers.Dense(1),
        ])
        model.compile(optimizer="adam", loss="mse")
        history_fit = model.fit(X_seq, y_seq, epochs=epochs, batch_size=16, verbose=0, validation_split=0.1)

        # Recursive forecast
        last_seq = y_scaled[-look_back:].reshape(1, look_back, 1)
        preds_scaled = []
        for _ in range(horizon):
            pred = model.predict(last_seq, verbose=0)[0, 0]
            preds_scaled.append(pred)
            last_seq = np.roll(last_seq, -1, axis=1)
            last_seq[0, -1, 0] = pred

        preds = scaler.inverse_transform(np.array(preds_scaled).reshape(-1, 1)).flatten()
        preds = np.clip(preds, 0, None)

        last_date = pd.to_datetime(history["ds"].iloc[-1])
        dates = [last_date + pd.DateOffset(months=i + 1 if granularity == "monthly" else 0,
                                           weeks=i + 1 if granularity == "weekly" else 0)
                 for i in range(horizon)]

        forecast_df = _add_ci(pd.DataFrame({"ds": dates, "yhat": preds}), pct=0.12)

        # In-sample metrics
        in_sample = scaler.inverse_transform(model.predict(X_seq, verbose=0).reshape(-1, 1)).flatten()
        actual = scaler.inverse_transform(y_seq.reshape(-1, 1)).flatten()
        metrics = compute_metrics(actual, in_sample)

        train_hist = pd.DataFrame({
            "epoch": list(range(1, len(history_fit.history["loss"]) + 1)),
            "loss": history_fit.history["loss"],
            "val_loss": history_fit.history.get("val_loss", [None] * epochs),
        })

        return ForecastResult(
            algorithm="lstm",
            forecast_df=forecast_df,
            metrics=metrics,
            model_params={"look_back": look_back, "epochs": epochs, "layers": "LSTM64->LSTM32->Dense16->Dense1"},
            training_history=train_hist,
            explanation=f"LSTM neural network with look-back window of {look_back} periods. Trained for {epochs} epochs.",
        )


# ─────────────────────────────────────────────────────────────────────────────
# 7. Ensemble
# ─────────────────────────────────────────────────────────────────────────────
class EnsembleForecaster:
    name = "ensemble"

    def fit_predict(
        self,
        history: pd.DataFrame,
        horizon: int = 12,
        granularity: str = "monthly",
        algorithms: Optional[List[str]] = None,
    ) -> ForecastResult:
        if algorithms is None:
            algorithms = ["prophet", "arima", "xgboost"]

        results: Dict[str, ForecastResult] = {}
        algo_map = {
            "prophet": ProphetForecaster(),
            "arima":   ARIMAForecaster(),
            "sarima":  SARIMAForecaster(),
            "xgboost": XGBoostForecaster(),
            "lightgbm":LightGBMForecaster(),
        }

        for name in algorithms:
            if name not in algo_map:
                continue
            try:
                r = algo_map[name].fit_predict(history, horizon=horizon, granularity=granularity)
                results[name] = r
                logger.info(f"Ensemble: {name} MAPE={r.metrics.get('mape', 'N/A')}")
            except Exception as exc:
                logger.warning(f"Ensemble: {name} failed — {exc}")

        if not results:
            raise RuntimeError("All ensemble models failed.")

        # Weighted average: weight by inverse MAPE
        weights = {}
        for name, res in results.items():
            mape = res.metrics.get("mape", 100)
            weights[name] = 1 / (mape + 1e-6)
        total_weight = sum(weights.values())
        weights = {k: v / total_weight for k, v in weights.items()}

        # Align and average
        base = list(results.values())[0].forecast_df[["ds"]].copy()
        ensemble_yhat = np.zeros(len(base))
        for name, res in results.items():
            yhat = res.forecast_df["yhat"].values
            if len(yhat) < len(base):
                yhat = np.pad(yhat, (0, len(base) - len(yhat)), mode="edge")
            ensemble_yhat += weights[name] * yhat[:len(base)]

        ensemble_lower = ensemble_yhat * 0.88
        ensemble_upper = ensemble_yhat * 1.12

        forecast_df = pd.DataFrame({
            "ds": base["ds"],
            "yhat": np.clip(ensemble_yhat, 0, None),
            "yhat_lower": np.clip(ensemble_lower, 0, None),
            "yhat_upper": ensemble_upper,
        })

        # Weighted metrics
        avg_metrics = {
            metric: round(sum(w * results[n].metrics.get(metric, 0) for n, w in weights.items()), 4)
            for metric in ["mape", "rmse", "r2", "mae"]
        }

        return ForecastResult(
            algorithm="ensemble",
            forecast_df=forecast_df,
            metrics=avg_metrics,
            model_params={"algorithms": list(results.keys()), "weights": {k: round(v, 4) for k, v in weights.items()}},
            explanation=(
                f"Weighted ensemble of {list(results.keys())}. "
                f"Weights (inverse MAPE): {', '.join(f'{k}={v:.2f}' for k, v in weights.items())}."
            ),
        )


# ─────────────────────────────────────────────────────────────────────────────
# 8. Auto-select best algorithm
# ─────────────────────────────────────────────────────────────────────────────
class AutoForecaster:
    name = "auto"

    def fit_predict(
        self,
        history: pd.DataFrame,
        horizon: int = 12,
        granularity: str = "monthly",
    ) -> ForecastResult:
        candidates = [
            ProphetForecaster(),
            ARIMAForecaster(),
            XGBoostForecaster(),
            LightGBMForecaster(),
        ]
        best_result: Optional[ForecastResult] = None
        best_mape = float("inf")

        for algo in candidates:
            try:
                result = algo.fit_predict(history, horizon=horizon, granularity=granularity)
                mape = result.metrics.get("mape", float("inf"))
                logger.info(f"AutoML: {algo.name} MAPE={mape:.2f}%")
                if mape < best_mape:
                    best_mape = mape
                    best_result = result
            except Exception as exc:
                logger.warning(f"AutoML: {algo.name} failed — {exc}")

        if best_result is None:
            raise RuntimeError("No algorithms succeeded in AutoML selection.")

        best_result.explanation = (
            f"AutoML selected '{best_result.algorithm}' as best fit "
            f"with MAPE={best_mape:.2f}%. Candidates: {[a.name for a in candidates]}."
        )
        return best_result


# ─────────────────────────────────────────────────────────────────────────────
# Factory
# ─────────────────────────────────────────────────────────────────────────────
FORECASTER_MAP = {
    "prophet":  ProphetForecaster,
    "arima":    ARIMAForecaster,
    "sarima":   SARIMAForecaster,
    "xgboost":  XGBoostForecaster,
    "lightgbm": LightGBMForecaster,
    "lstm":     LSTMForecaster,
    "ensemble": EnsembleForecaster,
    "auto":     AutoForecaster,
}


def get_forecaster(algorithm: str):
    cls = FORECASTER_MAP.get(algorithm.lower())
    if cls is None:
        raise ValueError(f"Unknown algorithm: {algorithm}. Choose from {list(FORECASTER_MAP.keys())}")
    return cls()
