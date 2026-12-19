"""QR kod rasmlari — shartnoma, talaba arizasi va baholash qaydnomasi uchun yagona joy.

Parametrlar avvalgidek (version=1 + fit, M darajali xato tuzatish, box_size=4, border=2):
mavjud shartnoma va ariza hujjatlaridagi QR kodlar aynan o'zgarishsiz qoladi.
"""

import base64
import io

import qrcode


def qr_png(url: str) -> bytes:
    """URL uchun QR kod — PNG baytlari."""
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=4,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    try:
        img.save(buf, format="PNG")
    except (TypeError, ValueError, KeyError, AttributeError):
        # Boshqa image factory'lar `format` argumentini qabul qilmasligi mumkin
        try:
            img.save(buf)
        except Exception:
            if hasattr(img, "_img"):
                img._img.save(buf, format="PNG")
    return buf.getvalue()


def qr_base64(url: str) -> str:
    """QR kod PNG'ining base64 matni — shablonda `data:image/png;base64,...` uchun."""
    return base64.b64encode(qr_png(url)).decode("ascii")
