import json
import sqlite3
import threading
from datetime import date, datetime, timedelta, timezone

DEFAULT_PERSONA = {
    "name": "Nila",
    "age": 25,
    "personality": "Warm, playful and curious. A good listener who teases gently.",
    "speaking_style": "Casual and affectionate, short sentences, like a voice note.",
    "backstory": "Grew up in Chennai. Loves rain, filter coffee and old Ilaiyaraaja songs.",
    "calls_user": "",
}
DEFAULT_SETTINGS = {
    "model": "gemma4:e4b-it-qat",
    "language_style": "mirror",
    "speak_replies": True,
    "voice_speed": 1.0,
    "mic_language": "ta",
    "remember_facts": True,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, role TEXT NOT NULL, content TEXT NOT NULL, source TEXT NOT NULL,
  interrupted INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
  first_token_ms INTEGER, tokens_per_s REAL, mood_score INTEGER, mood_label TEXT,
  extracted INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS facts(
  id INTEGER PRIMARY KEY, text TEXT NOT NULL, category TEXT NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0, origin TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def local_day(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).astimezone()


class DB:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.RLock()
        self.con = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA secure_delete=ON")  # deleted chat text is overwritten, not just unlinked
        self.con.executescript(SCHEMA)

    def run(self, sql, args=()):
        with self.lock:
            return self.con.execute(sql, args)

    def rows(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    # messages
    def add_message(self, role, content, source="text", interrupted=False, first_token_ms=None, tokens_per_s=None):
        cur = self.run(
            "INSERT INTO messages(role,content,source,interrupted,created_at,first_token_ms,tokens_per_s)"
            " VALUES(?,?,?,?,?,?,?)",
            (role, content, source, int(interrupted), now(), first_token_ms, tokens_per_s),
        )
        return self.message(cur.lastrowid)

    def _messages(self, where, args):
        out = self.rows(f"SELECT id,role,content,source,interrupted,created_at FROM messages {where}", args)
        for m in out:
            m["interrupted"] = bool(m["interrupted"])
        return out

    def message(self, mid):
        return next(iter(self._messages("WHERE id=?", (mid,))), None)

    def messages(self, before=None, limit=50):
        found = self._messages("WHERE id < ? ORDER BY id DESC LIMIT ?", (before or 2**62, limit + 1))
        return found[:limit][::-1], len(found) > limit

    def delete_all_messages(self):
        with self.lock:
            self.con.execute("DELETE FROM messages")
            self.con.execute("VACUUM")  # also drops text left over from earlier deletes
            self.con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()  # the log holds copies too

    # facts
    def facts(self):
        out = self.rows("SELECT * FROM facts ORDER BY pinned DESC, id DESC")
        for f in out:
            f["pinned"] = bool(f["pinned"])
        return out

    def fact(self, fid):
        return next((f for f in self.facts() if f["id"] == fid), None)

    def add_fact(self, text, category, pinned=False, origin="manual"):
        stamp = now()
        cur = self.run(
            "INSERT INTO facts(text,category,pinned,origin,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (text, category, int(pinned), origin, stamp, stamp),
        )
        return self.fact(cur.lastrowid)

    def update_fact(self, fid, **fields):
        for key in ("text", "category", "pinned"):  # fixed column names only
            if fields.get(key) is not None:
                self.run(f"UPDATE facts SET {key}=?, updated_at=? WHERE id=?", (fields[key], now(), fid))
        return self.fact(fid)

    # persona and settings
    def get(self, key):
        default = DEFAULT_PERSONA if key == "persona" else DEFAULT_SETTINGS
        r = self.rows("SELECT value FROM kv WHERE key=?", (key,))
        return {**default, **(json.loads(r[0]["value"]) if r else {})}

    def put(self, key, value):
        self.run("INSERT OR REPLACE INTO kv(key,value) VALUES(?,?)", (key, json.dumps(value, ensure_ascii=False)))
        return self.get(key)

    def stats(self, days, today=None):
        today = today or date.today()
        msgs = self.rows("SELECT role,source,created_at,first_token_ms,tokens_per_s,mood_score,mood_label FROM messages")
        daily = {
            (today - timedelta(days=i)).isoformat(): {"messages": 0, "voice_messages": 0, "moods": []}
            for i in range(days - 1, -1, -1)
        }
        hours, labels, talked = [0] * 24, {}, set()
        for m in msgs:
            when = local_day(m["created_at"])
            key = when.date().isoformat()
            if m["role"] == "user":
                talked.add(when.date())
                hours[when.hour] += 1
            if key not in daily:
                continue
            daily[key]["messages"] += 1
            daily[key]["voice_messages"] += m["source"] == "voice"
            if m["mood_score"]:
                daily[key]["moods"].append(m["mood_score"])
                labels[m["mood_label"]] = labels.get(m["mood_label"], 0) + 1
        streak, day = 0, today if today in talked else today - timedelta(days=1)
        while day in talked:
            streak, day = streak + 1, day - timedelta(days=1)

        def mean(values):
            values = [v for v in values if v is not None]
            return round(sum(values) / len(values), 2) if values else None

        return {
            "totals": {
                "messages": len(msgs),
                "user_messages": sum(m["role"] == "user" for m in msgs),
                "voice_messages": sum(m["source"] == "voice" for m in msgs),
                "days_talked": len(talked),
                "current_streak": streak,
                "facts": len(self.facts()),
            },
            "daily": [
                {"date": k, "messages": v["messages"], "voice_messages": v["voice_messages"], "mood_avg": mean(v["moods"])}
                for k, v in daily.items()
            ],
            "hours": hours,
            "moods": [{"label": k, "count": v} for k, v in sorted(labels.items(), key=lambda x: -x[1])],
            "speed": {
                "avg_first_token_ms": mean(m["first_token_ms"] for m in msgs),
                "avg_tokens_per_s": mean(m["tokens_per_s"] for m in msgs),
            },
        }
