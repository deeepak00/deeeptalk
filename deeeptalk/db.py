from contextlib import closing
import json
import sqlite3
import time

from .config import DB_PATH, MAX_HISTORY, MAX_STROKES


def get_db_connection(db_path=None):
    conn = sqlite3.connect(db_path or DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA temp_store=MEMORY")
    return conn


def init_db(db_path=None):
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                room TEXT,
                kind TEXT,
                sid TEXT,
                username TEXT,
                sender_token TEXT,
                message TEXT,
                image TEXT,
                color TEXT,
                ts TEXT,
                reply_to TEXT,
                reactions TEXT,
                read_by TEXT,
                created_at REAL,
                edited INTEGER DEFAULT 0
            )
        """)
        # Migrate existing databases created without newer columns
        cursor.execute("PRAGMA table_info(messages)")
        cols = {row["name"] for row in cursor.fetchall()}
        if "created_at" not in cols:
            cursor.execute("ALTER TABLE messages ADD COLUMN created_at REAL")
            cursor.execute("UPDATE messages SET created_at = rowid WHERE created_at IS NULL")
        if "edited" not in cols:
            cursor.execute("ALTER TABLE messages ADD COLUMN edited INTEGER DEFAULT 0")
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_room_created ON messages (room, created_at)"
        )
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS strokes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room TEXT,
                stroke_json TEXT
            )
        """)
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_strokes_room_id ON strokes (room, id)"
        )
        conn.commit()


# ── Messages ────────────────────────────────────────────────


def get_room_history(room, db_path=None):
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT * FROM (
                SELECT rowid AS _rid, * FROM messages
                WHERE room = ?
                ORDER BY COALESCE(created_at, rowid) DESC, rowid DESC
                LIMIT ?
            )
            ORDER BY COALESCE(created_at, _rid) ASC, _rid ASC
            """,
            (room, MAX_HISTORY),
        )
        rows = cursor.fetchall()

    msgs = []
    for r in rows:
        msgs.append({
            "id": r["id"],
            "kind": r["kind"],
            "sid": r["sid"],
            "username": r["username"],
            "sender_token": r["sender_token"],
            "message": r["message"],
            "image": r["image"],
            "color": r["color"],
            "ts": r["ts"],
            "replyTo": json.loads(r["reply_to"]) if r["reply_to"] else None,
            "reactions": json.loads(r["reactions"]) if r["reactions"] else {},
            "readBy": json.loads(r["read_by"]) if r["read_by"] else [],
            "edited": bool(r["edited"]) if "edited" in r.keys() else False,
        })
    return msgs


def save_message(room, msg, db_path=None):
    created_at = msg.get("created_at") or time.time()
    reply_to_json = json.dumps(msg.get("replyTo")) if msg.get("replyTo") else None
    reactions_json = json.dumps(msg.get("reactions", {}))
    read_by_json = json.dumps(msg.get("readBy", []))
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO messages (
                id, room, kind, sid, username, sender_token, message, image,
                color, ts, reply_to, reactions, read_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg["id"], room, msg["kind"], msg["sid"], msg["username"],
                msg.get("sender_token", ""), msg.get("message", ""), msg.get("image", ""),
                msg["color"], msg["ts"], reply_to_json, reactions_json, read_by_json, created_at,
            ),
        )
        cursor.execute(
            """
            DELETE FROM messages WHERE room = ? AND id NOT IN (
                SELECT id FROM messages
                WHERE room = ?
                ORDER BY COALESCE(created_at, rowid) DESC, rowid DESC
                LIMIT ?
            )
            """,
            (room, room, MAX_HISTORY),
        )
        conn.commit()


def toggle_message_reaction(room, msg_id, username, emoji, db_path=None):
    """One reaction per user per message: toggle off if same emoji, replace otherwise."""
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT reactions FROM messages WHERE room = ? AND id = ?",
            (room, msg_id),
        )
        row = cursor.fetchone()
        if not row:
            return None

        reactions = json.loads(row["reactions"]) if row["reactions"] else {}
        already_on_this = username in reactions.get(emoji, [])

        for e in list(reactions.keys()):
            if username in reactions[e]:
                reactions[e].remove(username)
            if not reactions[e]:
                del reactions[e]

        if not already_on_this:
            reactions.setdefault(emoji, []).append(username)

        cursor.execute(
            "UPDATE messages SET reactions = ? WHERE room = ? AND id = ?",
            (json.dumps(reactions), room, msg_id),
        )
        conn.commit()
    return reactions


def edit_message(room, msg_id, username, new_text, db_path=None):
    """Edit a text message owned by username. Returns True if updated."""
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE messages
            SET message = ?, edited = 1
            WHERE room = ? AND id = ? AND username = ? AND kind = 'msg'
            """,
            (new_text, room, msg_id, username),
        )
        updated = cursor.rowcount > 0
        if updated:
            conn.commit()
    return updated


