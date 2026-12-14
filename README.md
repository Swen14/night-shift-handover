DGP1.eyJ2IjoxLCJyIjoiMjMyMDc2IiwibiI6IlN3ZW4gTGVtb3MiLCJzIjoxNzk3MjI3Njk1NjM5LCJhIjp7ImExIjoiMjczMjk2IiwiYTIiOiI2NTA2MC42MSIsImEzIjoiMTUiLCJhNCI6IjQyLjEwIiwiYTUiOiJNSDM0ODgtMyxNSDUxMjktMyxNSDU2NzAtMixNSDY1OTQtMyxNSDk2OTktMyIsImE2IjoiNjUwNjMuMTkiLCJhNyI6IjExIn0sInQiOnsiYTEiOls1NDM4ODcwLDU0NTYyODhdLCJhMiI6WzU0NjU5NDgsNTQ3NzM2N10sImEzIjpbNTQ4Mzk3MSw1NDg0NDQ4XSwiYTQiOls1NDkwOTYzLDcxMjQ2MzVdLCJhNSI6WzU1MDcxOTEsNTUwNzE5MV0sImE2IjpbNTUyOTE0MCw1NTI5MTQwXSwiYTciOls1NTMwNzAyLDU1MzA4NTBdfSwiY3IiOjM1OTYwNTIsImciOjcxMzk0NzF9.gqbmg8

**Live demo:** https://thunderous-cajeta-5efeb9.netlify.app/ (a static snapshot of the final results, after the change request).

# Night shift handover

This project shows what happened on a 480-cell mobile network over 48 hours. It streams `kpi_5min.csv` through a pipeline with several workers, detects incidents and sleeping cells, and shows the results on a web console.

## The console

**Overview.** The answers, then every incident marked planned or unplanned.

![Console overview](docs/overview.png)

**Sleeping-cell suspects, with evidence.** Each suspect is fully available but carried 0 GB with 0 users, while the same cell at the same time on day 1 carried 7–22 GB.

![Sleeping-cell suspects](docs/sleeping.png)

**Map of cells over time.** One row per cell, read left to right through the 48 hours. By default it shows only the 54 cells that had a problem: red is down, purple is sleeping, black is decommissioned. You can switch to all 480 cells, zoom to Day 1 or Day 2, filter by vendor or cluster, or search for a cell. Hovering shows details.

![Map of cells over time](docs/map.png)

**Click any cell** (in a table or on the map) **to see its traffic.** The chart shows day 2 (solid line) against the same time of day on day 1 (dashed), with the cell's state on each day underneath. Here MH5670-2 drops to zero while it is fully available, at a time when it is normally busy. A link like `/#cell=MH5670-2` opens a cell's chart directly.

![Cell traffic chart](docs/chart.png)

**Colours:** every colour is a CSS variable in one block at the top of `static/index.html`. The map and the chart read the same variables, so changing the look means editing only that block.

**How the page works:** one `view` object holds everything you can change on the map (which cells, day, vendor, cluster, selected cell). Every control changes `view` and calls `redraw()`. The chart reads one cell's readings from `/api/cell/<id>` and draws two SVG lines.

## How to run

You need Python 3.11 or newer.

1. Put your own `kpi_5min.csv`, `cells.csv`, `maintenance.csv` and `kpi_late.csv` into the `data/` folder. They are not in the repository, because they are made from your roll number.
2. Run these commands:

```
pip install -r requirements.txt
python pipeline.py --workers 4      # stream and clean the feed -> output/handover.db
python apply_late.py                # change request: merge kpi_late.csv (only touches changed cells)
python detect.py                    # incidents + sleeping cells, prints the answers
python app.py                       # console at http://localhost:5000
```

To see the numbers from before the change request, skip `apply_late.py` and set `MIN_DOWN_INTERVALS = 2` in `config.py`.

## How it works

| File | What it does |
|---|---|
| `config.py` | Every rule value in one place: buffer, GB size, incident length, IST offset, sleeping thresholds. |
| `reference.py` | Loads `cells.csv`, and `maintenance.csv` with its IST times converted to UTC. |
| `pipeline.py` | **Pipeline.** Reads the CSV one row at a time with `csv.reader`, so the whole file is never in memory. Each row goes to a worker process chosen by a hash of `cell_id`, so every reading of a cell goes to the same worker. Each worker keeps rows in a buffer for 2 hours (R2), keeps the highest `ingest_seq` per cell and interval (R1), and then, in time order, turns the running byte counter into per-interval volume (R3) and makes PRB a 0–100 percentage (R7). The main process saves the final rows into SQLite. |
| `apply_late.py` | **Change request.** Merges `kpi_late.csv` into the clean table and works out traffic again, but only for the cells it changed. It does not re-read the main feed. |
| `detect.py` | **Detection.** Finds incidents (R4–R6) and sleeping cells, saves them, and prints the answers. |
| `app.py` and `static/index.html` | **Console.** A Flask JSON API and one plain HTML/JS page with no framework and no login. |

**Why 2 hours of buffering is safe:** an interval becomes final when it is more than 2 hours older than the newest timestamp seen so far. A row is never more than 2 hours late (R2), so no duplicate can arrive after its interval is final. The pipeline counts any row that does arrive too late. On this data that count is 0.

## Results (my dataset)

