"""The rules of the waiting line.

Everything about who is next lives in this file. It knows nothing about web
pages, so the rules can be tested on their own (see tests/test_line.py).

A ticket moves through these statuses:

    waiting -> called -> done
       ^         |
       +---------+   didn't come: back in line, a few spots down

A patient can also leave, and staff can remove a ticket or put one back.
"""

import secrets
import sqlite3
import time
from contextlib import contextmanager

HEAD_BACK_AT = 3      # tell people who stepped out to return at this many ahead
MISSED_MOVES_DOWN = 3  # someone who misses their call moves down this many spots
MAX_WAITING = 200     # stops one person from flooding the line

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id          INTEGER PRIMARY KEY,
    number      INTEGER NOT NULL,
    token       TEXT    NOT NULL UNIQUE,      -- secret part of the patient's link
    status      TEXT    NOT NULL DEFAULT 'waiting',
    spot        INTEGER NOT NULL,             -- order in line, smallest is next
    away        TEXT    NOT NULL DEFAULT '',  -- '', 'out' or 'break'
    alerted     INTEGER NOT NULL DEFAULT 0,   -- already told to head back?
    has_phone   INTEGER NOT NULL DEFAULT 1,
    room        TEXT,
    coming      INTEGER NOT NULL DEFAULT 0,   -- tapped "I'm coming"
    missed      INTEGER NOT NULL DEFAULT 0,
    joined_at   REAL    NOT NULL,
    called_at   REAL,
    finished_at REAL
);
CREATE TABLE IF NOT EXISTS messages (
    id     INTEGER PRIMARY KEY,
    number INTEGER NOT NULL,
    body   TEXT    NOT NULL,
    at     REAL    NOT NULL
);
"""


class LineError(Exception):
    """Something the person at the desk or the patient should be told."""


class Line:
    def __init__(self, path, rooms=("Room 1", "Room 2", "Room 3", "Room 4")):
        self.path = str(path)
        self.rooms = list(rooms)
        with self._db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def _db(self):
        """Open the database and save everything together, or nothing at all.

        BEGIN IMMEDIATE makes two taps at the same moment take turns, so two
        staff members can't call the same person twice.
        """
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            if db.in_transaction:
                db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    # ---- small helpers -------------------------------------------------

    @staticmethod
    def _waiting(db):
        return db.execute(
            "SELECT * FROM tickets WHERE status = 'waiting' ORDER BY spot, id"
        ).fetchall()

    @staticmethod
    def _get(db, ticket_id, *statuses):
        row = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        if row is None or (statuses and row["status"] not in statuses):
            raise LineError("That already changed. The screen now shows the latest line.")
        return row

    @staticmethod
    def _by_token(db, token):
        return db.execute("SELECT * FROM tickets WHERE token = ?", (token,)).fetchone()

    @staticmethod
    def _save_order(db, ids):
        for spot, ticket_id in enumerate(ids, start=1):
            db.execute("UPDATE tickets SET spot = ? WHERE id = ?", (spot, ticket_id))

    @staticmethod
    def _text(db, row, body):
        """Record the text message we would send. Nothing is really sent."""
        if row["has_phone"]:
            db.execute(
                "INSERT INTO messages (number, body, at) VALUES (?, ?, ?)",
                (row["number"], body, time.time()),
            )

    def _send_alerts(self, db):
        """Tell people who stepped out when it's time to come back."""
        for ahead, row in enumerate(self._waiting(db)):
            if row["alerted"] or not row["away"]:
                continue
            if row["away"] == "out" and ahead <= HEAD_BACK_AT:
                who = "You're next." if ahead == 0 else f"{people(ahead)} ahead of you."
                self._text(db, row, f"{who} Head back to the clinic now.")
            elif row["away"] == "break" and ahead == 0:
                self._text(db, row, "You're next. Come back to the waiting room now.")
            else:
                continue
            db.execute("UPDATE tickets SET alerted = 1 WHERE id = ?", (row["id"],))

    # ---- what patients can do ------------------------------------------

    def join(self, has_phone=True):
        """Take the next number. Returns the secret token for the patient's page."""
        with self._db() as db:
            waiting = self._waiting(db)
            if len(waiting) >= MAX_WAITING:
                raise LineError("The line is full. Please ask at the desk.")
            number = db.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM tickets").fetchone()[0]
            spot = waiting[-1]["spot"] + 1 if waiting else 1
            token = secrets.token_urlsafe(16)
            db.execute(
                "INSERT INTO tickets (number, token, spot, has_phone, joined_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (number, token, spot, int(has_phone), time.time()),
            )
            return token

    def step_out(self, token):
        with self._db() as db:
            row = self._patient_waiting(db, token)
            ahead = self._ahead(db, row["id"])
            # Near the front there is only time for a short break.
            away = "break" if ahead <= HEAD_BACK_AT else "out"
            alerted = int(ahead == 0)
            db.execute(
                "UPDATE tickets SET away = ?, alerted = ? WHERE id = ?",
                (away, alerted, row["id"]),
            )

    def come_back(self, token):
        with self._db() as db:
            row = self._patient_waiting(db, token)
            db.execute("UPDATE tickets SET away = '', alerted = 0 WHERE id = ?", (row["id"],))

    def coming(self, token):
        with self._db() as db:
            row = self._by_token(db, token)
            if row is None or row["status"] != "called":
                raise LineError("That already changed. This page now shows the latest.")
            db.execute("UPDATE tickets SET coming = 1 WHERE id = ?", (row["id"],))

    def leave(self, token):
        with self._db() as db:
            row = self._by_token(db, token)
            if row is None or row["status"] not in ("waiting", "called"):
                return
            self._finish(db, row, "left")

    def _patient_waiting(self, db, token):
        row = self._by_token(db, token)
        if row is None or row["status"] != "waiting":
            raise LineError("That already changed. This page now shows the latest.")
        return row

    def _ahead(self, db, ticket_id):
        return [r["id"] for r in self._waiting(db)].index(ticket_id)

    # ---- what staff can do ---------------------------------------------

    def call(self, room, ticket_id=None):
        """Call one person, or whoever is next. Returns their number."""
        with self._db() as db:
            if room not in self.rooms:
                raise LineError("Choose a room first.")
            busy = db.execute(
                "SELECT number FROM tickets WHERE status = 'called' AND room = ?", (room,)
            ).fetchone()
            if busy:
                raise LineError(f"{room} still has number {busy['number']}. Mark them done first.")
            if ticket_id is None:
                waiting = self._waiting(db)
                if not waiting:
                    raise LineError("Nobody is waiting.")
                row = waiting[0]
            else:
                row = self._get(db, ticket_id, "waiting")
            db.execute(
                "UPDATE tickets SET status = 'called', room = ?, called_at = ?, coming = 0"
                " WHERE id = ?",
                (room, time.time(), row["id"]),
            )
            self._text(db, row, f"It's your turn. Go to {room}.")
            self._send_alerts(db)
            return row["number"]

    def done(self, ticket_id):
        with self._db() as db:
            self._finish(db, self._get(db, ticket_id, "called"), "done")

    def remove(self, ticket_id):
        with self._db() as db:
            self._finish(db, self._get(db, ticket_id, "waiting"), "removed")

    def _finish(self, db, row, status):
        db.execute(
            "UPDATE tickets SET status = ?, finished_at = ?, away = '' WHERE id = ?",
            (status, time.time(), row["id"]),
        )
        self._send_alerts(db)

    def did_not_come(self, ticket_id):
        """They missed the call. Keep them in line, a few spots down."""
        with self._db() as db:
            row = self._get(db, ticket_id, "called")
            order = [r["id"] for r in self._waiting(db)]
            ahead = min(MISSED_MOVES_DOWN, len(order))
            order.insert(ahead, row["id"])
            db.execute(
                "UPDATE tickets SET status = 'waiting', room = NULL, called_at = NULL,"
                " coming = 0, missed = missed + 1, alerted = 1 WHERE id = ?",
                (row["id"],),
            )
            self._save_order(db, order)
            where = f"{people(ahead)} ahead of you" if ahead else "you're next"
            self._text(db, row, f"We called you, but you didn't come. You're still in line: {where}.")
            self._send_alerts(db)

    def put_back(self, ticket_id):
        """Undo a mistaken Done or Remove. They go to the front."""
        with self._db() as db:
            row = self._get(db, ticket_id, "done", "removed", "left")
            order = [row["id"]] + [r["id"] for r in self._waiting(db)]
            db.execute(
                "UPDATE tickets SET status = 'waiting', room = NULL, called_at = NULL,"
                " finished_at = NULL, coming = 0, away = '', alerted = 0 WHERE id = ?",
                (row["id"],),
            )
            self._save_order(db, order)

    def reset(self):
        with self._db() as db:
            db.execute("DELETE FROM tickets")
            db.execute("DELETE FROM messages")

    # ---- what each screen shows ----------------------------------------

    def patient_view(self, token):
        """Only this patient's own details. None if the ticket doesn't exist."""
        with self._db() as db:
            row = self._by_token(db, token)
            if row is None:
                return None
            ahead = self._ahead(db, row["id"]) if row["status"] == "waiting" else None
            return {
                "number": row["number"],
                "status": row["status"],
                "ahead": ahead,
                "away": row["away"],
                "head_back": row["status"] == "waiting"
                and (
                    (row["away"] == "out" and ahead <= HEAD_BACK_AT)
                    or (row["away"] == "break" and ahead == 0)
                ),
                "room": row["room"] if row["status"] == "called" else None,
                "coming": bool(row["coming"]),
                "missed": row["missed"],
            }

    def staff_view(self):
        now = time.time()

        def minutes(since):
            return int((now - since) // 60)

        with self._db() as db:
            called = db.execute(
                "SELECT * FROM tickets WHERE status = 'called' ORDER BY called_at"
            ).fetchall()
            finished = db.execute(
                "SELECT * FROM tickets WHERE status IN ('done', 'removed', 'left')"
                " ORDER BY finished_at DESC LIMIT 5"
            ).fetchall()
            messages = db.execute("SELECT * FROM messages ORDER BY id DESC LIMIT 6").fetchall()
            busy = {r["room"] for r in called}
            return {
                "waiting": [
                    {
                        "id": r["id"],
                        "number": r["number"],
                        "away": r["away"],
                        "has_phone": bool(r["has_phone"]),
                        "missed": r["missed"],
                        "minutes": minutes(r["joined_at"]),
                    }
                    for r in self._waiting(db)
                ],
                "called": [
                    {
                        "id": r["id"],
                        "number": r["number"],
                        "room": r["room"],
                        "coming": bool(r["coming"]),
                        "has_phone": bool(r["has_phone"]),
                        "minutes": minutes(r["called_at"]),
                    }
                    for r in called
                ],
                "finished": [
                    {"id": r["id"], "number": r["number"], "status": r["status"]} for r in finished
                ],
                "messages": [
                    {"id": m["id"], "number": m["number"], "body": m["body"]} for m in messages
                ],
                "rooms": [{"name": name, "busy": name in busy} for name in self.rooms],
            }

    def count_waiting(self):
        with self._db() as db:
            return len(self._waiting(db))


def people(count):
    return "1 person" if count == 1 else f"{count} people"