def delete_message(room, msg_id, username, db_path=None):
    """Delete a message owned by username. Returns (deleted, image_url)."""
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT image FROM messages WHERE room = ? AND id = ? AND username = ?",
            (room, msg_id, username),
        )
        row = cursor.fetchone()
        if not row:
            return False, None
        img_url = row["image"]
        cursor.execute(
            "DELETE FROM messages WHERE room = ? AND id = ? AND username = ?",
            (room, msg_id, username),
        )
        deleted = cursor.rowcount > 0
        if deleted:
            conn.commit()
    return deleted, img_url


def mark_room_messages_read(room, username, db_path=None):
    updates = {}
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, read_by FROM messages WHERE room = ? AND username != ?",
            (room, username),
        )
        rows = cursor.fetchall()
        for r in rows:
            msg_id = r["id"]
            read_by = json.loads(r["read_by"]) if r["read_by"] else []
            if username not in read_by:
                read_by.append(username)
                cursor.execute(
                    "UPDATE messages SET read_by = ? WHERE room = ? AND id = ?",
                    (json.dumps(read_by), room, msg_id),
                )
                updates[msg_id] = read_by
        if updates:
            conn.commit()
    return updates


# ── Whiteboard Strokes ──────────────────────────────────────


def match_wbimage(stroke, stroke_id, src, by):
    tool = stroke.get("tool")
    if tool not in ("wbimage", "note"):
        return False
    if stroke_id and stroke.get("id"):
        return stroke.get("id") == stroke_id
    return tool == "wbimage" and stroke.get("src") == src and stroke.get("by") == by


def get_room_board(room, db_path=None):
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT stroke_json FROM strokes WHERE room = ? ORDER BY id ASC LIMIT ?",
            (room, MAX_STROKES),
        )
        rows = cursor.fetchall()
    return [json.loads(r["stroke_json"]) for r in rows]


def save_stroke(room, stroke, db_path=None):
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO strokes (room, stroke_json) VALUES (?, ?)",
            (room, json.dumps(stroke)),
        )
        cursor.execute(
            """
            DELETE FROM strokes WHERE room = ? AND id NOT IN (
                SELECT id FROM strokes WHERE room = ? ORDER BY id DESC LIMIT ?
            )
            """,
            (room, room, MAX_STROKES),
        )
        conn.commit()


def update_wbimage(room, stroke, db_path=None):
    stroke_id = stroke.get("id")
    src = stroke.get("src")
    by = stroke.get("by")
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, stroke_json FROM strokes WHERE room = ?", (room,))
        for r in cursor.fetchall():
            s = json.loads(r["stroke_json"])
            if match_wbimage(s, stroke_id, src, by):
                s["x"] = stroke["x"]
                s["y"] = stroke["y"]
                s["w"] = stroke["w"]
                s["h"] = stroke["h"]
                if s.get("tool") == "note":
                    if "txt" in stroke:
                        s["txt"] = str(stroke["txt"])[:500]
                    if "color" in stroke:
                        s["color"] = stroke["color"]
                cursor.execute(
                    "UPDATE strokes SET stroke_json = ? WHERE id = ?",
                    (json.dumps(s), r["id"]),
                )
                break
        conn.commit()


def update_wbnote_text(room, stroke_id, txt, color=None, db_path=None):
    if not stroke_id:
        return False
    updated = False
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, stroke_json FROM strokes WHERE room = ?", (room,))
        for r in cursor.fetchall():
            s = json.loads(r["stroke_json"])
            if s.get("tool") == "note" and s.get("id") == stroke_id:
                s["txt"] = str(txt)[:500]
                if color:
                    s["color"] = color
                cursor.execute(
                    "UPDATE strokes SET stroke_json = ? WHERE id = ?",
                    (json.dumps(s), r["id"]),
                )
                updated = True
                break
        if updated:
            conn.commit()
    return updated


def delete_wbimage(room, stroke_id, src, by, db_path=None):
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, stroke_json FROM strokes WHERE room = ?", (room,))
        for r in cursor.fetchall():
            s = json.loads(r["stroke_json"])
            if match_wbimage(s, stroke_id, src, by):
                cursor.execute("DELETE FROM strokes WHERE id = ?", (r["id"],))
                break
        conn.commit()


def clear_board(room, db_path=None):
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM strokes WHERE room = ?", (room,))
        conn.commit()


def undo_stroke(room, username, db_path=None):
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, stroke_json FROM strokes WHERE room = ? ORDER BY id DESC",
            (room,),
        )
        target_id = None
        for r in cursor.fetchall():
            stroke = json.loads(r["stroke_json"])
            if stroke.get("by") == username:
                target_id = r["id"]
                break
        if target_id is not None:
            cursor.execute("DELETE FROM strokes WHERE id = ?", (target_id,))
        conn.commit()


def delete_room_data(room, db_path=None):
    """Delete room messages/strokes and return local image URLs so callers can unlink them."""
    with closing(get_db_connection(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT image FROM messages WHERE room = ? AND image LIKE '/uploads/%'",
            (room,),
        )
        image_urls = [r["image"] for r in cursor.fetchall()]
        cursor.execute("DELETE FROM messages WHERE room = ?", (room,))
        cursor.execute("DELETE FROM strokes WHERE room = ?", (room,))
        conn.commit()
    return image_urls
