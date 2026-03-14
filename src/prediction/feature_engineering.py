"""
Feature engineering for the LSTM demand model.

Transforms a station-hour demand table into sliding-window sequences
ready for PyTorch training.

Input  : DataFrame with columns [stationcode, hour, net_flow, ...]
Output : (X, y, station_ids, hours)
    X  – float32 array of shape (N, seq_len, n_features)
    y  – float32 array of shape (N,)  — target: net_flow at t+horizon
    station_ids – object array (N,)
    hours       – DatetimeIndex (N,)  — timestamp of the last input step

Usage
-----
    from src.prediction.feature_engineering import build_sequences, add_features

    hourly = ...  # output of TripProcessor or GBFSCollector
    hourly = add_features(hourly)
    X, y, sids, hours = build_sequences(hourly, target_col="net_flow")
"""

import numpy as np
import pandas as pd

from src.prediction.config import SEQUENCE_LENGTH, FORECAST_HORIZON


# ── Calendar features ──────────────────────────────────────────────────────────

def add_features(df: pd.DataFrame, target_col: str = "net_flow") -> pd.DataFrame:
    """
    Add temporal and lag features to a station-hour DataFrame.

    Parameters
    ----------
    df : pd.DataFrame
        Must contain columns: stationcode, hour, <target_col>.
    target_col : str
        Column to use as both input lag and prediction target.

    Returns
    -------
    pd.DataFrame
        Extended DataFrame with new feature columns.
    """
    df = df.copy()
    df["hour_dt"] = pd.to_datetime(df["hour"])

    # ── Cyclic time encoding ───────────────────────────────────────────────────
    hour_of_day  = df["hour_dt"].dt.hour
    day_of_week  = df["hour_dt"].dt.dayofweek
    month        = df["hour_dt"].dt.month

    df["hour_sin"] = np.sin(2 * np.pi * hour_of_day / 24)
    df["hour_cos"] = np.cos(2 * np.pi * hour_of_day / 24)
    df["dow_sin"]  = np.sin(2 * np.pi * day_of_week / 7)
    df["dow_cos"]  = np.cos(2 * np.pi * day_of_week / 7)
    df["month_sin"] = np.sin(2 * np.pi * month / 12)
    df["month_cos"] = np.cos(2 * np.pi * month / 12)
    df["is_weekend"] = (day_of_week >= 5).astype(float)

    # ── Lag features (per station) ─────────────────────────────────────────────
    df = df.sort_values(["stationcode", "hour"])
    g = df.groupby("stationcode")[target_col]

    for lag in [1, 2, 3, 6, 12, 24]:
        df[f"lag_{lag}h"] = g.shift(lag)

    # ── Rolling statistics ─────────────────────────────────────────────────────
    for window in [6, 24]:
        df[f"rolling_mean_{window}h"] = (
            g.shift(1).transform(lambda s: s.rolling(window, min_periods=1).mean())
        )
        df[f"rolling_std_{window}h"] = (
            g.shift(1).transform(lambda s: s.rolling(window, min_periods=1).std().fillna(0))
        )

    df = df.drop(columns=["hour_dt"])
    return df


FEATURE_COLS = [
    "net_flow",
    "hour_sin", "hour_cos",
    "dow_sin", "dow_cos",
    "month_sin", "month_cos",
    "is_weekend",
    "lag_1h", "lag_2h", "lag_3h", "lag_6h", "lag_12h", "lag_24h",
    "rolling_mean_6h", "rolling_std_6h",
    "rolling_mean_24h", "rolling_std_24h",
]

# Also include departures / arrivals if available
OPTIONAL_FEATURE_COLS = ["departures", "arrivals"]


def build_sequences(
    df: pd.DataFrame,
    target_col: str = "net_flow",
    seq_len: int = SEQUENCE_LENGTH,
    horizon: int = FORECAST_HORIZON,
    feature_cols: list[str] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, pd.DatetimeIndex]:
    """
    Build sliding-window sequences for LSTM training.

    For each station independently, slides a window of *seq_len* hours
    across the time series and records the target *horizon* steps ahead.

    Parameters
    ----------
    df : pd.DataFrame
        Must contain stationcode, hour, and all feature_cols.
    target_col : str
        Column name of the variable to predict.
    seq_len : int
        Length of input sequences (default: 24 hours).
    horizon : int
        Prediction horizon in hours (default: 1).
    feature_cols : list[str], optional
        Features to include in each timestep.

    Returns
    -------
    X : np.ndarray, shape (N, seq_len, n_features)
    y : np.ndarray, shape (N,)
    station_ids : np.ndarray, shape (N,)
    hours : pd.DatetimeIndex, shape (N,)  — timestamp of last input step
    """
    if feature_cols is None:
        # Auto-detect available feature columns
        available = [c for c in FEATURE_COLS if c in df.columns]
        optional  = [c for c in OPTIONAL_FEATURE_COLS if c in df.columns]
        feature_cols = available + optional

    df = df.sort_values(["stationcode", "hour"])

    X_list, y_list, sid_list, hour_list = [], [], [], []

    for station, grp in df.groupby("stationcode"):
        grp = grp.reset_index(drop=True)

        # Drop rows with NaN in any feature (from lag computation at the start)
        grp = grp.dropna(subset=feature_cols + [target_col]).reset_index(drop=True)

        n = len(grp)
        if n < seq_len + horizon:
            continue  # not enough data for this station

        features = grp[feature_cols].to_numpy(dtype=np.float32)
        targets  = grp[target_col].to_numpy(dtype=np.float32)
        hours_arr = pd.to_datetime(grp["hour"])

        for t in range(n - seq_len - horizon + 1):
            X_list.append(features[t : t + seq_len])
            y_list.append(targets[t + seq_len + horizon - 1])
            sid_list.append(station)
            hour_list.append(hours_arr.iloc[t + seq_len - 1])

    if not X_list:
        raise ValueError(
            "No sequences could be built. Check that the DataFrame has enough rows "
            f"per station (need at least {seq_len + horizon})."
        )

    X = np.stack(X_list)          # (N, seq_len, n_features)
    y = np.array(y_list)          # (N,)
    station_ids = np.array(sid_list)
    hours = pd.DatetimeIndex(hour_list)

    return X, y, station_ids, hours
