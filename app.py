import eventlet
eventlet.monkey_patch()

import os

from deeeptalk import create_app

app, socketio = create_app()

if __name__ == "__main__":
    print("deeepTalk by deeepak — http://localhost:5000")
    debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
    socketio.run(
        app,
        host="0.0.0.0",
        port=5000,
        debug=debug_mode,
        allow_unsafe_werkzeug=debug_mode,
    )
