"""Step 3 - Console. A small web server over the results of detect.py.

    python app.py      then open http://localhost:5000
"""
import sqlite3

from flask import Flask, jsonify, send_from_directory

import config
from reference import load_cells

app = Flask(__name__, static_folder="static")


def query(sql, args=()):
    db = sqlite3.connect(config.DB_FILE)
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute(sql, args)]
    db.close()
    return rows


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/api/summary")
def summary():
    totals = query("SELECT COUNT(*) AS clean_readings, SUM(volume_bytes) AS bytes, "
                   "AVG(prb_pct) AS mean_prb FROM intervals")[0]
    kinds = {r["kind"]: r["n"] for r in query("SELECT kind, COUNT(*) AS n FROM incidents GROUP BY kind")}
    return jsonify(clean_readings=totals["clean_readings"],
                   total_gb=round(totals["bytes"] / config.BYTES_PER_GB, 2),
                   mean_prb=round(totals["mean_prb"], 2),
                   unplanned=kinds.get("unplanned", 0),
                   planned=kinds.get("planned", 0),
                   min_down=config.MIN_DOWN_INTERVALS,
                   sleeping=[r["cell_id"] for r in query("SELECT DISTINCT cell_id FROM sleeping ORDER BY cell_id")])


@app.get("/api/incidents")
def incidents():
    return jsonify(query("SELECT * FROM incidents ORDER BY start_ts"))


@app.get("/api/sleeping")
def sleeping():
    return jsonify(query("SELECT * FROM sleeping ORDER BY start_ts"))


@app.get("/api/cell/<cell_id>")
def cell(cell_id):
    """Every clean reading of one cell, for the traffic chart."""
    return jsonify(query("SELECT ts, volume_bytes, rrc_conn, avail_sec FROM intervals "
                         "WHERE cell_id = ? ORDER BY ts", (cell_id,)))


@app.get("/api/grid")
def grid():
    """One string per cell, one letter per 5-minute interval:
    u = up, d = down, p = partly available, s = sleeping, m = missing row, x = decommissioned."""
    first, last = query("SELECT MIN(ts) AS a, MAX(ts) AS b FROM intervals")[0].values()
    slots = (last - first) // config.INTERVAL_SEC + 1
    cells = load_cells()
    rows = {c: ["m"] * slots for c in cells}
    for c, info in cells.items():                       # silent after decommission is expected
        if info["decommissioned_at"]:
            start = max(0, (info["decommissioned_at"] - first) // config.INTERVAL_SEC)
            rows[c][start:] = ["x"] * (slots - start)
    for r in query("SELECT cell_id, ts, avail_sec FROM intervals"):
        i = (r["ts"] - first) // config.INTERVAL_SEC
        rows[r["cell_id"]][i] = "d" if r["avail_sec"] == 0 else "u" if r["avail_sec"] == 300 else "p"
    for s in query("SELECT cell_id, start_ts, end_ts FROM sleeping"):
        for ts in range(s["start_ts"], s["end_ts"], config.INTERVAL_SEC):
            rows[s["cell_id"]][(ts - first) // config.INTERVAL_SEC] = "s"
    order = sorted(cells, key=lambda c: (cells[c]["cluster"], c))
    return jsonify(first_ts=first, step=config.INTERVAL_SEC,
                   cells=[{"id": c, "vendor": cells[c]["vendor"], "cluster": cells[c]["cluster"],
                           "states": "".join(rows[c])} for c in order])


if __name__ == "__main__":
    app.run(port=5000)
