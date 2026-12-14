"""Load the two small reference files: cells.csv and maintenance.csv."""
import csv
from datetime import datetime, timezone

import config


def to_epoch(ts):
    """'2026-12-07T00:05:00Z' -> seconds since 1970 (UTC)."""
    return int(datetime.fromisoformat(ts).timestamp())


def load_cells():
    """cell_id -> {site_id, cluster, vendor, band_mhz, decommissioned_at (epoch or None)}"""
    cells = {}
    with open(config.CELLS_FILE, newline="") as f:
        for row in csv.DictReader(f):
            row["decommissioned_at"] = to_epoch(row["decommissioned_at"]) if row["decommissioned_at"] else None
            cells[row["cell_id"]] = row
    return cells


def load_maintenance():
    """site_id -> list of (start, end) in UTC epoch seconds. The file is in IST."""
    windows = {}
    with open(config.MAINTENANCE_FILE, newline="") as f:
        for row in csv.DictReader(f):
            start = _ist_to_epoch(row["start_ist"])
            end = _ist_to_epoch(row["end_ist"])
            windows.setdefault(row["site_id"], []).append((start, end, row["ticket"]))
    return windows


def _ist_to_epoch(text):
    local = datetime.strptime(text, "%Y-%m-%d %H:%M")
    utc = (local - config.MAINTENANCE_UTC_OFFSET).replace(tzinfo=timezone.utc)
    return int(utc.timestamp())
