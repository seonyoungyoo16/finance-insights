"""Local participation journal and an authenticated, one-way TickTick Local outbox."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import re
import sqlite3
from threading import Event, Lock, RLock, Thread
from time import time
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .contest_sources import SEOUL

STATUSES = {"undecided": "미정", "participating": "참가 예정", "submitted": "제출 완료", "declined": "불참"}


def urls_of(row):
    return list(dict.fromkeys([item["url"] for item in (row.get("sourceLinks") or []) if item.get("url")] + ([row["sourceUrl"]] if row.get("sourceUrl") else [])))


def deadline_of(row):
    if row.get("closesAt"):
        value = datetime.fromisoformat(row["closesAt"]).astimezone(SEOUL)
        return {"date": value.date().isoformat(), "time": value.strftime("%H:%M")}
    return {"date": row.get("end") or "", "time": ""}


def settings(status, preparation_start="", work_minutes=60, row=None):
    if not isinstance(status, str) or status not in STATUSES or isinstance(work_minutes, bool) or not isinstance(work_minutes, int) or not 5 <= work_minutes <= 480:
        raise ValueError("참가 상태와 예상 작업 시간(5~480분)을 확인해 주세요.")
    if not isinstance(preparation_start, str):
        raise ValueError("준비 시작 일시를 확인해 주세요.")
    preparation = None
    if preparation_start:
        if not isinstance(preparation_start, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", preparation_start):
            raise ValueError("준비 시작 일시를 확인해 주세요.")
        start = datetime.fromisoformat(preparation_start).replace(tzinfo=SEOUL)
        preparation = {"date": start.date().isoformat(), "time": start.strftime("%H:%M"), "workMinutes": work_minutes}
        deadline = deadline_of(row or {})
        if deadline["date"] and status in {"participating", "submitted"}:
            closes = datetime.fromisoformat(f"{deadline['date']}T{deadline['time'] or '23:59'}").replace(tzinfo=SEOUL)
            if start + timedelta(minutes=ceil(work_minutes / .6)) > closes:
                raise ValueError("여유 시간을 포함한 준비 일정이 마감을 넘습니다.")
    return {"status": status, "preparationStart": preparation_start, "workMinutes": work_minutes, "preparation": preparation}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise OSError("Local integration must not redirect")


class TickTickClient:
    def __init__(self, profile=None):
        self.profile = Path(profile) if profile else Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming")) / "TickTick Local"
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def request(self, path, payload=None):
        raw = (self.profile / "contest-sync.json").read_bytes()
        if len(raw) > 4096:
            raise ValueError("Invalid local connection")
        info = json.loads(raw)
        if info.get("version") != 1 or isinstance(info.get("port"), bool) or not isinstance(info.get("port"), int) or not 1 <= info["port"] <= 65535 or not re.fullmatch(r"[a-f0-9]{64}", info.get("token", "")):
            raise ValueError("Invalid local connection")
        request = Request(f"http://127.0.0.1:{info['port']}{path}", data=json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None,
                          headers={"Content-Type": "application/json", "Authorization": "Bearer " + info["token"]})
        with self.opener.open(request, timeout=20 if payload else 2) as response:
            raw = response.read(64 * 1024 + 1)
        if len(raw) > 64 * 1024:
            raise ValueError("Invalid local response")
        return json.loads(raw)

    def status(self):
        result = self.request("/v1/status")
        if result.get("service") != "ticktick-local-contest-sync" or result.get("version") != 1:
            raise ValueError("Unexpected local service")

    def send(self, payload):
        result = self.request("/v1/contest-sync", payload)
        if result.get("ok") is not True or result.get("key") != payload["key"] or result.get("revision") != payload["revision"] or not isinstance(result.get("taskIds"), list):
            raise ValueError("Unacknowledged local save")
        return result["taskIds"]


class ParticipationBoard:
    def __init__(self, directory, client=None):
        self.path = Path(directory) / "contest_participation.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock, self.sync_lock = RLock(), Lock()
        self.stop, self.wake = Event(), Event()
        self.thread, self.client = None, client or TickTickClient()
        self.connected, self.connection_checked = False, False
        with self.connection() as db:
            db.executescript("""PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS participation(key TEXT PRIMARY KEY,snapshot TEXT NOT NULL,settings TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1,synced_revision INTEGER NOT NULL DEFAULT 0,error TEXT,next_try REAL DEFAULT 0,task_ids TEXT DEFAULT '[]',updated REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS aliases(url TEXT PRIMARY KEY,key TEXT NOT NULL REFERENCES participation(key));""")

    @contextmanager
    def connection(self):
        with self.lock:
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            try:
                with db:
                    yield db
            finally:
                db.close()

    def _find(self, db, urls):
        if not urls:
            raise ValueError("공모전 원문 주소를 확인할 수 없습니다.")
        marks = ",".join("?" for _ in urls)
        return db.execute(f"SELECT DISTINCT participation.* FROM participation JOIN aliases USING(key) WHERE aliases.url IN ({marks}) ORDER BY updated DESC", urls).fetchall()

    def _public(self, row, urls=None):
        if row is None:
            return {"key": sha256((urls or [""])[0].encode()).hexdigest()[:32], "status": "undecided", "preparationStart": "", "workMinutes": 60, "revision": 0, "syncState": "none", "syncError": None}
        config = json.loads(row["settings"])
        return {"key": row["key"], **{k: config[k] for k in ("status", "preparationStart", "workMinutes")}, "revision": row["revision"],
                "syncState": "synced" if row["synced_revision"] == row["revision"] else "retry" if row["error"] else "pending", "syncError": row["error"]}

    def decorate(self, rows):
        with self.connection() as db:
            records = {row["key"]: row for row in db.execute("SELECT * FROM participation")}
            aliases = dict(db.execute("SELECT url,key FROM aliases"))
        output = []
        for row in rows:
            urls = urls_of(row)
            matches = [records[aliases[url]] for url in urls if url in aliases]
            record = max(matches, key=lambda r: r["updated"]) if matches else None
            output.append({**row, "participation": self._public(record, urls)} if record else dict(row))
        return output

    def save(self, row, status, preparation_start="", work_minutes=60):
        config = settings(status, preparation_start, work_minutes, row)
        urls = urls_of(row)
        snapshot = {k: row.get(k) for k in ("name", "source", "sourceUrl", "sourceLinks", "start", "end", "closesAt", "poster")}
        if not urls or not isinstance(snapshot["name"], str) or not snapshot["name"]:
            raise ValueError("공모전 이름과 원문을 확인해 주세요.")
        # The journal and outbox revision are committed together; URLs are durable aliases.
        with self.connection() as db:
            matches = self._find(db, urls)
            previous = matches[0] if matches else None
            key = previous["key"] if previous else sha256(urls[0].encode()).hexdigest()[:32]
            encoded, stored = json.dumps(config, ensure_ascii=False), json.dumps(snapshot, ensure_ascii=False)
            if previous and previous["settings"] == encoded and previous["snapshot"] == stored:
                db.execute("UPDATE participation SET next_try=0,error=NULL WHERE key=?", (key,))
            else:
                revision = previous["revision"] + 1 if previous else 1
                db.execute("INSERT INTO participation(key,snapshot,settings,revision,updated) VALUES(?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET snapshot=excluded.snapshot,settings=excluded.settings,revision=excluded.revision,error=NULL,next_try=0,updated=excluded.updated", (key, stored, encoded, revision, time()))
                if previous is None and status in {"undecided", "declined"}:
                    db.execute("UPDATE participation SET synced_revision=revision WHERE key=?", (key,))
            for other in matches[1:]:
                cancellation = {**json.loads(other["settings"]), "status": "undecided"}
                db.execute("UPDATE participation SET settings=?,revision=revision+1,next_try=0,error=NULL WHERE key=?", (json.dumps(cancellation, ensure_ascii=False), other["key"]))
                db.execute("UPDATE aliases SET key=? WHERE key=?", (key, other["key"]))
            for url in urls:
                db.execute("INSERT OR REPLACE INTO aliases VALUES(?,?)", (url, key))
            result = self._public(db.execute("SELECT * FROM participation WHERE key=?", (key,)).fetchone())
        self.wake.set()
        return result

    def record_for(self, url):
        with self.connection() as db:
            row = db.execute("SELECT snapshot FROM participation JOIN aliases USING(key) WHERE url=?", (url,)).fetchone()
            return json.loads(row[0]) if row else None

    def reconcile(self, rows):
        for row in rows:
            with self.connection() as db:
                matches = self._find(db, urls_of(row))
            if matches:
                config = json.loads(matches[0]["settings"])
                try:
                    self.save(row, config["status"], config["preparationStart"], config["workMinutes"])
                except ValueError:
                    # A changed deadline must still reach the journal; invalid preparation is removed.
                    self.save(row, config["status"], "", config["workMinutes"])

    def view(self):
        with self.connection() as db:
            rows = db.execute("SELECT * FROM participation ORDER BY updated DESC").fetchall()
        return {"connected": self.connected, "checked": self.connection_checked, "direction": "site-to-ticktick-local", "pending": sum(r["revision"] != r["synced_revision"] for r in rows),
                "records": [{"contest": json.loads(row["snapshot"]), **self._public(row)} for row in rows]}

    def retry(self):
        with self.connection() as db:
            db.execute("UPDATE participation SET synced_revision=0,next_try=0,error=NULL")
        self.wake.set()

    def sync_once(self):
        if not self.sync_lock.acquire(blocking=False):
            return
        try:
            try:
                self.client.status(); self.connected = True
            except (OSError, ValueError, KeyError, TypeError):
                self.connected = False
            self.connection_checked = True
            with self.connection() as db:
                pending = db.execute("SELECT * FROM participation WHERE revision!=synced_revision AND next_try<=? ORDER BY updated", (time(),)).fetchall()
            for row in pending:
                if self.stop.is_set():
                    return
                snapshot, config = json.loads(row["snapshot"]), json.loads(row["settings"])
                payload = {"key": row["key"], "revision": row["revision"], "status": config["status"], "name": snapshot["name"], "urls": urls_of(snapshot), "deadline": deadline_of(snapshot), "preparation": config["preparation"] if config["status"] in {"participating", "submitted"} else None}
                try:
                    ids = self.client.send(payload)
                    with self.connection() as db:
                        db.execute("UPDATE participation SET synced_revision=?,error=NULL,task_ids=?,next_try=0 WHERE key=? AND revision=?", (row["revision"], json.dumps(ids), row["key"], row["revision"]))
                    self.connected = True
                except (OSError, ValueError, KeyError, TypeError):
                    with self.connection() as db:
                        db.execute("UPDATE participation SET error=?,next_try=? WHERE key=? AND revision=?", ("TickTick Local 앱을 열고 다시 동기화해 주세요. 저장된 참가 설정은 유지됩니다.", time()+30, row["key"], row["revision"]))
                    self.connected = False
        finally:
            self.sync_lock.release()

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        def run():
            while not self.stop.is_set():
                try:
                    self.sync_once()
                except sqlite3.Error:
                    self.connected = False
                self.wake.wait(15); self.wake.clear()
        self.thread = Thread(target=run, daemon=True, name="contest-ticktick-sync"); self.thread.start()

    def close(self):
        self.stop.set(); self.wake.set()
        if self.thread:
            self.thread.join(timeout=2)
