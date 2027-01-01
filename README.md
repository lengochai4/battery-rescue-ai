# Battery Rescue AI — Field Robot Agent

Field Robot Agent module for the AI Urban Battery Delivery System. Implements autonomous simulated battery-delivery robots (`R01`, `R02`, ...) that execute Dispatcher-assigned missions, navigate a weighted city graph, monitor road incidents, request battery pickups from Swap Station, and confirm deliveries.

## Project Structure

```text
battery-rescue-ai/
├── main.py                  # End-to-end simulation demo
├── config/                  # Centralized settings (.env + simulation.yaml)
├── shared/                  # Shared enums, domain models, message schemas & ports
├── field_robot/             # Field Robot Agent core implementation
├── simulation/              # City graph, event scheduler, mock Dispatcher & Swap Station
├── tests/
│   ├── unit/                # Unit tests for navigation, incidents, mission, agent
│   └── integration/         # End-to-end acceptance scenarios (INT-01..INT-10)
├── .env.example
├── requirements.txt
├── worlds/                  # Existing Webots map (untouched)
├── core/                    # Existing map/core placeholders (untouched)
├── controllers/             # Existing controller placeholders (untouched)
└── webapp/                  # Existing webapp placeholders (untouched)
```

> **Note:** `worlds/`, `core/`, `controllers/`, and `webapp/` are preserved untouched for the map and other team modules.

## Setup (Conda)

```powershell
conda create -y -n battery-rescue python=3.11
conda activate battery-rescue
pip install -r requirements.txt
Copy-Item .env.example .env
```

## Run Demo, 2D Map Visualization & Tests

```powershell
# Run end-to-end simulation demo
python main.py

# Export interactive 2D HTML map (logs/simulation_map.html) and open in browser
python main.py --visualize --open

# Run all unit and integration tests
pytest -v
```
