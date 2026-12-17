"""The round digital stamp on a fee voucher, for schools that do not sign or stamp by hand.

It says "Digitally issued", not "verified" or "paid": nobody can look a voucher up to check it, and a
parent must not take an unpaid voucher for a receipt.
"""
import math
import re

STAMPS = ('line', 'digital')  # voucher_show.signature off prints neither
NAME_MAX = 24  # more than this is unreadable on a 22 mm seal
FORM = 'voucher_stamp'
SMALL_WORDS = {'of', 'the', 'and', 'for', 'in', 'at', '&'}


def short_name(name):
    """A school's name short enough for the seal: without its branch, else its initials."""
    name = ' '.join((name or '').replace('_', ' ').split())
    main = re.split(r'\s+-\s+|[(,|]', name)[0].strip() or name
    if len(main) <= NAME_MAX:
        return main
    words = [w for w in re.split(r'[\s.\-]+', main) if w and w.lower() not in SMALL_WORDS]
    return ''.join(w[0].upper() for w in words)[:NAME_MAX] if len(words) > 1 else main[:NAME_MAX]


def stamp_data(school, config):
    """{'name', 'date'} when the digital stamp prints, else None."""
    from core.school_time import school_today

    if not config['voucher_show']['signature'] or config['voucher_stamp'] != 'digital':
        return None
    return {'name': (config['stamp_name'] or short_name(school.name)).upper(),
            'date': school_today(school.id).strftime('%d %b %Y')}


def define(c, stamp, radius):
    """Draw the seal once; place() then puts it on each copy, which keeps a big print small."""
    from reportlab.lib.colors import HexColor
    from reportlab.pdfbase.pdfmetrics import stringWidth

    bold, r = 'Helvetica-Bold', radius

    def arc(text, size, text_r, top, max_angle):
        spacing = size * 0.08
        width = sum(stringWidth(ch, bold, size) + spacing for ch in text)
        scale = min(1, text_r * max_angle / width)
        size, spacing, width = size * scale, spacing * scale, width * scale
        c.setFont(bold, size)
        angle = width / text_r / 2
        for ch in text:
            half = (stringWidth(ch, bold, size) + spacing) / text_r / 2
            angle -= half
            c.saveState()
            c.rotate(math.degrees(angle if top else -angle))
            c.drawCentredString(0, text_r if top else -text_r, ch)
            c.restoreState()
            angle -= half

    c.beginForm(FORM, -r - 1, -r - 1, r + 1, r + 1)
    blue = HexColor('#185FA5')
    c.setFillColorRGB(1, 1, 1)
    c.setStrokeColor(blue)
    c.setLineWidth(1.1)
    c.circle(0, 0, r, stroke=1, fill=1)  # white, so the table line behind never crosses the words
    c.setLineWidth(0.4)
    c.circle(0, 0, r * 0.94, stroke=1, fill=0)
    c.circle(0, 0, r * 0.68, stroke=1, fill=0)
    c.setFillColor(blue)
    arc(stamp['name'], r * 0.2, r * 0.74, True, math.radians(205))
    arc('FEE VOUCHER', r * 0.155, r * 0.865, False, math.radians(110))
    c.setLineWidth(1.3)
    c.setLineCap(1)
    c.lines([(-r * 0.15, r * 0.4, -r * 0.04, r * 0.29), (-r * 0.04, r * 0.29, r * 0.17, r * 0.52)])
    c.setFont(bold, r * 0.2)
    c.drawCentredString(0, r * 0.02, 'DIGITALLY')
    c.drawCentredString(0, -r * 0.2, 'ISSUED')
    c.setFont('Helvetica', r * 0.145)
    c.drawCentredString(0, -r * 0.42, stamp['date'])
    c.endForm()


def place(c, x, y):
    c.saveState()
    c.translate(x, y)
    c.rotate(10)
    c.doForm(FORM)
    c.restoreState()
