from .chat import register_chat_events
from .game import register_game_events
from .whiteboard import register_whiteboard_events


def register_sockets(socketio):
    register_chat_events(socketio)
    register_whiteboard_events(socketio)
    register_game_events(socketio)
