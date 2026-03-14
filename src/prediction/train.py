"""
Training script for the LSTM demand model.

Usage (from project root)
-------------------------
    # Train on historical trip data:
    python -m src.prediction.train --trips data/trips_2024.parquet

    # Train on GBFS snapshots already collected:
    python -m src.prediction.train --gbfs

    # Combine both sources:
    python -m src.prediction.train --trips data/trips_2024.parquet --gbfs
"""

import argparse
import logging
import os
import pickle
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from torch.utils.data import DataLoader

from src.prediction.config import (
    BATCH_SIZE,
    EARLY_STOPPING_PATIENCE,
    FORECAST_HORIZON,
    LEARNING_RATE,
    LSTM_DROPOUT,
    LSTM_HIDDEN_SIZE,
    LSTM_NUM_LAYERS,
    MAX_EPOCHS,
    MODEL_DIR,
    MODEL_FILENAME,
    SCALER_FILENAME,
    SEQUENCE_LENGTH,
)
from src.prediction.feature_engineering import add_features, build_sequences
from src.prediction.gbfs_collector import GBFSCollector
from src.prediction.lstm_model import DemandDataset, DemandLSTM
from src.prediction.trip_processor import TripProcessor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


# ── Data loading ───────────────────────────────────────────────────────────────

def load_hourly(trips_path: str | None, use_gbfs: bool) -> "pd.DataFrame":
    import pandas as pd

    frames = []

    if trips_path:
        logger.info(f"Loading trip data from {trips_path} …")
        proc = TripProcessor()
        hourly_trips = proc.load_and_aggregate(trips_path)
        hourly_trips = TripProcessor.fill_time_gaps(hourly_trips)
        frames.append(hourly_trips)

    if use_gbfs:
        logger.info("Loading GBFS snapshots …")
        collector = GBFSCollector()
        snapshots = collector.load_snapshots()
        hourly_gbfs = collector.snapshots_to_hourly(snapshots)

        # Rename to match our internal schema; net_flow from GBFS is not
        # directly observable, but we can track bike count changes.
        hourly_gbfs = hourly_gbfs.rename(columns={"avg_bikes": "net_flow"})
        hourly_gbfs["departures"] = 0
        hourly_gbfs["arrivals"]   = 0
        frames.append(hourly_gbfs)

    if not frames:
        raise ValueError("Provide at least one of --trips or --gbfs.")

    hourly = frames[0] if len(frames) == 1 else _merge_sources(*frames)
    return hourly


def _merge_sources(trips_hourly, gbfs_hourly):
    """Outer-merge two hourly DataFrames on stationcode + hour."""
    import pandas as pd
    merged = pd.merge(
        trips_hourly, gbfs_hourly,
        on=["stationcode", "hour"], how="outer", suffixes=("_trip", "_gbfs")
    )
    # Prefer trip-derived net_flow; fall back to GBFS-derived
    if "net_flow_trip" in merged.columns:
        merged["net_flow"] = merged["net_flow_trip"].fillna(merged.get("net_flow_gbfs", 0))
        merged = merged.drop(columns=[c for c in merged.columns if c.endswith("_trip") or c.endswith("_gbfs")])
    return merged


# ── Training loop ──────────────────────────────────────────────────────────────

def train(trips_path: str | None = None, use_gbfs: bool = False):
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info(f"Training on device: {device}")

    # 1. Load and prepare data
    hourly = load_hourly(trips_path, use_gbfs)
    hourly = add_features(hourly)
    X, y, _, _ = build_sequences(hourly, seq_len=SEQUENCE_LENGTH, horizon=FORECAST_HORIZON)

    n_features = X.shape[2]
    logger.info(f"Sequences built: {X.shape} → {y.shape}  (features={n_features})")

    # 2. Scale features and target
    scaler_X = StandardScaler()
    N, T, F = X.shape
    X_flat = X.reshape(-1, F)
    X_scaled = scaler_X.fit_transform(X_flat).reshape(N, T, F).astype("float32")

    scaler_y = StandardScaler()
    y_scaled = scaler_y.fit_transform(y.reshape(-1, 1)).ravel().astype("float32")

    # 3. Train / validation split (time-aware: last 20% as val)
    split = int(0.8 * N)
    X_train, X_val = X_scaled[:split], X_scaled[split:]
    y_train, y_val = y_scaled[:split], y_scaled[split:]

    train_loader = DataLoader(DemandDataset(X_train, y_train), batch_size=BATCH_SIZE, shuffle=True)
    val_loader   = DataLoader(DemandDataset(X_val, y_val),   batch_size=BATCH_SIZE)

    # 4. Build model
    model = DemandLSTM(
        input_size=n_features,
        hidden_size=LSTM_HIDDEN_SIZE,
        num_layers=LSTM_NUM_LAYERS,
        dropout=LSTM_DROPOUT,
    ).to(device)

    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
    loss_fn   = nn.MSELoss()
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, patience=3, factor=0.5)

    # 5. Training loop with early stopping
    best_val_loss = float("inf")
    epochs_no_improve = 0
    Path(MODEL_DIR).mkdir(parents=True, exist_ok=True)

    for epoch in range(1, MAX_EPOCHS + 1):
        model.train()
        train_loss = 0.0
        for xb, yb in train_loader:
            xb, yb = xb.to(device), yb.to(device)
            optimizer.zero_grad()
            pred = model(xb)
            loss = loss_fn(pred, yb)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            train_loss += loss.item() * len(xb)
        train_loss /= len(train_loader.dataset)

        model.eval()
        val_loss = 0.0
        with torch.no_grad():
            for xb, yb in val_loader:
                xb, yb = xb.to(device), yb.to(device)
                pred = model(xb)
                val_loss += loss_fn(pred, yb).item() * len(xb)
        val_loss /= len(val_loader.dataset)

        scheduler.step(val_loss)
        logger.info(f"Epoch {epoch:3d}/{MAX_EPOCHS}  train={train_loss:.4f}  val={val_loss:.4f}")

        if val_loss < best_val_loss - 1e-4:
            best_val_loss = val_loss
            epochs_no_improve = 0
            torch.save(model.state_dict(), os.path.join(MODEL_DIR, MODEL_FILENAME))
        else:
            epochs_no_improve += 1
            if epochs_no_improve >= EARLY_STOPPING_PATIENCE:
                logger.info(f"Early stopping at epoch {epoch}.")
                break

    # 6. Save scalers alongside the model
    with open(os.path.join(MODEL_DIR, SCALER_FILENAME), "wb") as f:
        pickle.dump({"X": scaler_X, "y": scaler_y, "n_features": n_features}, f)

    logger.info(f"Model saved to {MODEL_DIR}/{MODEL_FILENAME}")
    logger.info(f"Scalers saved to {MODEL_DIR}/{SCALER_FILENAME}")
    logger.info(f"Best validation loss: {best_val_loss:.4f}")


# ── CLI ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train LSTM demand model for Vélib'")
    parser.add_argument("--trips", type=str, default=None,
                        help="Path to historical trip Parquet/CSV file")
    parser.add_argument("--gbfs", action="store_true",
                        help="Include archived GBFS snapshots in training data")
    args = parser.parse_args()

    train(trips_path=args.trips, use_gbfs=args.gbfs)
