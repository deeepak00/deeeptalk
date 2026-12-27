import copy

from flask import request
from flask_socketio import emit, join_room

from ..alquerque import INIT_BOARD, check_winner, get_moves
from ..state import games, get_member, get_room_scores, record_game_result, ttt_games
from ..tictactoe import check_ttt_winner


def _record_alq_win(room, g, winner_role):
    p_win = next((p for p in g["players"] if p["role"] == winner_role), None)
    p_lose = next((p for p in g["players"] if p["role"] != winner_role), None)
    record_game_result(
        room,
        p_win["name"] if p_win else None,
        p_lose["name"] if p_lose else None,
    )


def _record_ttt_result(room, g, winner):
    px = next((p for p in g["players"] if p["role"] == "X"), None)
    po = next((p for p in g["players"] if p["role"] == "O"), None)
    if winner == "draw":
        record_game_result(
            room,
            px["name"] if px else None,
            po["name"] if po else None,
            is_draw=True,
        )
    elif winner == "X":
        record_game_result(room, px["name"] if px else None, po["name"] if po else None)
    elif winner == "O":
        record_game_result(room, po["name"] if po else None, px["name"] if px else None)


def register_game_events(socketio):
    def emit_scores(room):
        emit("scores_update", {"scores": get_room_scores(room)}, to=room)

    # ── Alquerque ───────────────────────────────────────────
    @socketio.on("alq_new_or_join")
    def on_alq_new_or_join(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        member = get_member(room, sid)
        if not room or not member:
            return
        uname = member["username"]
        join_room(room)

        if room not in games or games[room]["status"] == "finished":
            games[room] = {
                "status": "lobby",
                "host": sid,
                "players": [{"sid": sid, "name": uname, "role": "p1"}],
                "board": None,
                "turn": None,
                "captured": {"p1": 0, "p2": 0},
                "chain": None,
                "winner": None,
            }
        else:
            g = games[room]
            existing = next(
                (p for p in g["players"] if p["sid"] == sid or p["name"] == uname),
                None,
            )
            if existing:
                if g.get("host") == existing["sid"]:
                    g["host"] = sid
                existing["sid"] = sid
            elif len(g["players"]) < 2 and g["status"] == "lobby":
                g["players"].append({"sid": sid, "name": uname, "role": "p2"})
        emit("alq_state", games[room], to=room)

    @socketio.on("alq_new")
    def on_alq_new(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        member = get_member(room, sid)
        if not member:
            return
        if room in games and games[room]["status"] in ("lobby", "playing"):
            emit("alq_error", {"msg": "A game is already active"})
            return
        games[room] = {
            "status": "lobby",
            "host": sid,
            "players": [{"sid": sid, "name": member["username"], "role": "p1"}],
            "board": None,
            "turn": None,
            "captured": {"p1": 0, "p2": 0},
            "chain": None,
            "winner": None,
        }
        emit("alq_state", games[room], to=room)

    @socketio.on("alq_join")
    def on_alq_join(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        member = get_member(room, sid)
        if not member:
            return
        g = games.get(room)
        if not g or g["status"] != "lobby":
            return
        if any(p["sid"] == sid or p["name"] == member["username"] for p in g["players"]):
            return
        if len(g["players"]) >= 2:
            emit("alq_error", {"msg": "Game full"})
            return
        g["players"].append({"sid": sid, "name": member["username"], "role": "p2"})
        emit("alq_state", g, to=room)

    @socketio.on("alq_start")
    def on_alq_start(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        g = games.get(room)
        if not g or g["status"] != "lobby" or g["host"] != sid:
            return
        if len(g["players"]) < 2:
            emit("alq_error", {"msg": "Need 2 players"})
            return
        g.update({
            "status": "playing",
            "board": copy.copy(INIT_BOARD),
            "turn": "p1",
            "captured": {"p1": 0, "p2": 0},
            "chain": None,
            "winner": None,
        })
        emit("alq_state", g, to=room)

    @socketio.on("alq_move")
    def on_alq_move(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        fi, ti = data.get("from"), data.get("to")
        if not isinstance(fi, int) or not isinstance(ti, int) or not (0 <= fi < 25 and 0 <= ti < 25):
            return
        g = games.get(room)
        if not g or g["status"] != "playing":
            return
        turn = g["turn"]
        player = next((p for p in g["players"] if p["role"] == turn), None)
        if not player or player["sid"] != sid:
            return
        valid = get_moves(g["board"], fi, g["chain"])
        mv = next((m for m in valid if m["to"] == ti), None)
        if not mv:
            return
        b = g["board"]
        b[ti] = b[fi]
        b[fi] = None
        if mv["cap"] is not None:
            b[mv["cap"]] = None
            g["captured"][turn] += 1
            w = check_winner(b)
            if w:
                g["status"] = "finished"
                g["winner"] = w
                _record_alq_win(room, g, w)
                emit("alq_state", g, to=room)
                emit_scores(room)
                return
            chains = [m for m in get_moves(b, ti, ti) if m["type"] == "capture"]
            if chains:
                g["chain"] = ti
                emit("alq_state", g, to=room)
                return

        next_turn = "p2" if turn == "p1" else "p1"
        w = check_winner(b, next_player=next_turn)
        g["chain"] = None
        if w:
            g["status"] = "finished"
            g["winner"] = w
            _record_alq_win(room, g, w)
            emit("alq_state", g, to=room)
            emit_scores(room)
            return
        g["turn"] = next_turn
        emit("alq_state", g, to=room)

    @socketio.on("alq_stop_chain")
    def on_alq_stop_chain(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        g = games.get(room)
        if not g or g["status"] != "playing" or g["chain"] is None:
            return
        turn = g["turn"]
        player = next((p for p in g["players"] if p["role"] == turn), None)
        if not player or player["sid"] != sid:
            return
        next_turn = "p2" if turn == "p1" else "p1"
        w = check_winner(g["board"], next_player=next_turn)
        g["chain"] = None
        if w:
            g["status"] = "finished"
            g["winner"] = w
            _record_alq_win(room, g, w)
            emit("alq_state", g, to=room)
            emit_scores(room)
            return
        g["turn"] = next_turn
        emit("alq_state", g, to=room)

    @socketio.on("alq_resign")
    def on_alq_resign(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        g = games.get(room)
        if not g or g["status"] != "playing":
            return
        p = next((x for x in g["players"] if x["sid"] == sid), None)
        if not p:
            return
        g["status"] = "finished"
        g["winner"] = "p2" if p["role"] == "p1" else "p1"
        _record_alq_win(room, g, g["winner"])
        emit("alq_state", g, to=room)
        emit_scores(room)

    @socketio.on("alq_rematch")
    def on_alq_rematch(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        g = games.get(room)
        if not g or g["status"] != "finished" or len(g.get("players", [])) < 2:
            return
        if not any(p["sid"] == sid for p in g["players"]):
            emit("alq_error", {"msg": "Only players can start a rematch."})
            return
        # Swap p1/p2 roles for fairness
        p_old_1, p_old_2 = g["players"][0], g["players"][1]
        g["players"] = [
            {"sid": p_old_2["sid"], "name": p_old_2["name"], "role": "p1"},
            {"sid": p_old_1["sid"], "name": p_old_1["name"], "role": "p2"},
        ]
        g["host"] = g["players"][0]["sid"]
        g.update({
            "status": "playing",
            "board": copy.copy(INIT_BOARD),
            "turn": "p1",
            "captured": {"p1": 0, "p2": 0},
            "chain": None,
            "winner": None,
        })
        emit("alq_state", g, to=room)

    @socketio.on("alq_close")
    def on_alq_close(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        g = games.get(room)
        if not g:
            return
        is_player = any(p["sid"] == sid for p in g.get("players", []))
        if g["status"] == "lobby" and g.get("host") != sid:
            emit("alq_error", {"msg": "Only the host can cancel the lobby."})
            return
        if not is_player:
            emit("alq_error", {"msg": "Only players can close the game."})
            return
        del games[room]
        emit("alq_closed", {}, to=room)

    # ── Tic-Tac-Toe ─────────────────────────────────────────

    @socketio.on("ttt_new_or_join")
    def on_ttt_new_or_join(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        member = get_member(room, sid)
        if not room or not member:
            return
        uname = member["username"]
        join_room(room)

        if room not in ttt_games or ttt_games[room]["status"] == "finished":
            ttt_games[room] = {
                "status": "lobby",
                "host": sid,
                "players": [{"sid": sid, "name": uname, "role": "X"}],
                "board": [None] * 9,
                "turn": "X",
                "winner": None,
                "win_line": None,
            }
        else:
            g = ttt_games[room]
            existing = next(
                (p for p in g["players"] if p["sid"] == sid or p["name"] == uname),
                None,
            )
            if existing:
                if g.get("host") == existing["sid"]:
                    g["host"] = sid
                existing["sid"] = sid
            elif len(g["players"]) < 2 and g["status"] == "lobby":
                g["players"].append({"sid": sid, "name": uname, "role": "O"})
        emit("ttt_state", ttt_games[room], to=room)

    @socketio.on("ttt_join")
    def on_ttt_join(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        member = get_member(room, sid)
        if not member:
            return
        g = ttt_games.get(room)
        if not g or g["status"] != "lobby":
            return
        if any(p["sid"] == sid or p["name"] == member["username"] for p in g["players"]):
            return
        if len(g["players"]) >= 2:
            emit("ttt_error", {"msg": "Game full"})
            return
        g["players"].append({"sid": sid, "name": member["username"], "role": "O"})
        emit("ttt_state", g, to=room)

    @socketio.on("ttt_start")
    def on_ttt_start(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        g = ttt_games.get(room)
        if not g or g["status"] != "lobby" or g["host"] != sid:
            return
        if len(g["players"]) < 2:
            emit("ttt_error", {"msg": "Need 2 players"})
            return
        g.update({
            "status": "playing",
            "board": [None] * 9,
            "turn": "X",
            "winner": None,
            "win_line": None,
        })
        emit("ttt_state", g, to=room)

    @socketio.on("ttt_move")
    def on_ttt_move(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        idx = data.get("idx")
        sid = request.sid
        if not isinstance(idx, int) or not (0 <= idx < 9):
            return
        g = ttt_games.get(room)
        if not g or g["status"] != "playing":
            return
        turn = g["turn"]
        player = next((p for p in g["players"] if p["role"] == turn), None)
        if not player or player["sid"] != sid:
            return
        if g["board"][idx] is not None:
            return

        g["board"][idx] = turn
        winner, win_line = check_ttt_winner(g["board"])
        if winner:
            g["status"] = "finished"
            g["winner"] = winner
            g["win_line"] = win_line
            _record_ttt_result(room, g, winner)
            emit("ttt_state", g, to=room)
            emit_scores(room)
            return
        g["turn"] = "O" if turn == "X" else "X"
        emit("ttt_state", g, to=room)

    @socketio.on("ttt_rematch")
    def on_ttt_rematch(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        g = ttt_games.get(room)
        if not g or g["status"] != "finished" or len(g.get("players", [])) < 2:
            return
        if not any(p["sid"] == sid for p in g["players"]):
            emit("ttt_error", {"msg": "Only players can start a rematch."})
            return
        p_old_x, p_old_o = g["players"][0], g["players"][1]
        g["players"] = [
            {"sid": p_old_o["sid"], "name": p_old_o["name"], "role": "X"},
            {"sid": p_old_x["sid"], "name": p_old_x["name"], "role": "O"},
        ]
        g["host"] = g["players"][0]["sid"]
        g.update({
            "status": "playing",
            "board": [None] * 9,
            "turn": "X",
            "winner": None,
            "win_line": None,
        })
        emit("ttt_state", g, to=room)

    @socketio.on("ttt_close")
    def on_ttt_close(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        sid = request.sid
        g = ttt_games.get(room)
        if not g:
            return
        is_player = any(p["sid"] == sid for p in g.get("players", []))
        if g["status"] == "lobby" and g.get("host") != sid:
            emit("ttt_error", {"msg": "Only the host can cancel the lobby."})
            return
        if not is_player:
            emit("ttt_error", {"msg": "Only players can close the game."})
            return
        del ttt_games[room]
        emit("ttt_closed", {}, to=room)
