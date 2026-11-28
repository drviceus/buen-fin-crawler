"""Persistent, local, conservative store access guard. No external services."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import time

DB_PATH = Path(__file__).resolve().parents[1] / ".buen-fin-local" / "access.sqlite3"
MIN_GAP = 5.0
WINDOW = 3600
MAX_NAVIGATIONS = 20
LEASE = 120
NETWORK_COOLDOWN = 1800
TTL = {"search": 900, "detail": 600}
STORES = ("amazon", "mercadolibre", "liverpool", "walmart", "palacio")

class StoreGuard:
    def __init__(self, path=DB_PATH, clock=time.time, sleep=time.sleep):
        self.path = Path(path)
        self.clock, self.sleep = clock, sleep
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Keep this database local; no HTML, cookies, credentials, or headers.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with self.tx() as c:
            c.execute("CREATE TABLE IF NOT EXISTS store (name TEXT PRIMARY KEY, pause_until REAL, reason TEXT, lease_until REAL NOT NULL DEFAULT 0)")
            c.execute("CREATE TABLE IF NOT EXISTS navigation (store TEXT, at REAL)")
            c.execute("CREATE INDEX IF NOT EXISTS navigation_store_at ON navigation(store, at)")
            c.execute("CREATE TABLE IF NOT EXISTS cache (store TEXT, stage TEXT, key TEXT, at REAL, payload TEXT, PRIMARY KEY(store,stage,key))")
            c.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY)")
            # Preserve the known Amazon incident on first installation.
            if c.execute("INSERT OR IGNORE INTO meta VALUES ('initial_incident_review')").rowcount:
                c.execute("INSERT OR IGNORE INTO store(name,pause_until,reason) VALUES ('amazon',NULL,'Previous connection incident; manual review required')")
            now = self.clock()
            c.execute("DELETE FROM navigation WHERE at < ?", (now-WINDOW,))
            c.execute("DELETE FROM cache WHERE at < ?", (now-max(TTL.values()),))

    @contextmanager
    def tx(self):
        c = sqlite3.connect(str(self.path), timeout=5, isolation_level=None)
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def cached(self, store, stage, key):
        with self.tx() as c:
            row = c.execute("SELECT at,payload FROM cache WHERE store=? AND stage=? AND key=?", (store,stage,key)).fetchone()
        if row and 0 <= self.clock()-row[0] < TTL[stage]:
            return json.loads(row[1]), self.clock()-row[0]
        return None

    def save(self, store, stage, key, payload):
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?,?,?)", (store,stage,key,self.clock(),json.dumps(payload,ensure_ascii=False,allow_nan=False)))

    def acquire(self, store):
        """Reserve one top-level navigation before opening any website."""
        for _ in range(2):
            now = self.clock()
            with self.tx() as c:
                c.execute("INSERT OR IGNORE INTO store(name) VALUES (?)", (store,))
                pause, reason, lease = c.execute("SELECT pause_until,reason,lease_until FROM store WHERE name=?", (store,)).fetchone()
                if reason and (pause is None or pause > now):
                    return {"result":"paused","reason":reason,"resume_at_epoch":pause}
                if lease > now:
                    return {"result":"busy","reason":"Another navigation is in progress"}
                count, last = c.execute("SELECT count(*),max(at) FROM navigation WHERE store=? AND at>?", (store,now-WINDOW)).fetchone()
                if count >= MAX_NAVIGATIONS:
                    return {"result":"rate_limited","reason":"Hourly navigation budget reached"}
                delay = max(0, MIN_GAP-(now-last)) if last is not None else 0
                if not delay:
                    c.execute("INSERT INTO navigation VALUES (?,?)", (store,now))
                    c.execute("UPDATE store SET lease_until=? WHERE name=?", (now+LEASE,store))
                    return None
            self.sleep(delay)
        return {"result":"rate_limited","reason":"Minimum interval not reached"}

    def finish(self, store, event):
        result = event.get("result")
        status = event.get("status")
        with self.tx() as c:
            c.execute("UPDATE store SET lease_until=0 WHERE name=?", (store,))
            if result == "blocked" or status in (401,403,429):
                c.execute("UPDATE store SET pause_until=NULL,reason=? WHERE name=?", ("Access restriction: "+str(event.get("reason",status))[:200],store))
            elif result == "network_error" or (isinstance(status,int) and status>=500):
                c.execute("UPDATE store SET pause_until=?,reason=? WHERE name=? AND NOT (reason IS NOT NULL AND pause_until IS NULL)", (self.clock()+NETWORK_COOLDOWN,"Connectivity or server error",store))

    def pause(self, store):
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO store(name) VALUES (?)", (store,))
            c.execute("UPDATE store SET pause_until=NULL,reason='Manual pause' WHERE name=?", (store,))

    def resume(self, store):
        with self.tx() as c:
            row = c.execute("SELECT lease_until FROM store WHERE name=?", (store,)).fetchone()
            if row and row[0]>self.clock():
                raise RuntimeError("Navigation in progress")
            c.execute("UPDATE store SET pause_until=NULL,reason=NULL WHERE name=?", (store,))
            # Do not reset rate limits or erase history.

    def status(self):
        now = self.clock()
        with self.tx() as c:
            rows = c.execute("SELECT name,pause_until,reason,lease_until FROM store ORDER BY name").fetchall()
            counts = dict(c.execute("SELECT store,count(*) FROM navigation WHERE at>? GROUP BY store",(now-WINDOW,)).fetchall())
            cached = dict(c.execute("SELECT stage,count(*) FROM cache WHERE (stage='search' AND at>?) OR (stage='detail' AND at>?) GROUP BY stage",(now-TTL["search"],now-TTL["detail"])).fetchall())
        return {"stores":{s:{"paused":bool(reason and (until is None or until>now)), "reason":reason,"resume_at_epoch":until,"busy":lease>now,"navigations_last_hour":counts.get(s,0)} for s,until,reason,lease in rows}, "cache_entries":cached,"policy":{"minimum_gap_seconds":MIN_GAP,"hourly_navigation_limit":MAX_NAVIGATIONS,"network_cooldown_seconds":NETWORK_COOLDOWN,"cache_ttl_seconds":TTL}}

def main():
    p=argparse.ArgumentParser(description="Local store access status; no network requests")
    action=p.add_mutually_exclusive_group(required=True)
    action.add_argument("--status",action="store_true")
    action.add_argument("--pause",choices=STORES)
    action.add_argument("--resume",choices=STORES)
    p.add_argument("--confirm-authorized-access",action="store_true")
    a=p.parse_args()
    if a.resume and not a.confirm_authorized_access:
        p.error("Only resume after reviewing store permissions and resolving access issues.")
    g=StoreGuard()
    if a.pause: g.pause(a.pause)
    if a.resume: g.resume(a.resume)
    print(json.dumps(g.status(),ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
