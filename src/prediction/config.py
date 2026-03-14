"""
Configuration for the demand prediction module.
"""

# ── GBFS API ──────────────────────────────────────────────────────────────────
GBFS_BASE_URL = "https://api.velib-metropole.fr/api/gbfs"
GBFS_STATION_STATUS_URL = f"{GBFS_BASE_URL}/station_status.json"
GBFS_STATION_INFO_URL   = f"{GBFS_BASE_URL}/station_information.json"

# ── Historical trip data column mapping ───────────────────────────────────────
# Adjust these names to match your hackathon dataset columns.
TRIP_COLUMNS = {
    "departure_station": "Code_station_depart",   # or "stationcode_start"
    "arrival_station":   "Code_station_retour",   # or "stationcode_end"
    "departure_time":    "Date_de_debut",          # datetime column
    "arrival_time":      "Date_de_fin",            # datetime column
}

# ── Feature engineering ───────────────────────────────────────────────────────
SEQUENCE_LENGTH = 24      # hours of history fed to the LSTM
FORECAST_HORIZON = 1      # hours ahead to predict
AGGREGATION_FREQ = "1h"   # time-bin size when computing demand from trips

# ── LSTM hyperparameters ──────────────────────────────────────────────────────
LSTM_HIDDEN_SIZE  = 64
LSTM_NUM_LAYERS   = 2
LSTM_DROPOUT      = 0.2
LEARNING_RATE     = 1e-3
BATCH_SIZE        = 64
MAX_EPOCHS        = 50
EARLY_STOPPING_PATIENCE = 5

# ── Persistence ───────────────────────────────────────────────────────────────
MODEL_DIR      = "models"
MODEL_FILENAME = "lstm_demand.pt"
SCALER_FILENAME = "scaler.pkl"
