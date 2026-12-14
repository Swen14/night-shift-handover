"""Every rule value in one place, so a change to the spec is a one-line edit here."""
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).parent
KPI_FILE = ROOT / "data" / "kpi_5min.csv"
LATE_FILE = ROOT / "data" / "kpi_late.csv"     # change request: rows a collector held back
CELLS_FILE = ROOT / "data" / "cells.csv"
MAINTENANCE_FILE = ROOT / "data" / "maintenance.csv"
DB_FILE = ROOT / "output" / "handover.db"

INTERVAL_SEC = 300                      # one reading every 5 minutes
LATE_BUFFER_SEC = 2 * 3600              # R2: a row arrives at most 2 hours late
BYTES_PER_GB = 1_000_000_000            # R3
MIN_DOWN_INTERVALS = 3                  # R5: 3+ down intervals in a row = incident (change request; was 2)
MAINTENANCE_UTC_OFFSET = timedelta(hours=5, minutes=30)  # maintenance.csv is in IST
PRB_FRACTION_VENDORS = {"CHARLIE"}      # R7: the data shows CHARLIE sends PRB as 0-1

# Sleeping cells: available, but carries (almost) nothing where its own
# day-1 pattern at the same time of day says it normally carries traffic.
SLEEP_MIN_INTERVALS = 6                 # at least 30 minutes in a row
SLEEP_MAX_RATIO = 0.05                  # carries < 5% of what it carried on day 1
SLEEP_MIN_BASELINE_BYTES = 50_000_000   # day 1 had real traffic at that time (50 MB / 5 min)

BATCH_SIZE = 2000                       # rows sent to a worker in one message
