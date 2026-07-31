"""
QR Code Service — on-demand QR generation for visit check-in URLs.

QR codes encode {FRONTEND_BASE_URL}/checkin/{visit_id}. They are never
stored — generated fresh on every request from the visit_id alone.
"""

import base64
import io
import uuid

import qrcode
from qrcode.image.pil import PilImage

from app.core.config import settings


def build_checkin_url(visit_id: uuid.UUID) -> str:
    """Build the full check-in URL for a visit."""
    base = settings.FRONTEND_BASE_URL.rstrip("/")
    return f"{base}/checkin/{visit_id}"


def generate_qr_png_bytes(visit_id: uuid.UUID) -> bytes:
    """Generate a QR code as raw PNG bytes for the given visit_id.

    The QR content is the check-in URL:
        {FRONTEND_BASE_URL}/checkin/{visit_id}
    """
    url = build_checkin_url(visit_id)
    img: PilImage = qrcode.make(url)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_qr_base64(visit_id: uuid.UUID) -> str:
    """Generate a QR code as a base64-encoded PNG string.

    Suitable for embedding directly in a JSON response so the frontend
    can render <img src="data:image/png;base64,..."> without a second
    HTTP request.
    """
    png_bytes = generate_qr_png_bytes(visit_id)
    return base64.b64encode(png_bytes).decode("ascii")
