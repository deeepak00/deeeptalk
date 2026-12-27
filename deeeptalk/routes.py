from flask import abort, send_from_directory

from .config import BASE_DIR, PUBLIC_FILES, UPLOAD_DIR
from .media import is_safe_upload_filename


def register_routes(app):
    @app.route("/")
    def index():
        return send_from_directory(BASE_DIR, "index.html")

    @app.route("/uploads/<path:filename>")
    def uploaded_file(filename):
        if not is_safe_upload_filename(filename):
            abort(404)
        return send_from_directory(UPLOAD_DIR, filename, max_age=86400)

    @app.route("/<path:path>")
    def statics(path):
        if path not in PUBLIC_FILES:
            abort(404)
        return send_from_directory(BASE_DIR, path, max_age=3600)
