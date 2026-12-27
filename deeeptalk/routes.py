import time
from urllib.parse import urlparse

import requests
from flask import abort, jsonify, request, send_from_directory

from .config import BASE_DIR, GIPHY_API_KEY, PUBLIC_FILES, UPLOAD_DIR
from .media import is_safe_upload_filename, save_uploaded_image
from .state import get_member

_GIF_CACHE = {}  # (query, limit) -> (expires_at, items)
_GIF_CACHE_TTL = 600  # 10 minutes
_GIF_CACHE_MAX = 100


def is_allowed_gif_url(url):
    if not isinstance(url, str) or not url.startswith("https://"):
        return False
    host = (urlparse(url).hostname or "").lower()
    return host.endswith(".giphy.com") or host == "giphy.com"


def _fetch_giphy(query, limit=24):
    key = (query.lower().strip(), limit)
    now = time.time()
    cached = _GIF_CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1]

    endpoint = (
        "https://api.giphy.com/v1/gifs/search"
        if query.strip()
        else "https://api.giphy.com/v1/gifs/trending"
    )
    params = {
        "api_key": GIPHY_API_KEY,
        "limit": limit,
        "rating": "pg-13",
    }
    if query.strip():
        params["q"] = query.strip()[:80]

    res = requests.get(endpoint, params=params, timeout=8)
    res.raise_for_status()
    raw = res.json().get("data", [])

    items = []
    for g in raw:
        images = g.get("images") or {}
        preview = (
            (images.get("fixed_width_small") or {}).get("url")
            or (images.get("fixed_width") or {}).get("url")
            or ""
        )
        full = (
            (images.get("fixed_width") or {}).get("url")
            or (images.get("downsized") or {}).get("url")
            or preview
        )
        if preview and full and is_allowed_gif_url(full):
            items.append({
                "id": g.get("id", ""),
                "title": (g.get("title") or "GIF")[:80],
                "preview": preview,
                "url": full,
            })

    if len(_GIF_CACHE) >= _GIF_CACHE_MAX:
        oldest_key = min(_GIF_CACHE.keys(), key=lambda k: _GIF_CACHE[k][0])
        _GIF_CACHE.pop(oldest_key, None)
    _GIF_CACHE[key] = (now + _GIF_CACHE_TTL, items)
    return items


def register_routes(app):
    @app.route("/")
    def index():
        return send_from_directory(BASE_DIR, "index.html")

    @app.route("/api/gifs")
    def api_gifs():
        if not GIPHY_API_KEY:
            return jsonify({
                "enabled": False,
                "items": [],
                "error": "GIPHY_API_KEY not set on server",
            })
        query = (request.args.get("q") or "").strip()[:80]
        try:
            limit = max(1, min(30, int(request.args.get("limit", 24))))
        except (TypeError, ValueError):
            limit = 24
        try:
            items = _fetch_giphy(query, limit=limit)
            return jsonify({"enabled": True, "items": items})
        except Exception as e:
            print("GIPHY fetch failed:", e)
            return jsonify({
                "enabled": True,
                "items": [],
                "error": "Could not load GIFs right now.",
            }), 502

    @app.route("/api/upload", methods=["POST"])
    def api_upload():
        room = (request.form.get("room") or "").strip()
        sid = (request.form.get("sid") or "").strip()
        if not get_member(room, sid):
            return jsonify({"error": "Join a room before uploading."}), 403
        file_storage = request.files.get("file")
        url, err = save_uploaded_image(file_storage)
        if err:
            status = 413 if "15 MB" in err else 400
            return jsonify({"error": err}), status
        return jsonify({"url": url})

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
