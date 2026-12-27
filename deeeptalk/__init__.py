from flask import Flask
from flask_cors import CORS
from flask_socketio import SocketIO

from .config import MAX_HTTP_BUFFER_SIZE, MAX_ORIGINAL_UPLOAD_BYTES, SECRET_KEY
from .db import init_db
from .routes import register_routes
from .sockets import register_sockets


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = SECRET_KEY
    app.config["MAX_CONTENT_LENGTH"] = MAX_ORIGINAL_UPLOAD_BYTES + 1024 * 1024
    CORS(app, origins="*")

    socketio = SocketIO(
        app,
        cors_allowed_origins="*",
        max_http_buffer_size=MAX_HTTP_BUFFER_SIZE,
    )

    init_db()
    register_routes(app)
    register_sockets(socketio)

    return app, socketio
