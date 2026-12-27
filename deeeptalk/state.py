from datetime import datetime
import pytz

from .config import COLORS, MAX_MSG_LEN, MAX_USERNAME_LEN, TIMEZONE

# Single-worker in-memory presence, games, and session scoreboard
rooms = {}      # rooms[room] = { sid: {username, color, token, online} }
games = {}      # Alquerque: games[room] = { status, host, players, board, turn, captured, chain, winner }
ttt_games = {}  # Tic-Tac-Toe: ttt_games[room] = { status, host, players, board, turn, winner, win_line }
scores = {}     # scores[room] = { username: {wins, losses, draws} }


def get_room_scores(room):
    room_scores = scores.get(room, {})
    return sorted(
        [{"username": uname, **st} for uname, st in room_scores.items()],
        key=lambda x: (-x["wins"], -x["draws"], x["losses"], x["username"].lower()),
    )


def record_game_result(room, winner_name, loser_name=None, is_draw=False):
    if not room:
        return
    r = scores.setdefault(room, {})
    if is_draw:
        for name in (winner_name, loser_name):
            if name:
                st = r.setdefault(name, {"wins": 0, "losses": 0, "draws": 0})
                st["draws"] += 1
    else:
        if winner_name:
            st = r.setdefault(winner_name, {"wins": 0, "losses": 0, "draws": 0})
            st["wins"] += 1
        if loser_name:
            st = r.setdefault(loser_name, {"wins": 0, "losses": 0, "draws": 0})
            st["losses"] += 1


def get_member(room, sid):
    if not room or not sid:
        return None
    return rooms.get(room, {}).get(sid)


def room_users(room):
    return [
        {"sid": sid, "username": u["username"], "color": u["color"]}
        for sid, u in rooms.get(room, {}).items()
    ]


def pick_color(room):
    used = {u["color"] for u in rooms.get(room, {}).values()}
    for color in COLORS:
        if color not in used:
            return color
    return COLORS[0]


def now_ts():
    return datetime.now(pytz.timezone(TIMEZONE)).strftime("%H:%M")


def sanitize_reply(reply):
    if not isinstance(reply, dict):
        return None
    return {
        "id": str(reply.get("id", ""))[:128],
        "username": str(reply.get("username", ""))[:MAX_USERNAME_LEN],
        "kind": "image" if reply.get("kind") == "image" else "msg",
        "message": str(reply.get("message", ""))[:MAX_MSG_LEN],
        "image": reply.get("image") if reply.get("kind") == "image" else None,
    }
