"""
Inference module — load a trained LSTM and predict future demand.

Usage (from project root)
-------------------------
    from src.prediction.predict import DemandPredictor

    predictor = DemandPredictor()

    # Predict next-hour net_flow for all stations given recent hourly data
    predictions = predictor.predict(hourly_df)
    # Returns: dict {stationcode: predicted_net_flow}

    # Or get a prioritised list of stations that will need intervention
    priority = predictor.priority_stations(hourly_df, top_n=20)
"""

import logging
import os
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from src.prediction.config import (
    FORECAST_HORIZON,
    MODEL_DIR,
    MODEL_FILENAME,
    SCALER_FILENAME,
    SEQUENCE_LENGTH,
)
from src.prediction.feature_engineering import FEATURE_COLS, OPTIONAL_FEATURE_COLS, add_features
from src.prediction.lstm_model import DemandLSTM

logger = logging.getLogger(__name__)


class DemandPredictor:
    """
    Loads a trained LSTM and predicts demand for each station.

    Parameters
    ----------
    model_dir : str
        Directory containing lstm_demand.pt and scaler.pkl.
    """

    def __init__(self, model_dir: str = MODEL_DIR):
        self.model_dir = Path(model_dir)
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self._model: DemandLSTM | None = None
        self._scaler_X = None
        self._scaler_y = None
        self._n_features: int | None = None

    def _load(self):
        scaler_path = self.model_dir / SCALER_FILENAME
        model_path  = self.model_dir / MODEL_FILENAME

        if not scaler_path.exists() or not model_path.exists():
            raise FileNotFoundError(
                f"Trained model not found in '{self.model_dir}'. "
                "Run `python -m src.prediction.train` first."
            )

        with open(scaler_path, "rb") as f:
            saved = pickle.load(f)
        self._scaler_X   = saved["X"]
        self._scaler_y   = saved["y"]
        self._n_features = saved["n_features"]

        self._model = DemandLSTM(input_size=self._n_features).to(self.device)
        self._model.load_state_dict(
            torch.load(model_path, map_location=self.device, weights_only=True)
        )
        self._model.eval()
        logger.info(f"Model loaded from {model_path}.")

    # ── Public API ─────────────────────────────────────────────────────────────

    def predict(
        self,
        hourly_df: pd.DataFrame,
        seq_len: int = SEQUENCE_LENGTH,
    ) -> dict[str, float]:
        """
        Predict the next-hour net_flow for each station.

        Parameters
        ----------
        hourly_df : pd.DataFrame
            Recent hourly data (at least *seq_len* rows per station).
            Columns: stationcode, hour, net_flow [, departures, arrivals].
        seq_len : int
            Number of historical hours to feed the model.

        Returns
        -------
        dict
            {stationcode: predicted_net_flow}
        """
        if self._model is None:
            self._load()

        df = add_features(hourly_df)
        feature_cols = [c for c in FEATURE_COLS if c in df.columns]
        feature_cols += [c for c in OPTIONAL_FEATURE_COLS if c in df.columns]

        predictions = {}
        for station, grp in df.groupby("stationcode"):
            grp = grp.sort_values("hour").dropna(subset=feature_cols)
            if len(grp) < seq_len:
                continue

            # Take the last seq_len timesteps as input
            window = grp[feature_cols].tail(seq_len).to_numpy(dtype=np.float32)
            N, F = 1, window.shape[1]

            window_scaled = self._scaler_X.transform(window).astype("float32")
            x = torch.from_numpy(window_scaled[np.newaxis]).to(self.device)  # (1, T, F)

            with torch.no_grad():
                pred_scaled = self._model(x).item()

            pred = self._scaler_y.inverse_transform([[pred_scaled]])[0][0]
            predictions[station] = float(pred)

        return predictions

    def priority_stations(
        self,
        hourly_df: pd.DataFrame,
        top_n: int = 20,
    ) -> pd.DataFrame:
        """
        Return the stations predicted to have the largest imbalance.

        Stations with large positive net_flow → will be over-full (need pick-up).
        Stations with large negative net_flow → will be empty (need delivery).

        Returns
        -------
        pd.DataFrame
            Columns: stationcode, predicted_net_flow, priority_type
            Sorted by |predicted_net_flow| descending.
        """
        preds = self.predict(hourly_df)
        rows = [
            {
                "stationcode": sid,
                "predicted_net_flow": v,
                "priority_type": "over-full" if v > 0 else "empty",
            }
            for sid, v in preds.items()
        ]
        df = pd.DataFrame(rows)
        df["abs_flow"] = df["predicted_net_flow"].abs()
        df = df.sort_values("abs_flow", ascending=False).head(top_n)
        df = df.drop(columns=["abs_flow"]).reset_index(drop=True)
        return df
