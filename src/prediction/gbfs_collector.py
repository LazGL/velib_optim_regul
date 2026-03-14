"""
GBFS real-time data collector for Vélib' Metropole.

The GBFS (General Bikeshare Feed Specification) API provides live station
status (bikes available, docks available) updated every ~2 minutes.

Usage
-----
    from src.prediction.gbfs_collector import GBFSCollector

    collector = GBFSCollector()
    status_df = collector.fetch_station_status()   # current snapshot
    collector.collect_snapshots(n=12, interval_sec=120)  # collect 12 snapshots
"""

import time
import logging
from datetime import datetime, timezone
from pathlib import Path

import requests
import pandas as pd

from src.prediction.config import GBFS_STATION_STATUS_URL, GBFS_STATION_INFO_URL

logger = logging.getLogger(__name__)


class GBFSCollector:
    """Fetches and optionally archives Vélib' GBFS station snapshots."""

    def __init__(self, output_dir: str = "data/gbfs_snapshots"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    # ── Single snapshot ───────────────────────────────────────────────────────

    def fetch_station_status(self) -> pd.DataFrame:
        """
        Fetch the current station status from the GBFS API.

        Returns a DataFrame with one row per station:
            stationcode, num_bikes_available, num_docks_available,
            num_ebikes_available, is_installed, is_renting, is_returning,
            fetched_at (UTC timestamp)
        """
        response = requests.get(GBFS_STATION_STATUS_URL, timeout=10)
        response.raise_for_status()
        data = response.json()

        stations = data["data"]["stations"]
        df = pd.DataFrame(stations)

        # Standardise column names across GBFS versions
        df = df.rename(columns={"station_id": "stationcode"})

        # Add fetch timestamp
        df["fetched_at"] = datetime.now(timezone.utc)

        # Keep only the columns we care about (tolerate missing ones)
        desired = [
            "stationcode",
            "num_bikes_available",
            "num_docks_available",
            "num_ebikes_available",
            "is_installed",
            "is_renting",
            "is_returning",
            "fetched_at",
        ]
        existing = [c for c in desired if c in df.columns]
        return df[existing]

    def fetch_station_info(self) -> pd.DataFrame:
        """
        Fetch static station metadata (name, lat/lon, capacity).

        Returns a DataFrame with one row per station.
        """
        response = requests.get(GBFS_STATION_INFO_URL, timeout=10)
        response.raise_for_status()
        data = response.json()

        stations = data["data"]["stations"]
        df = pd.DataFrame(stations)
        df = df.rename(columns={"station_id": "stationcode"})
        return df

    # ── Multi-snapshot collection ─────────────────────────────────────────────

    def collect_snapshots(
        self,
        n: int = 6,
        interval_sec: int = 120,
        save: bool = True,
    ) -> pd.DataFrame:
        """
        Collect *n* successive snapshots at *interval_sec* intervals.

        Parameters
        ----------
        n : int
            Number of snapshots to collect.
        interval_sec : int
            Seconds to wait between snapshots (GBFS refreshes every ~120s).
        save : bool
            If True, append each snapshot to a Parquet file in output_dir.

        Returns
        -------
        pd.DataFrame
            All snapshots stacked vertically.
        """
        frames = []
        for i in range(n):
            try:
                df = self.fetch_station_status()
                frames.append(df)
                logger.info(f"Snapshot {i+1}/{n} fetched ({len(df)} stations).")
            except Exception as exc:
                logger.warning(f"Snapshot {i+1}/{n} failed: {exc}")

            if i < n - 1:
                time.sleep(interval_sec)

        if not frames:
            raise RuntimeError("No GBFS snapshots could be collected.")

        result = pd.concat(frames, ignore_index=True)

        if save:
            out_path = self.output_dir / "snapshots.parquet"
            if out_path.exists():
                existing = pd.read_parquet(out_path)
                result = pd.concat([existing, result], ignore_index=True)
            result.to_parquet(out_path, index=False)
            logger.info(f"Snapshots saved to {out_path} ({len(result)} rows total).")

        return result

    # ── Load archived snapshots ───────────────────────────────────────────────

    def load_snapshots(self) -> pd.DataFrame:
        """Load all previously archived snapshots from disk."""
        path = self.output_dir / "snapshots.parquet"
        if not path.exists():
            raise FileNotFoundError(
                f"No snapshot archive found at {path}. "
                "Run collect_snapshots() first."
            )
        df = pd.read_parquet(path)
        df["fetched_at"] = pd.to_datetime(df["fetched_at"], utc=True)
        return df

    # ── Build hourly time series from snapshots ───────────────────────────────

    def snapshots_to_hourly(self, df: pd.DataFrame | None = None) -> pd.DataFrame:
        """
        Resample snapshot data into a regular hourly time series.

        Returns a DataFrame indexed by (stationcode, hour) with the mean
        number of bikes available in that hour.
        """
        if df is None:
            df = self.load_snapshots()

        df = df.copy()
        df["hour"] = df["fetched_at"].dt.floor("h")
        hourly = (
            df.groupby(["stationcode", "hour"])["num_bikes_available"]
            .mean()
            .reset_index()
            .rename(columns={"num_bikes_available": "avg_bikes"})
        )
        return hourly
