import uuid

from flask import request
from flask_socketio import emit

from ..db import (
    clear_board,
    delete_wbimage,
    get_room_board,
    save_stroke,
    undo_stroke,
    update_wbimage,
    update_wbnote_text,
)
from ..state import get_member


def register_whiteboard_events(socketio):
    @socketio.on("wb_cursor")
    def on_wb_cursor(data):
        """Broadcast live cursor position — no storage, pure relay."""
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        emit(
            "wb_cursor",
            {
                "room": room,
                "username": member["username"],
                "wx": data.get("wx", 0),
                "wy": data.get("wy", 0),
            },
            to=room,
            include_self=False,
        )

    @socketio.on("wb_img_move")
    def on_wb_img_move(data):
        """Relay image drag/resize to others and update stored board."""
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        stroke = data.get("stroke")
        if not room or not isinstance(stroke, dict) or not get_member(room, request.sid):
            return
        update_wbimage(room, stroke)
        emit("wb_img_move", {"room": room, "stroke": stroke}, to=room, include_self=False)

    @socketio.on("wb_img_delete")
    def on_wb_img_delete(data):
        """Remove a specific image from the board."""
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        if not room or not get_member(room, request.sid):
            return
        stroke_id = data.get("id")
        src = data.get("src")
        by = data.get("by")
        delete_wbimage(room, stroke_id, src, by)
        emit(
            "wb_img_delete",
            {"room": room, "id": stroke_id, "src": src, "by": by},
            to=room,
            include_self=False,
        )

    @socketio.on("wb_note_edit")
    def on_wb_note_edit(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        if not room or not get_member(room, request.sid):
            return
        stroke_id = data.get("id")
        txt = str(data.get("txt", ""))[:500]
        color = data.get("color")
        if update_wbnote_text(room, stroke_id, txt, color=color):
            emit(
                "wb_note_edit",
                {"room": room, "id": stroke_id, "txt": txt, "color": color},
                to=room,
                include_self=False,
            )

    @socketio.on("wb_segment")
    def on_wb_segment(data):
        """Live pen/eraser segment — broadcast only, not stored."""
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        emit(
            "wb_segment",
            {
                "room": room,
                "username": member["username"],
                "drawing": bool(data.get("drawing")),
                "seg": data.get("seg"),
            },
            to=room,
            include_self=False,
        )

    @socketio.on("wb_stroke")
    def on_wb_stroke(data):
        """Completed stroke — broadcast + store."""
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        stroke = data.get("stroke")
        member = get_member(room, request.sid)
        if not member or not isinstance(stroke, dict):
            return
        stroke["by"] = member["username"]
        if not stroke.get("id"):
            stroke["id"] = uuid.uuid4().hex[:12]
        save_stroke(room, stroke)
        emit("wb_stroke", {"stroke": stroke}, to=room, include_self=False)

    @socketio.on("wb_clear")
    def on_wb_clear(data):
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        if not get_member(room, request.sid):
            return
        clear_board(room)
        emit("wb_clear", {}, to=room, include_self=False)

    @socketio.on("wb_undo")
    def on_wb_undo(data):
        """Remove last stroke by this user for this room."""
        if not isinstance(data, dict):
            return
        room = (data.get("room") or "").strip()
        member = get_member(room, request.sid)
        if not member:
            return
        undo_stroke(room, member["username"])
        emit("wb_state", {"board": get_room_board(room)}, to=room)
