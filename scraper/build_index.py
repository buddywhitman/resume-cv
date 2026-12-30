"""Build the feed's in-memory index outside the web server (docs/database.md, "The index is built once").

    python build_index.py                 # after each scrape, in the worker container (ops/edge-node/crontab)
    python build_index.py --if-needed     # during a deploy: only when the file there was written by other code

Reads every live role, writes the snapshot file the web servers load (feed_index.LiveIndex.adopt), and copies it to storage when
that is set up (blobs.py). A web server then needs a few seconds and no second index in memory; it builds one itself only when no
newer snapshot has come for a day."""
import json
import logging
import os
import sys
import time

log = logging.getLogger("build_index")


def current(path: str, max_age_s: float) -> bool:
    """Whether the snapshot there is one that this code reads and a server would still take."""
    import feed_index
    try:
        with open(path + ".json") as f:
            info = json.load(f)
        return info["key"] == feed_index.LiveIndex._code_key() and time.time() - float(info["built_at"]) < max_age_s and os.path.exists(path)
    except (OSError, ValueError, KeyError):
        return False


def main(if_needed: bool = False) -> int:
    os.environ["DASHBOARD_SCHEMA_INIT"] = "0"
    import blobs
    import dashboard
    import feed_index
    if if_needed and current(dashboard.FEED_INDEX_SNAPSHOT, dashboard.FEED_INDEX_SNAPSHOT_MAX_AGE_S):
        print("the snapshot is current")
        return 0
    pool = dashboard.read_db()
    if pool is None:
        log.error("no database")
        return 1
    live = feed_index.LiveIndex(pool, dashboard.parse_posted_at, snapshot_path=dashboard.FEED_INDEX_SNAPSHOT,
                                on_build=dashboard._warm_feed_index)       # so the server finds the tables made
    t0 = time.time()
    live.rebuild()
    if live.current is None or not live.current.n:
        log.error("no live roles read: the snapshot was left as it is")
        return 1
    sent = blobs.send_snapshot(dashboard.FEED_INDEX_SNAPSHOT)
    print(f"{live.current.n} rows in {time.time() - t0:.0f}s, stored {'here and remotely' if sent else 'here'}")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sys.exit(main("--if-needed" in sys.argv))
