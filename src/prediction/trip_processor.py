"""
Historical trip data processor.

Converts raw Vélib' trip records (departure / arrival per station) into
an hourly demand time series suitable for LSTM training.

Expected input schema (column names configurable in config.py):
    Code_station_depart  – departure station code  (str / int)
    Code_station_retour  – arrival station code    (str / int)
    Date_de_debut        – departure datetime       (parseable string or datetime)
    Date_de_fin          – arrival datetime         (parseable string or datetime)

Usage
-----
    from src.prediction.trip_processor import TripProcessor

    processor = TripProcessor()
    hourly = processor.load_and_aggregate("data/trips_2024.parquet")
    # Returns a DataFrame: stationcode, hour, departures, arrivals, net_flow
"""

import logging
from pathlib import Path

import pandas as pd

from src.prediction.config import TRIP_COLUMNS, AGGREGATION_FREQ

logger = logging.getLogger(__name__)


class TripProcessor:
    """
    Loads raw Vélib' trip data and aggregates it into hourly demand signals.

    Parameters
    ----------
    col_map : dict, optional
        Override the default column mapping from config.TRIP_COLUMNS.
    freq : str, optional
        Pandas time frequency string for aggregation (default: "1h").
    """

    def __init__(self, col_map: dict | None = None, freq: str = AGGREGATION_FREQ):
        self.col_map = col_map or TRIP_COLUMNS
        self.freq = freq

    # ── Load ──────────────────────────────────────────────────────────────────

    def load(self, path: str | Path) -> pd.DataFrame:
        """Load trip data from a Parquet or CSV file."""
        path = Path(path)
        if path.suffix == ".parquet":
            df = pd.read_parquet(path)
        elif path.suffix in (".csv", ".txt"):
            # Try semicolon first (Vélib' convention), then comma
            try:
                df = pd.read_csv(path, sep=";", low_memory=False)
            except Exception:
                df = pd.read_csv(path, low_memory=False)
        else:
            raise ValueError(f"Unsupported file format: {path.suffix}")

        logger.info(f"Loaded {len(df):,} trips from {path}.")
        return df

    # ── Normalise ─────────────────────────────────────────────────────────────

    def _normalise(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Rename columns to internal names and parse datetimes.
        Tolerates missing columns (they just won't appear in the output).
        """
        rename = {v: k for k, v in self.col_map.items() if v in df.columns}
        df = df.rename(columns=rename)

        for col in ("departure_time", "arrival_time"):
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], infer_datetime_format=True, utc=False)

        for col in ("departure_station", "arrival_station"):
            if col in df.columns:
                df[col] = df[col].astype(str).str.strip()

        return df

    # ── Aggregate ─────────────────────────────────────────────────────────────

    def _count_departures(self, df: pd.DataFrame) -> pd.DataFrame:
        """Count departures per station per time bucket."""
        if "departure_station" not in df.columns or "departure_time" not in df.columns:
            return pd.DataFrame(columns=["stationcode", "hour", "departures"])

        dep = df[["departure_station", "departure_time"]].copy()
        dep["hour"] = dep["departure_time"].dt.floor(self.freq)
        counts = (
            dep.groupby(["departure_station", "hour"])
            .size()
            .reset_index(name="departures")
            .rename(columns={"departure_station": "stationcode"})
        )
        return counts

    def _count_arrivals(self, df: pd.DataFrame) -> pd.DataFrame:
        """Count arrivals per station per time bucket."""
        if "arrival_station" not in df.columns or "arrival_time" not in df.columns:
            return pd.DataFrame(columns=["stationcode", "hour", "arrivals"])

        arr = df[["arrival_station", "arrival_time"]].copy()
        arr["hour"] = arr["arrival_time"].dt.floor(self.freq)
        counts = (
            arr.groupby(["arrival_station", "hour"])
            .size()
            .reset_index(name="arrivals")
            .rename(columns={"arrival_station": "stationcode"})
        )
        return counts

    # ── Public API ────────────────────────────────────────────────────────────

    def aggregate(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Aggregate a pre-loaded trips DataFrame into an hourly demand table.

        Returns
        -------
        pd.DataFrame
            Columns: stationcode, hour, departures, arrivals, net_flow
            net_flow = arrivals - departures  (positive → station fills up)
        """
        df = self._normalise(df)

        dep_counts = self._count_departures(df)
        arr_counts = self._count_arrivals(df)

        hourly = dep_counts.merge(arr_counts, on=["stationcode", "hour"], how="outer")
        hourly = hourly.fillna(0)
        hourly["departures"] = hourly["departures"].astype(int)
        hourly["arrivals"]   = hourly["arrivals"].astype(int)
        hourly["net_flow"]   = hourly["arrivals"] - hourly["departures"]
        hourly = hourly.sort_values(["stationcode", "hour"]).reset_index(drop=True)

        logger.info(
            f"Aggregated {len(df):,} trips → {len(hourly):,} station-hour rows "
            f"covering {hourly['stationcode'].nunique()} stations."
        )
        return hourly

    def load_and_aggregate(self, path: str | Path) -> pd.DataFrame:
        """Convenience: load then aggregate in one call."""
        df = self.load(path)
        return self.aggregate(df)

    # ── Fill gaps ─────────────────────────────────────────────────────────────

    @staticmethod
    def fill_time_gaps(hourly: pd.DataFrame) -> pd.DataFrame:
        """
        Ensure every station has a complete hourly index (no missing hours).
        Missing hours are filled with zeros (no activity = 0 departures/arrivals).
        """
        all_hours   = pd.date_range(hourly["hour"].min(), hourly["hour"].max(), freq="1h")
        all_stations = hourly["stationcode"].unique()

        full_index = pd.MultiIndex.from_product(
            [all_stations, all_hours], names=["stationcode", "hour"]
        )
        hourly = (
            hourly.set_index(["stationcode", "hour"])
            .reindex(full_index, fill_value=0)
            .reset_index()
        )
        hourly["net_flow"] = hourly["arrivals"] - hourly["departures"]
        return hourly
