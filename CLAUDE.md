# CLAUDE.md — Vélib Optimization & Regulation

This file provides AI assistants with essential context about this codebase: what it does, how it's structured, and how to work with it effectively.

## Project Overview

This project optimizes the regulation of the **Paris Vélib bike-sharing network** (~1,496 stations). It uses **A\* pathfinding** to compute optimal routes for redistribution trucks that move bikes between stations to rebalance the network.

**Core problem**: Stations accumulate too many or too few bikes over time. Trucks must drive routes to pick up excess bikes from over-full stations and deliver them to under-supplied stations.

## Directory Structure

```
velib_optim_regul/
├── main.py                            # Entry point — runs the optimization loop
├── requirements.txt                   # Python dependencies
├── data/
│   └── velib-emplacement-des-stations.csv  # 1,496 Paris Vélib station records
├── src/
│   ├── constants.py                   # Global constants (truck speed, tour duration)
│   ├── algorithms/
│   │   ├── astar.py                   # A* pathfinding implementation
│   │   ├── choose_start_station.py    # Select station with excess bikes
│   │   ├── choose_end_station.py      # Select station with bike deficit
│   │   ├── calculate_bikes_to_move.py # How many bikes to move per trip
│   │   └── utils.py                   # Graph helpers: imbalance, update, load
│   ├── data_processing/
│   │   ├── generate_graph.py          # Build NetworkX graph from CSV
│   │   └── modify_graph_init.py       # Utilities for updating graph attributes
│   └── visualization/
│       ├── visualize.py               # Render paths on interactive Folium maps
│       └── analyze_graph.py           # Full network map and attribute inspection
├── graphs/                            # (git-ignored) Persisted graph files (.gml)
└── logs/                              # (git-ignored) Execution logs per run
```

## Setup & Running

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python main.py
```

**First run**: builds a graph from CSV (~1,496 nodes, ~2.2M edges) and saves it to `graphs/graph.gml`. This is slow (several minutes).

**Subsequent runs**: loads the cached graph from disk (~35 seconds), then runs the optimization loop.

There is no build system, Makefile, or test runner. The project is run directly via `python main.py`.

## Architecture & Data Flow

```
data/velib-emplacement-des-stations.csv
        │
        ▼
generate_graph.py → NetworkX graph (G)
  Nodes: station_id, name, capacity, lat/lon, velos (bikes), bornes (docks)
  Edges: weight = haversine distance between stations
        │
        ▼
main.py — iterative loop (default: 10 iterations)
  1. choose_start_station(G)  → top-5 excess stations, pick one randomly
  2. choose_end_station(G)    → closest deficit station ≥1.5 km away
  3. calculate_bikes_to_move() → min(excess, deficit, 15)
  4. astar(G, start, end)     → find optimal path (≤20,000 nodes explored)
  5. update_graph(G, path)    → update bikes/docks counts and edge weights
  6. Log results
        │
        ▼
logs/execution_TIMESTAMP.log
```

## Key Algorithms & Conventions

### Imbalance Calculation
- **Target**: `capacity / 2` (half-full is balanced)
- **Imbalance**: `current_bikes - target`
  - Positive → excess bikes (source)
  - Negative → deficit bikes (destination)

### A\* Search (`src/algorithms/astar.py`)
- Heuristic: direct haversine distance to destination
- Hard limit: 20,000 nodes explored per call
- Returns `None` if path not found within node limit (distant station pairs)

### Edge Weight Update (`src/algorithms/utils.py`)
After each bike movement, edge weights are updated:
```
weight = distance + (imbalance_node1 + imbalance_node2)
```
This steers future paths away from already-balanced stations.

### Station Selection
- **Start station**: Randomly chosen from the top 5 stations with the most excess bikes.
- **End station**: Closest deficit station to the start, with a minimum distance of 1.5 km (avoids micro-moves).

### Bikes to Move (`src/algorithms/calculate_bikes_to_move.py`)
```python
bikes = min(start_imbalance, abs(end_imbalance), MAX_BIKES_PER_MOVE)
# MAX_BIKES_PER_MOVE = 15
```

## Constants (`src/constants.py`)

| Constant            | Value | Meaning                         |
|---------------------|-------|---------------------------------|
| `TRUCK_SPEED`       | 20    | km/h — truck travel speed       |
| `MAX_TOUR_DURATION` | 8     | hours — max single tour length  |

Hard-coded algorithm limits (not in constants.py, change in-source):
- Max A\* nodes: `20_000` (`astar.py`)
- Max bikes per move: `15` (`calculate_bikes_to_move.py`)
- Min end-station distance: `1.5` km (`choose_end_station.py`)
- Top-N start stations: `5` (`choose_start_station.py`)
- Top-N deficit candidates: `50` (`choose_end_station.py`)

## Data Format

**`data/velib-emplacement-des-stations.csv`** — semicolon-separated:
```
Identifiant station;Nom de la station;Capacité de la station;Coordonnées géographiques
32017;Basilique;22;48.93626891059109, 2.3588666820200914
```

Coordinates are a single field: `"lat, lon"` (comma-separated string, parsed at load time).

## Logging

Each run creates a timestamped log at `logs/execution_TIMESTAMP.log`. Logs include:
- Graph load/creation time
- Per-iteration: chosen stations, bikes to move, path found, nodes explored
- Errors if A\* fails to find a path

Both file and console (stdout) handlers are active.

## Git-Ignored Outputs

These directories are generated at runtime and never committed:
- `graphs/` — persisted GML graph files
- `logs/` — execution log files
- `*.ipynb`, `*.parquet`, `*.gml`, `*.html` — generated artifacts
- `venv/`, `__pycache__/`

## What Does Not Exist (Yet)

- **No automated tests** — no `tests/` directory, no pytest, no CI
- **No CLI arguments** — iteration count and parameters are hard-coded in `main.py`
- **No configuration file** — all tuning values are embedded in source code
- **No Docker/containerization**
- **No API or web interface**

## Development Tips for AI Assistants

1. **Graph is expensive to rebuild**: Avoid changes that invalidate the cached `graphs/graph.gml` unless necessary. The graph is regenerated automatically if missing.

2. **Randomness is intentional**: Initial bike distribution is randomized on each graph creation. Results will vary between fresh runs.

3. **A\* may return None**: Always handle the case where `astar()` returns `None` — this happens for very distant station pairs hitting the node exploration limit.

4. **NetworkX node attributes**: Nodes use string keys `'velos'` (bikes), `'bornes'` (docks), `'capacite'` (capacity), `'lat'`, `'lon'`, `'nom'`.

5. **Edge attributes**: Edges use `'weight'` for routing cost (distance + imbalance penalty) and `'distance'` for the raw haversine distance.

6. **Station IDs are integers**: The graph uses integer station IDs as node identifiers, sourced from `Identifiant station` in the CSV.
