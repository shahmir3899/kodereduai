"""QR codes of the school's own bank or wallet accounts, printed on fee vouchers.

A school uploads a screenshot of the QR from its bank app. Only the code's content is kept (in
School.finance_config) and it is drawn fresh, so it prints sharp and no picture is stored.

Each code remembers the account number and IBAN it was added for. If those change later the code stops
printing: a voucher whose text and QR point to different accounts would send money to the wrong one.
"""
import re

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_TEXT = 500
# A Pakistani IBAN inside the code's content (Raast codes carry one).
IBAN_IN_TEXT = re.compile(r'PK\d{2}[A-Z]{4}[A-Z0-9]{16}')


class QRError(ValueError):
    """The picture cannot be used; the message is for the person who uploaded it."""


def _plain(value):
    return re.sub(r'[^A-Z0-9]', '', (value or '').upper())


def account_key(account):
    """What the code was added for; a different key later means the code is out of date."""
    return f'{_plain(account.account_number)}|{_plain(account.iban)}'


def read_image(file):
    """The content of the QR code in an uploaded picture, or QRError."""
    import cv2
    import numpy as np
    from PIL import Image, ImageOps

    if file.size > MAX_IMAGE_BYTES:
        raise QRError('The picture is too big. Use one under 5 MB.')
    try:
        picture = Image.open(file)
        if picture.width * picture.height > MAX_IMAGE_PIXELS:
            raise QRError('The picture is too big. Crop it to the QR code.')
        picture = ImageOps.exif_transpose(picture).convert('RGBA')
    except QRError:
        raise
    except Exception:
        # Pillow raises many different errors for a broken or non-picture file.
        raise QRError('This file is not a picture. Upload a JPG or PNG screenshot.')
    page = Image.new('RGBA', picture.size, 'white')
    page.alpha_composite(picture)
    grey = page.convert('L')

    detector = cv2.QRCodeDetector()
    # A code cropped to its edge has no quiet zone, a phone screenshot can be far larger than the
    # detector likes, and some apps show the code light on dark.
    for longest in (1000, 1600, 600):
        scale = longest / max(grey.size)
        size = tuple(max(1, round(side * scale)) for side in grey.size)
        for inverted in (False, True):
            shot = ImageOps.invert(grey) if inverted else grey
            framed = ImageOps.expand(shot.resize(size), border=60, fill=255)
            try:
                text, _, _ = detector.detectAndDecode(np.array(framed))
            except (cv2.error, UnicodeDecodeError):
                continue
            if text.strip():
                text = text.strip()
                if len(text) > MAX_TEXT:
                    raise QRError('This QR code holds too much to print small. Use the one from your bank app.')
                return text
    raise QRError('No QR code could be read in this picture. Upload a clear screenshot showing the whole code.')


def check_matches(text, account):
    """Refuse a code that plainly names another account's IBAN."""
    found = IBAN_IN_TEXT.search(text.upper())
    if found and account.iban and found.group() != _plain(account.iban):
        raise QRError(f"This QR code is for another account (IBAN ending {found.group()[-4:]}), not {account.name}.")


def saved_text(config, account):
    """The code to print for this account, or None when there is none or the account changed since."""
    entry = (config.get('voucher_qr') or {}).get(str(account.id))
    return entry['text'] if entry and entry.get('for') == account_key(account) else None


def is_outdated(config, account):
    return bool((config.get('voucher_qr') or {}).get(str(account.id))) and saved_text(config, account) is None


def matrix(text):
    """The code as rows of '1' (dark) and '0', for the PDF and for the screens to draw."""
    from reportlab.graphics.barcode import qrencoder

    # Version None picks the smallest that fits. Level M: L scans worse once the paper is folded.
    code = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    code.addData(text)
    code.make()
    size = code.getModuleCount()
    return [''.join('1' if code.isDark(r, c) else '0' for c in range(size)) for r in range(size)]


def draw(canvas, text, x, y, side):
    """Draw the code in a side x side square (points) whose bottom-left corner is x, y."""
    rows = matrix(text)
    cell = side / len(rows)
    canvas.saveState()
    canvas.setFillGray(0)
    path = canvas.beginPath()
    for r, row in enumerate(rows):
        start = None
        # One rectangle per run of dark cells: separate cells leave hairline gaps in some PDF viewers.
        for c, value in enumerate(row + '0'):
            if value == '1' and start is None:
                start = c
            elif value == '0' and start is not None:
                path.rect(x + start * cell, y + side - (r + 1) * cell, (c - start) * cell, cell)
                start = None
    canvas.drawPath(path, stroke=0, fill=1)
    canvas.restoreState()
