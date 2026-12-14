"""Step 1 - Pipeline.

Reads kpi_5min.csv one row at a time, as if it were a live feed, and cleans it
with N worker processes. The clean result (one row per cell per interval) is
saved to SQLite for the detection step and the console.

    python pipeline.py --workers 4

How the work is split: every row of a cell goes to the same worker (picked by a
hash of cell_id), so that worker sees all of that cell's readings and can work
out traffic in time order.
"""
import argparse
import csv
import queue
import sqlite3
import time
import zlib
from multiprocessing import Process, Queue

import config
from reference import load_cells, to_epoch


class CellCleaner:
    """Cleans the rows for the cells that one worker owns."""

    def __init__(self, vendors):
        self.vendors = vendors          # cell_id -> vendor
        self.pending = {}               # (cell_id, ts) -> best row so far, waiting out the 2 h buffer
        self.last_counter = {}          # cell_id -> last dl_bytes_total, in time order
        self.closed_before = 0          # intervals before this time are final
        self.too_late = 0               # rows that came after their interval was final

    def add(self, raw):
        """raw = one CSV row as a list of strings."""
        seq, ts, cell, dl, prb, rrc, drops, attempts, avail = raw
        row = (int(seq), to_epoch(ts), cell, int(dl), float(prb) if prb else None,
               int(rrc), int(drops), int(attempts), int(avail))
        if row[1] < self.closed_before:
            self.too_late += 1
            return
        key = (cell, row[1])
        best = self.pending.get(key)
        if best is None or row[0] > best[0]:        # R1: highest ingest_seq wins
            self.pending[key] = row

    def close(self, before):
        """Finalise every interval that started before `before`, in time order."""
        ready = sorted((k for k in self.pending if k[1] < before), key=lambda k: k[1])
        out = []
        for key in ready:
            seq, ts, cell, dl, prb, rrc, drops, attempts, avail = self.pending.pop(key)
            out.append((cell, ts, avail, int(avail == 0), self._volume(cell, dl),
                        self._prb_percent(cell, prb), rrc, drops, attempts, seq))
        self.closed_before = max(self.closed_before, before)
        return out

    def _volume(self, cell, counter):
        """R3: traffic in this interval from the running byte counter."""
        previous = self.last_counter.get(cell)
        self.last_counter[cell] = counter
        if previous is None:
            return 0                    # first reading counts as zero
        if counter < previous:
            return counter              # counter went down: the cell restarted
        return counter - previous

    def _prb_percent(self, cell, prb):
        """R7: always a percentage 0-100. Empty stays empty."""
        if prb is not None and self.vendors.get(cell) in config.PRB_FRACTION_VENDORS:
            return prb * 100
        return prb


def worker(inbox, outbox, vendors):
    """Runs in its own process. Gets batches of rows, sends back final rows."""
    cleaner = CellCleaner(vendors)
    while True:
        message = inbox.get()
        if message is None:                          # end of feed: flush everything
            outbox.put((cleaner.close(float("inf")), cleaner.too_late))
            return
        rows, newest_ts = message
        for raw in rows:
            cleaner.add(raw)
        # R2: a row is at most 2 h late, so anything older than (newest - 2 h) is final.
        outbox.put((cleaner.close(to_epoch(newest_ts) - config.LATE_BUFFER_SEC), 0))


def open_db():
    config.DB_FILE.parent.mkdir(exist_ok=True)
    config.DB_FILE.unlink(missing_ok=True)
    db = sqlite3.connect(config.DB_FILE)
    db.execute("""CREATE TABLE intervals (
        cell_id TEXT, ts INTEGER, avail_sec INTEGER, down INTEGER, volume_bytes INTEGER,
        prb_pct REAL, rrc_conn INTEGER, drop_calls INTEGER, call_attempts INTEGER,
        ingest_seq INTEGER, PRIMARY KEY (cell_id, ts))""")
    return db


def run(workers):
    vendors = {cell_id: c["vendor"] for cell_id, c in load_cells().items()}
    inboxes = [Queue() for _ in range(workers)]
    outbox = Queue()
    procs = [Process(target=worker, args=(inboxes[i], outbox, vendors)) for i in range(workers)]
    for p in procs:
        p.start()

    db = open_db()
    batches = [[] for _ in range(workers)]
    newest_ts = ""                      # ISO strings in one format sort correctly as text
    sent = received = rows_in = rows_out = too_late = 0

    def save(message):
        nonlocal received, rows_out, too_late
        final_rows, late = message
        db.executemany("INSERT INTO intervals VALUES (?,?,?,?,?,?,?,?,?,?)", final_rows)
        received += 1
        rows_out += len(final_rows)
        too_late += late

    start = time.perf_counter()
    with open(config.KPI_FILE, newline="") as f:
        reader = csv.reader(f)
        next(reader)                                    # skip header
        for raw in reader:                              # one row at a time
            rows_in += 1
            newest_ts = max(newest_ts, raw[1])
            w = zlib.crc32(raw[2].encode()) % workers   # same cell -> same worker
            batches[w].append(raw)
            if len(batches[w]) >= config.BATCH_SIZE:
                inboxes[w].put((batches[w], newest_ts))
                batches[w] = []
                sent += 1
                while True:                             # save results as they arrive
                    try:
                        save(outbox.get_nowait())
                    except queue.Empty:
                        break

    for w in range(workers):                            # send what is left, then stop
        if batches[w]:
            inboxes[w].put((batches[w], newest_ts))
            sent += 1
        inboxes[w].put(None)
        sent += 1
    while received < sent:
        save(outbox.get())
    for p in procs:
        p.join()
    db.commit()
    seconds = time.perf_counter() - start
    db.close()

    print(f"workers={workers}  rows read={rows_in:,}  clean rows={rows_out:,}  "
          f"duplicates removed={rows_in - rows_out - too_late:,}  too late={too_late}")
    print(f"time={seconds:.2f}s  speed={rows_in / seconds:,.0f} rows/sec")
    return rows_in / seconds


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Stream and clean kpi_5min.csv")
    parser.add_argument("--workers", type=int, default=4)
    run(parser.parse_args().workers)
