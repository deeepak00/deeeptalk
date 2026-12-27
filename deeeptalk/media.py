import base64
import os
import requests

try:
    import cloudinary
    import cloudinary.uploader
    CLOUDINARY_AVAILABLE = True
except ImportError:
    CLOUDINARY_AVAILABLE = False


def upload_image(base64_str):
    if not isinstance(base64_str, str) or not base64_str:
        return None

    if CLOUDINARY_AVAILABLE and os.environ.get("CLOUDINARY_URL"):
        try:
            res = cloudinary.uploader.upload(base64_str)
            return res.get("secure_url")
        except Exception as e:
            print("Cloudinary upload failed, falling back:", e)

    # Fallback to Catbox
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
