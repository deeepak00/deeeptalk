import base64
import os
import re
import uuid
import requests

from .config import IMAGE_STORAGE, MAX_ORIGINAL_UPLOAD_BYTES, UPLOAD_DIR

try:
    import cloudinary
    import cloudinary.uploader
    CLOUDINARY_AVAILABLE = True
except ImportError:
    CLOUDINARY_AVAILABLE = False

_EXT_MAP = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_SAFE_FILENAME_RE = re.compile(r"^[a-f0-9]{16,32}\.(jpg|png|webp|gif)$")


def ensure_upload_dir():
    os.makedirs(UPLOAD_DIR, exist_ok=True)


def is_safe_upload_filename(filename):
    return bool(filename and _SAFE_FILENAME_RE.match(filename))


def is_allowed_upload_url(url):
    return (
        isinstance(url, str)
        and url.startswith("/uploads/")
        and is_safe_upload_filename(url[len("/uploads/"):])
    )


def save_uploaded_image(file_storage):
    """Save a multipart uploaded original image straight to disk (no base64 bloat)."""
    if not file_storage:
        return None, "No file provided."
    mime = (file_storage.mimetype or "").strip().lower()
    if mime not in _EXT_MAP:
        return None, "Unsupported image type. Use JPG, PNG, WebP, or GIF."
    ensure_upload_dir()
    raw = file_storage.read(MAX_ORIGINAL_UPLOAD_BYTES + 1)
    if not raw:
        return None, "Empty file."
    if len(raw) > MAX_ORIGINAL_UPLOAD_BYTES:
        return None, "Image exceeds 15 MB limit."
    filename = f"{uuid.uuid4().hex}{_EXT_MAP[mime]}"
    path = os.path.join(UPLOAD_DIR, filename)
    with open(path, "wb") as f:
        f.write(raw)
    return f"/uploads/{filename}", None


def save_image_locally(base64_str):
    """Save a data:image/* base64 payload straight to disk for instant (<50ms) delivery."""
    try:
        ensure_upload_dir()
        ext = ".jpg"
        data_part = base64_str
        if base64_str.startswith("data:") and "," in base64_str:
            header, data_part = base64_str.split(",", 1)
            mime = header[5:].split(";", 1)[0].strip().lower()
            ext = _EXT_MAP.get(mime, ".jpg")
        img_bytes = base64.b64decode(data_part)
        if not img_bytes:
            return None
        filename = f"{uuid.uuid4().hex}{ext}"
        path = os.path.join(UPLOAD_DIR, filename)
        with open(path, "wb") as f:
            f.write(img_bytes)
        return f"/uploads/{filename}"
    except Exception as e:
        print("Local image save failed:", e)
        return None


def delete_local_images(image_urls):
    """Delete local /uploads/<file> images belonging to a cleaned-up room."""
    for url in image_urls:
        if isinstance(url, str) and url.startswith("/uploads/"):
            fname = url[len("/uploads/"):]
            if is_safe_upload_filename(fname):
                path = os.path.join(UPLOAD_DIR, fname)
                try:
                    if os.path.exists(path):
                        os.unlink(path)
                except OSError:
                    pass


def upload_image(base64_str):
    if not isinstance(base64_str, str) or not base64_str:
        return None

    # Optional Cloudinary when explicitly configured
    if IMAGE_STORAGE == "cloudinary" and CLOUDINARY_AVAILABLE and os.environ.get("CLOUDINARY_URL"):
        try:
            res = cloudinary.uploader.upload(base64_str)
            return res.get("secure_url")
        except Exception as e:
            print("Cloudinary upload failed, falling back to local disk:", e)

    # Default: fast local disk storage (ideal for Oracle Cloud VM persistent disk)
    local_url = save_image_locally(base64_str)
    if local_url:
        return local_url

    # Last-resort fallback to Catbox
    try:
        base64_data = base64_str.split(",", 1)[1] if "," in base64_str else base64_str
        img_data = base64.b64decode(base64_data)
        files = {"fileToUpload": ("image.jpg", img_data, "image/jpeg")}
        data = {"reqtype": "fileupload"}
        res = requests.post("https://catbox.moe/user/api.php", data=data, files=files, timeout=20)
        if res.status_code == 200 and res.text.startswith("http"):
            return res.text.strip()
    except Exception as e:
        print("Catbox upload failed:", e)

    return None
