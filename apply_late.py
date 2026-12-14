"""Change request - merge kpi_late.csv into the clean data, without re-reading the whole feed.

    python apply_late.py

A collector was offline and sent its rows late (more than 2 hours). Each late row:
  - fills a gap if we have no reading for that cell and interval, or
  - replaces the reading we have if its ingest_seq is higher (R1 still applies).
Then traffic (R3) is worked out again, but only for the cells that changed.
"""
import csv
import sqlite3

import config
from pipeline import prb_percent, traffic
from reference import load_cells, to_epoch


def merge_late_rows(db, vendors):
    """Put each late row into the table if it wins under R1. Returns the cells that changed."""
    changed, added, replaced, ignored = set(), 0, 0, 0
    with open(config.LATE_FILE, newline="") as f:
        for seq, ts, cell, dl, prb, rrc, drops, attempts, avail in csv.reader(f):
            if seq == "ingest_seq":
                continue                                  # header
            seq, ts = int(seq), to_epoch(ts)
            current = db.execute("SELECT ingest_seq FROM intervals WHERE cell_id = ? AND ts = ?",
                                 (cell, ts)).fetchone()
            if current and current[0] >= seq:             # R1: the one we have is newer
                ignored += 1
                continue
            db.execute("INSERT OR REPLACE INTO intervals VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (cell, ts, int(avail), int(int(avail) == 0), 0, int(dl),
                        prb_percent(vendors.get(cell), float(prb) if prb else None),
                        int(rrc), int(drops), int(attempts), seq))
            changed.add(cell)
            if current:
                replaced += 1
            else:
                added += 1
    print(f"late rows: added={added}  replaced={replaced}  ignored={ignored}  cells changed={len(changed)}")
    return changed


def recompute_traffic(db, cell):
    """R3 again for one cell: walk its readings in time order with the same rule as the pipeline."""
    previous = None
    for ts, counter in db.execute("SELECT ts, dl_bytes_total FROM intervals WHERE cell_id = ? ORDER BY ts",
                                  (cell,)).fetchall():
        db.execute("UPDATE intervals SET volume_bytes = ? WHERE cell_id = ? AND ts = ?",
                   (traffic(previous, counter), cell, ts))
        previous = counter


def main():
    db = sqlite3.connect(config.DB_FILE)
    vendors = {cell_id: c["vendor"] for cell_id, c in load_cells().items()}
    for cell in merge_late_rows(db, vendors):
        recompute_traffic(db, cell)
    db.commit()
    print("Done. Now run: python detect.py")


if __name__ == "__main__":
    main()
