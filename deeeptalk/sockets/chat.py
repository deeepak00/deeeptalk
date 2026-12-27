import time
import uuid

import eventlet
from flask import request
from flask_socketio import emit, join_room, leave_room

from ..config import (
    DISCONNECT_GRACE_SECONDS,
    MAX_MSG_LEN,
    MAX_ROOM_LEN,
    MAX_USERNAME_LEN,
    ROOM_CLEANUP_DELAY_SECONDS,
)
from ..db import (
    delete_message,
    delete_room_data,
    edit_message,
    get_room_board,
    get_room_history,
    mark_room_messages_read,
    save_message,
    toggle_message_reaction,
)
from ..media import delete_local_images, is_allowed_upload_url, upload_image
from ..routes import is_allowed_gif_url
from ..state import (
    games,
    get_member,
    get_room_scores,
    now_ts,
    pick_color,
    room_users,
    rooms,
    sanitize_reply,
    scores,
    ttt_games,
)


def register_chat_events(socketio):
    def delayed_cleanup(room):
        eventlet.sleep(ROOM_CLEANUP_DELAY_SECONDS)
        if room in rooms and not rooms[room]:
            rooms.pop(room, None)
            games.pop(room, None)
            ttt_games.pop(room, None)
            scores.pop(room, None)
            try:
                image_urls = delete_room_data(room)
                delete_local_images(image_urls)
            except Exception as e:
                print("DB cleanup failed:", e)

    def deferred_remove(sid, room, username):
        eventlet.sleep(DISCONNECT_GRACE_SECONDS)
        if room not in rooms or sid not in rooms[room]:
            return

        token = rooms[room][sid].get("token")
        token_still_connected = False
        if token:
            token_still_connected = any(
                u.get("token") == token and u.get("online", True)
                for osid, u in rooms[room].items()
                if osid != sid
            )

        del rooms[room][sid]

        if not token_still_connected:
            if rooms[room]:
                socketio.emit(
                    "user_left",
                    {"sid": sid, "username": username, "users": room_users(room), "ts": now_ts()},
                    to=room,
                )
            else:
                eventlet.spawn(delayed_cleanup, room)

    def remove_member(sid, room):
        if room not in rooms or sid not in rooms[room]:
            return
        username = rooms[room][sid]["username"]
        del rooms[room][sid]
        if rooms[room]:
            emit(
                "user_left",
                {"sid": sid, "username": username, "users": room_users(room), "ts": now_ts()},
                to=room,
            )
        else:
            eventlet.spawn(delayed_cleanup, room)

    @socketio.on("read_all")
    def on_read_all(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        updates = mark_room_messages_read(room, member["username"])
        if updates:
            emit("msg_read_update", {"updates": updates}, to=room)

    @socketio.on("join")
    def on_join(data):
        if not isinstance(data, dict):
            emit("join_error", {"msg": "Invalid join payload."})
            return

        uname = str(data.get("username", "")).strip()[:MAX_USERNAME_LEN]
        room = str(data.get("room", "")).strip()[:MAX_ROOM_LEN]
        token = str(data.get("token", "")).strip()[:128]
        sid = request.sid

        if not uname or not room:
            emit("join_error", {"msg": "Username and room name are required."})
            return

        # Check username conflict BEFORE joining the socket room
        for u in rooms.get(room, {}).values():
            if (
                u["username"].lower() == uname.lower()
                and u.get("token") != token
                and u.get("online", True)
            ):
                emit(
                    "join_error",
                    {"msg": f"Username '{uname}' is already active in this room. Please choose a different name."},
                )
                return

        join_room(room)
        if room not in rooms:
            rooms[room] = {}

        prev_color = None

        offline_sids = [
            osid
            for osid, u in rooms[room].items()
            if u["username"].lower() == uname.lower() and not u.get("online", True)
        ]
        for osid in offline_sids:
            prev_color = prev_color or rooms[room][osid].get("color")
            rooms[room].pop(osid, None)

        is_reconnecting = False
        old_sids = []
        if token:
            for osid, u in rooms[room].items():
                if u.get("token") == token:
                    is_reconnecting = True
                    prev_color = prev_color or u.get("color")
                    old_sids.append(osid)

        for osid in old_sids:
            rooms[room].pop(osid, None)

        if not token:
            token = f"{uname.replace(' ', '_')}_{uuid.uuid4().hex[:8]}"

        color = prev_color if prev_color else pick_color(room)
        rooms[room][sid] = {
            "username": uname,
            "color": color,
            "token": token,
            "online": True,
        }

        emit(
            "joined",
            {
                "room": room,
                "username": uname,
                "color": color,
                "sid": sid,
                "token": token,
                "users": room_users(room),
                "ts": now_ts(),
                "history": get_room_history(room),
                "board": get_room_board(room),
            },
        )

        if room in games:
            g = games[room]
            changed = False
            for p in g.get("players", []):
                if p["name"] == uname:
                    if g.get("host") == p["sid"]:
                        g["host"] = sid
                    if p["sid"] != sid:
                        p["sid"] = sid
                        changed = True
            if changed:
                emit("alq_state", g, to=room)
            else:
                emit("alq_state", g)

        if room in ttt_games:
            tg = ttt_games[room]
            tchanged = False
            for p in tg.get("players", []):
                if p["name"] == uname:
                    if tg.get("host") == p["sid"]:
                        tg["host"] = sid
                    if p["sid"] != sid:
                        p["sid"] = sid
                        tchanged = True
            if tchanged:
                emit("ttt_state", tg, to=room)
            else:
                emit("ttt_state", tg)

        emit("scores_update", {"scores": get_room_scores(room)})

        if not is_reconnecting:
            emit(
                "user_joined",
                {"username": uname, "color": color, "users": room_users(room), "ts": now_ts()},
                to=room,
                include_self=False,
            )

    @socketio.on("leave")
    def on_leave(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        if not room:
            return
        remove_member(request.sid, room)
        leave_room(room)

    @socketio.on("send_msg")
    def on_msg(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        text = str(data.get("message", "")).strip()
        if not text:
            return
        msg = {
            "kind": "msg",
            "id": f"{request.sid}_{uuid.uuid4().hex[:10]}",
            "sid": request.sid,
            "username": member["username"],
            "sender_token": member.get("token", ""),
            "message": text[:MAX_MSG_LEN],
            "color": member["color"],
            "ts": now_ts(),
            "replyTo": sanitize_reply(data.get("replyTo")),
            "reactions": {},
            "readBy": [member["username"]],
            "edited": False,
            "created_at": time.time(),
        }
        save_message(room, msg)
        out = {k: v for k, v in msg.items() if k != "created_at"}
        client_id = data.get("client_id")
        if isinstance(client_id, str) and client_id:
            out["client_id"] = client_id[:64]
        emit("new_msg", out, to=room)

    @socketio.on("send_image")
    def on_image(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        raw_image = data.get("image")
        if is_allowed_upload_url(raw_image):
            uploaded_url = raw_image
        elif isinstance(raw_image, str) and raw_image.startswith("data:image/"):
            uploaded_url = upload_image(raw_image)
        else:
            return
        msg = {
            "kind": "image",
            "id": f"{request.sid}_{uuid.uuid4().hex[:10]}",
            "sid": request.sid,
            "username": member["username"],
            "sender_token": member.get("token", ""),
            "image": uploaded_url if uploaded_url else raw_image,
            "color": member["color"],
            "ts": now_ts(),
            "replyTo": sanitize_reply(data.get("replyTo")),
            "reactions": {},
            "readBy": [member["username"]],
            "created_at": time.time(),
        }
        save_message(room, msg)
        out = {k: v for k, v in msg.items() if k != "created_at"}
        client_id = data.get("client_id")
        if isinstance(client_id, str) and client_id:
            out["client_id"] = client_id[:64]
        emit("new_msg", out, to=room)

    @socketio.on("send_gif")
    def on_gif(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        gif_url = str(data.get("url") or "").strip()
        if not is_allowed_gif_url(gif_url):
            return
        msg = {
            "kind": "image",
            "id": f"{request.sid}_{uuid.uuid4().hex[:10]}",
            "sid": request.sid,
            "username": member["username"],
            "sender_token": member.get("token", ""),
            "image": gif_url,
            "color": member["color"],
            "ts": now_ts(),
            "replyTo": sanitize_reply(data.get("replyTo")),
            "reactions": {},
            "readBy": [member["username"]],
            "created_at": time.time(),
        }
        save_message(room, msg)
        out = {k: v for k, v in msg.items() if k != "created_at"}
        client_id = data.get("client_id")
        if isinstance(client_id, str) and client_id:
            out["client_id"] = client_id[:64]
        emit("new_msg", out, to=room)

    @socketio.on("edit_msg")
    def on_edit_msg(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        msg_id = str(data.get("msg_id") or "").strip()
        new_text = str(data.get("message", "")).strip()[:MAX_MSG_LEN]
        if not msg_id or not new_text:
            return
        if edit_message(room, msg_id, member["username"], new_text):
            emit("msg_edited", {"msg_id": msg_id, "message": new_text, "edited": True}, to=room)

    @socketio.on("delete_msg")
    def on_delete_msg(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        msg_id = str(data.get("msg_id") or "").strip()
        if not msg_id:
            return
        deleted, img_url = delete_message(room, msg_id, member["username"])
        if deleted:
            if img_url:
                delete_local_images([img_url])
            emit("msg_deleted", {"msg_id": msg_id}, to=room)

    @socketio.on("react_msg")
    def on_react(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        msg_id = data.get("msg_id")
        emoji = str(data.get("emoji", "")).strip()
        if not msg_id or not emoji or len(emoji) > 16:
            return
        reactions = toggle_message_reaction(room, msg_id, member["username"], emoji)
        if reactions is not None:
            emit("reaction_update", {"msg_id": msg_id, "reactions": reactions}, to=room)

    @socketio.on("typing")
    def on_typing(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        emit("typing", {"sid": request.sid, "username": member["username"]}, to=room, include_self=False)

    @socketio.on("stop_typing")
    def on_stop_typing(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        if not get_member(room, request.sid):
            return
        emit("stop_typing", {"sid": request.sid}, to=room, include_self=False)

    @socketio.on("disconnect")
    def on_dc():
        sid = request.sid
        for rn, users in list(rooms.items()):
            if sid in users:
                users[sid]["online"] = False
                username = users[sid]["username"]
                emit("stop_typing", {"sid": sid, "username": username}, to=rn)
                eventlet.spawn(deferred_remove, sid, rn, username)
                break
