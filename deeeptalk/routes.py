from flask import abort, send_from_directory

from .config import BASE_DIR, PUBLIC_FILES


def register_routes(app):
    @app.route("/")
    def index():
        return send_from_directory(BASE_DIR, "index.html")

    @app.route("/<path:path>")
    def statics(path):
        if path not in PUBLIC_FILES:
            abort(404)
        return send_from_directory(BASE_DIR, path)