| | Answer |
|---|---|
| A1 Clean readings | 273,296 (278,665 rows minus 5,369 duplicates) |
| A2 Total traffic | 65,060.61 GB |
| A3 Unplanned incidents | 15 (plus 8 planned, out of 9 approved windows) |
| A4 Mean PRB | 42.10 % |
| A5 Sleeping cells | MH3488-3, MH5129-3, MH5670-2, MH6594-3, MH9699-3 |
| A6 Total traffic after the change | 65,063.19 GB |
| A7 Unplanned incidents after the change | 11 (plus 8 planned) |

I checked A1, A2, A4, A6 and A7 with a second, independent script that loads everything into memory with no workers and shares no code with the pipeline. It gave the same numbers.

## What I found wrong in the dictionary

I profiled every column (ranges, blanks, types) before trusting the dictionary.

- **`prb_util`, the wrong line.** The dictionary says *"ALPHA and CHARLIE send a percentage. BRAVO sends a ratio from 0 to 1."* The data shows the opposite for two vendors. All **108 CHARLIE** cells never go above 1.0, so they send a 0–1 ratio. BRAVO cells go up to 99.5, so they send a percentage. The data wins: `config.PRB_FRACTION_VENDORS = {"CHARLIE"}`, and those values are multiplied by 100.

Other things the data showed:
- **Maintenance windows are in IST (UTC+05:30)** and the feed is in UTC. I convert the windows before comparing. Without this, the planned/unplanned split is wrong.
- **5,369 readings arrive twice**, never three times. The latest row arrives **115 minutes** after its interval, which is inside the 2-hour rule.
- **`prb_util` is blank in 1,397 rows.** Blanks are left out of the average (R7).
- **The 4 decommissioned cells** send no rows after `decommissioned_at`. They are never counted as down or sleeping, and the map shows them as decommissioned rather than missing.
- `ingest_seq` really does increase down the file, as the dictionary says. `avail_sec` is always between 0 and 300.
- One maintenance window (MH7728, CHG-83402) has no outage. Approved does not mean the work happened.

## Incident rules as implemented

- **Down** means `avail_sec == 0`. A missing row is not down, and it ends a run.
- **A cell incident** is 2 or more down intervals in a row. It ends at the end of its last down interval.
- **Site incidents:** incidents on the same site that overlap in time are merged into one.
- **Planned** means the whole incident is inside one approved window for that site (`window_start <= start` and `end <= window_end`). Everything else is unplanned.

## Sleeping-cell method

A sleeping cell says it is on but carries nothing at a time when it is normally busy. So I compare **each cell with itself**, not with a fixed number:

- For every day-2 interval, I look at the same cell at the **same time of day on day 1**.
- The interval is "asleep" if the cell is **available** (`avail_sec > 0`), day 1 at that time carried **at least 50 MB**, and today it carries **less than 5% of that**.
- A cell is a suspect when it is asleep for **6 or more intervals in a row** (30 minutes).

This method doesn't flag a cell that is quiet at the same time every day, because its day-1 baseline is quiet too. Several cells have about 71 zero-traffic intervals every night, and none of them are flagged.

The result is clear-cut. Five cells sleep for 24–50 intervals in a row, with **0 bytes and 0 connected users** while fully available. At the same times on day 1 they carried 7–22 GB and 29–73 users. With much looser thresholds (20% ratio, no minimum baseline) the same five still stand out, and the next candidate has only 5 intervals of reduced, not zero, traffic. The console shows this evidence for each suspect.

## Rows per second

Three runs each, on a 12-core laptop, timing from opening the file to the last row saved:

| Workers | Rows/sec |
|---|---|
| 1 | ~66,000 – 72,000 |
| 4 | ~99,000 – 105,000 |

4 workers are about 1.5× faster, not 4×. One main process reads the file and saves the results, so it becomes the limit once the workers share the cleaning work.

## What I cut

- **No geographic map.** `cells.csv` has no coordinates, so the "map" is a grid of cells over time: one row per cell and one square per 5 minutes. It opens on the cells with problems, because 480 rows at once are hard to read.
- **No live streaming to the browser.** The pipeline processes the file as a feed, and the console reads the final results.
- **SQLite instead of a database server**, to keep setup to one `pip install`.
- **The sleeping-cell method only checks day 2**, because day 1 is the baseline and the brief says the planted cells are on day 2.

## Change request

The change request had two parts:

1. **Late rows.** A collector was offline and later sent 100 rows, all more than 2 hours late. `apply_late.py` merges them without re-reading the 278,000-row feed:
   - For each late row, it looks up that cell and interval in the clean table. R1 still applies: the row goes in only if it **fills a gap** (72 rows) or has a **higher `ingest_seq`** (28 rows). None were ignored.
   - A row added in the middle changes the traffic of the next interval too, so traffic is worked out again in time order, **only for the 34 cells that changed**. It uses the same `traffic()` function as the pipeline, so the rule lives in one place. This is why the clean table now also stores the raw `dl_bytes_total` counter.
2. **New rule.** An incident now needs **3** down intervals in a row. This was a one-line edit in `config.py` (`MIN_DOWN_INTERVALS = 3`).

**What changed:**
- Readings: 273,296 → **273,368** (72 gaps filled).
- Traffic: 65,060.61 → **65,063.19 GB**. Some of the extra traffic comes from MH1706's counter restarting after its outage.
- Unplanned incidents: 15 → **11**. The 3-interval rule removes 5 short (2-interval) incidents. The late rows add **one new incident: the whole MH1706 site was down from 08:55 to 09:30 UTC on 12-08**. We could not see it before, because that collector's rows were missing.
- Sleeping cells and mean PRB did not change.
