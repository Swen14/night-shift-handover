"""Step 2 - Detection. Reads the clean intervals saved by pipeline.py.

    python detect.py

Writes two tables: `incidents` (R4-R6) and `sleeping` (our own method),
then prints the answers.
"""
import sqlite3
from collections import defaultdict

import config
from reference import load_cells, load_maintenance


def cell_down_runs(db):
    """R4 + R5: runs of 2+ down intervals in a row, per cell.
    A missing row is not down, so it breaks a run."""
    runs = []
    current = {}                                  # cell_id -> [start, last_ts, count]
    for cell, ts, down in db.execute("SELECT cell_id, ts, down FROM intervals ORDER BY cell_id, ts"):
        run = current.get(cell)
        if down and run and ts == run[1] + config.INTERVAL_SEC:
            run[1], run[2] = ts, run[2] + 1      # the run continues
            continue
        if run:                                   # the run ended
            runs.append((cell, run[0], run[1] + config.INTERVAL_SEC, run[2]))
            del current[cell]
        if down:
            current[cell] = [ts, ts, 1]
    for cell, run in current.items():
        runs.append((cell, run[0], run[1] + config.INTERVAL_SEC, run[2]))
    return [r for r in runs if r[3] >= config.MIN_DOWN_INTERVALS]


def site_incidents(runs, cells, windows):
    """R5: runs on the same site that overlap in time are one incident.
    R6: planned only if the whole incident is inside one of the site's windows."""
    by_site = defaultdict(list)
    for cell, start, end, _ in runs:
        by_site[cells[cell]["site_id"]].append((start, end, cell))

    incidents = []
    for site, items in by_site.items():
        items.sort()
        merged = []                               # [start, end, set of cells]
        for start, end, cell in items:
            if merged and start < merged[-1][1]:  # overlaps the previous one
                merged[-1][1] = max(merged[-1][1], end)
                merged[-1][2].add(cell)
            else:
                merged.append([start, end, {cell}])
        for start, end, cell_set in merged:
            ticket = next((t for ws, we, t in windows.get(site, []) if ws <= start and end <= we), None)
            incidents.append((site, start, end, ",".join(sorted(cell_set)),
                              "planned" if ticket else "unplanned", ticket))
    return sorted(incidents, key=lambda i: i[1])


def sleeping_cells(db, cells):
    """Our method: a cell is sleeping when, on day 2, it is available but carries
    almost nothing at a time when its OWN day-1 reading (same time of day) had
    real traffic, for at least SLEEP_MIN_INTERVALS in a row.
    Comparing a cell with itself means a cell that is quiet every night is not flagged."""
    day = 24 * 3600
    first_ts = db.execute("SELECT MIN(ts) FROM intervals").fetchone()[0]
    day2_start = first_ts + day
    readings = defaultdict(dict)                  # cell -> ts -> (avail, volume, users)
    for cell, ts, avail, volume, users in db.execute(
            "SELECT cell_id, ts, avail_sec, volume_bytes, rrc_conn FROM intervals"):
        readings[cell][ts] = (avail, volume, users)

    suspects = []
    for cell, by_ts in readings.items():
        if cells[cell]["decommissioned_at"]:      # silent on purpose, never a suspect
            continue
        run = []
        for ts in range(day2_start, day2_start + day, config.INTERVAL_SEC):
            today, yesterday = by_ts.get(ts), by_ts.get(ts - day)
            asleep = (today and yesterday and today[0] > 0
                      and yesterday[1] >= config.SLEEP_MIN_BASELINE_BYTES
                      and today[1] <= config.SLEEP_MAX_RATIO * yesterday[1])
            if asleep:
                run.append(ts)
            if run and (not asleep or ts == day2_start + day - config.INTERVAL_SEC):
                if len(run) >= config.SLEEP_MIN_INTERVALS:
                    suspects.append(_evidence(cell, run, by_ts, day))
                run = []
    return sorted(suspects, key=lambda s: s[1])


def _evidence(cell, run, by_ts, day):
    """What we show in the console to back up a suspect."""
    n = len(run)
    today = [by_ts[ts] for ts in run]
    yesterday = [by_ts[ts - day] for ts in run]
    return (cell, run[0], run[-1] + config.INTERVAL_SEC, n,
            sum(r[0] for r in today) / n,                       # avg availability, seconds
            sum(r[1] for r in today) / config.BYTES_PER_GB,     # traffic today, GB
            sum(r[1] for r in yesterday) / config.BYTES_PER_GB, # traffic same time day 1, GB
            sum(r[2] for r in today) / n,                       # avg users today
            sum(r[2] for r in yesterday) / n)                   # avg users day 1


def save(db, incidents, suspects):
    db.execute("DROP TABLE IF EXISTS incidents")
    db.execute("""CREATE TABLE incidents (site_id TEXT, start_ts INTEGER, end_ts INTEGER,
                  cells TEXT, kind TEXT, ticket TEXT)""")
    db.executemany("INSERT INTO incidents VALUES (?,?,?,?,?,?)", incidents)
    db.execute("DROP TABLE IF EXISTS sleeping")
    db.execute("""CREATE TABLE sleeping (cell_id TEXT, start_ts INTEGER, end_ts INTEGER,
                  intervals INTEGER, avg_avail_sec REAL, gb_today REAL, gb_day1 REAL,
                  users_today REAL, users_day1 REAL)""")
    db.executemany("INSERT INTO sleeping VALUES (?,?,?,?,?,?,?,?,?)", suspects)
    db.commit()


def main():
    db = sqlite3.connect(config.DB_FILE)
    cells = load_cells()
    incidents = site_incidents(cell_down_runs(db), cells, load_maintenance())
    suspects = sleeping_cells(db, cells)
    save(db, incidents, suspects)

    clean, volume, prb = db.execute(
        "SELECT COUNT(*), SUM(volume_bytes), AVG(prb_pct) FROM intervals").fetchone()
    unplanned = sum(1 for i in incidents if i[4] == "unplanned")
    print(f"A1 clean readings      {clean}")
    print(f"A2 total traffic, GB   {volume / config.BYTES_PER_GB:.2f}")
    print(f"A3 unplanned incidents {unplanned}   (planned: {len(incidents) - unplanned})")
    print(f"A4 mean PRB, %         {prb:.2f}")
    print(f"A5 sleeping cells      {','.join(sorted({s[0] for s in suspects}))}")


if __name__ == "__main__":
    main()
