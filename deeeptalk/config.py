import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "chat.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
IMAGE_STORAGE = os.environ.get("IMAGE_STORAGE", "local").lower()  # "local" or "cloudinary"
GIPHY_API_KEY = os.environ.get("GIPHY_API_KEY", "").strip()
SECRET_KEY = os.environ.get("SECRET_KEY") or os.urandom(24).hex()

MAX_HTTP_BUFFER_SIZE = 10 * 1024 * 1024
MAX_ORIGINAL_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_USERNAME_LEN = 24
MAX_ROOM_LEN = 32
MAX_MSG_LEN = 4000
MAX_HISTORY = 50
MAX_STROKES = 300

DISCONNECT_GRACE_SECONDS = 30
ROOM_CLEANUP_DELAY_SECONDS = 180
TIMEZONE = "Asia/Kolkata"

PUBLIC_FILES = {
    "index.html",
    "manifest.json",
    "sw.js",
    "icon-192.png",
    "icon-512.png",
    "icon-512-maskable.png",
    "logo-full.png",
    "logo-icon.png",
}

COLORS = [
    "#FF4B4B",  # vivid red
    "#FF9500",  # orange
    "#FFD600",  # yellow
    "#4CD964",  # green
    "#00C7BE",  # teal
    "#0A84FF",  # blue
    "#5E5CE6",  # indigo
    "#BF5AF2",  # purple
    "#FF2D78",  # pink
    "#00B386",  # emerald
    "#FF6B00",  # deep orange
    "#00CFFF",  # cyan
]
