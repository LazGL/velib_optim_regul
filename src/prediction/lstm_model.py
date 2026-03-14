"""
PyTorch LSTM model for station-level demand forecasting.

Architecture
------------
    Input  : (batch, seq_len, n_features)
    LSTM   : n_layers stacked LSTM, hidden_size units, optional dropout
    Output : fully-connected layer → scalar (predicted net_flow)

The model is designed to be trained per-step with all stations pooled,
letting it generalise across stations via calendar and lag features.
"""

import torch
import torch.nn as nn


class DemandLSTM(nn.Module):
    """
    Stacked LSTM for hourly bike demand prediction.

    Parameters
    ----------
    input_size : int
        Number of features per timestep.
    hidden_size : int
        Number of hidden units in each LSTM layer.
    num_layers : int
        Number of stacked LSTM layers.
    dropout : float
        Dropout probability between LSTM layers (ignored if num_layers == 1).
    """

    def __init__(
        self,
        input_size: int,
        hidden_size: int = 64,
        num_layers: int = 2,
        dropout: float = 0.2,
    ):
        super().__init__()
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.fc = nn.Linear(hidden_size, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Parameters
        ----------
        x : Tensor, shape (batch, seq_len, input_size)

        Returns
        -------
        Tensor, shape (batch,)
        """
        # lstm_out: (batch, seq_len, hidden_size)
        lstm_out, _ = self.lstm(x)
        # Use the last timestep's hidden state for prediction
        last_hidden = lstm_out[:, -1, :]      # (batch, hidden_size)
        out = self.fc(last_hidden).squeeze(1)  # (batch,)
        return out


# ── Dataset ────────────────────────────────────────────────────────────────────

class DemandDataset(torch.utils.data.Dataset):
    """Wraps numpy arrays X, y as a PyTorch Dataset."""

    def __init__(self, X, y):
        import numpy as np
        self.X = torch.from_numpy(X.astype("float32"))
        self.y = torch.from_numpy(y.astype("float32"))

    def __len__(self):
        return len(self.y)

    def __getitem__(self, idx):
        return self.X[idx], self.y[idx]
