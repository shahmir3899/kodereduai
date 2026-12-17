"""Printable fee vouchers: one strip per student (School copy | Student copy), 3 strips per A4.
With student copies only, two students share a strip (6 per A4). Two bank or wallet accounts need
more room, so those vouchers print 2 strips per A4 (strips_per_page).

A voucher is a printed view of existing FeePayment rows, nothing is stored. Its total must
match what the family owes today (finance.student_balance), so it follows the same rules:

  * monthly rows are cumulative (amount_due = previous_balance + base fee), so per category
    only the latest row up to the voucher month counts; its previous_balance is the
    "previous unpaid" and older rows are never added again;
  * a category with no row this month but an unpaid older row adds that balance to
    "previous unpaid";
  * annual / one-off rows that still owe money are listed as their own lines;
  * a credit (paid above due) never lowers another row's balance;
  * rows handed over to another branch are owed there, not here.
"""
import calendar
import io
from datetime import date
from decimal import Decimal

from django.db import transaction

from .kuickpay.bills import enabled_mapping
from . import voucher_qr, voucher_stamp
from .models import Account, FeePayment, KuickpayBill

ZERO = Decimal('0')
DEFAULT_DUE_DAY = 10
# Lines a voucher copy has room for; anything beyond is folded into one "Other charges" line
# so a student with many fees never spills over the next student's strip.
MAX_LINES = 6  # with both 'discount' and 'paid' rows the strip still fits (checked by eye)
ROW_PITCH = 3.2  # mm per fee/total row: at 3.4 a two-line note ran into the payment boxes
COPIES = ('both', 'student')
MAX_ACCOUNTS = 2
NO_SCREENSHOT = 'Without the screenshot, the fee may not be marked as paid.'  # printed on its own line under the number
# Saved as Bank accounts with this bank name, so a transfer to them can be recorded like any other.
WALLETS = ('Easypaisa', 'JazzCash')


def voucher_config(raw):
    """A school's finance_config with every missing setting at its default (rows saved before a setting
    existed do not have its key)."""
    from schools.models import default_finance_config

    base, raw = default_finance_config(), raw or {}
    ids = raw.get('voucher_bank_account_ids')
    if ids is None:
        # Saved when a voucher could carry only one account.
        ids = [raw['voucher_bank_account_id']] if raw.get('voucher_bank_account_id') else []
    return {
        **base, **raw, 'voucher_show': {**base['voucher_show'], **(raw.get('voucher_show') or {})},
        'voucher_bank_account_ids': ids,
        # The first one, for phone apps installed before there could be two.
        'voucher_bank_account_id': ids[0] if ids else None,
    }


def due_day_for(school, config=None):
    config = config or getattr(school, 'finance_config', None) or {}
    try:
        day = int(config.get('due_day') or DEFAULT_DUE_DAY)
    except (TypeError, ValueError):
        day = DEFAULT_DUE_DAY
    return min(max(day, 1), 28)


def set_due_day(school_id, day):
    """Save the voucher due day on the school (the caller has already saved it on the Kuickpay mapping)."""
    from schools.models import School

    with transaction.atomic():
        school = School.objects.select_for_update().get(id=school_id)
        school.finance_config = {**(school.finance_config or {}), 'due_day': day}
        school.save(update_fields=['finance_config', 'updated_at'])


def voucher_accounts(school, config=None):
    """The bank and wallet accounts to print, in the school's order.

    This is the school's own choice and has nothing to do with Kuickpay: either, both or neither may
    print. config: unsaved settings to try out (the sample voucher) instead of the school's saved ones."""
    config = voucher_config(config if config is not None else school.finance_config)
    found = {a.id: a for a in Account.objects.filter(
        id__in=config['voucher_bank_account_ids'], school_id=school.id, is_active=True,
        account_type=Account.AccountType.BANK,
    )}
    return [found[i] for i in config['voucher_bank_account_ids'] if i in found]


def strips_per_page(accounts):
    return 2 if len(accounts) > 1 else 3


def transfer_line(accounts, config):
    """Kuickpay marks a fee paid by itself; a transfer does not, so staff need the parent's proof."""
    number = (config.get('transfer_proof_number') or '').strip()
    return f'Send the fee transfer screenshot and this voucher via WhatsApp to {number}. {NO_SCREENSHOT}' if accounts and number else ''


def account_box(account):
    """(box title, lines) for one account."""
    wallet = next((w for w in WALLETS if w.lower() == (account.bank_name or '').strip().lower()), None)
    return wallet or 'Bank transfer', [line for line in (
        '' if wallet else account.bank_name,
        f'Title: {account.account_title}' if account.account_title else '',
        f"{'Number' if wallet else 'A/C'}: {account.account_number}" if account.account_number else '',
        f'IBAN: {account.iban}' if account.iban else '',
    ) if line]


def account_json(account, config):
    """One printed account for the in-app previews, drawn like the PDF."""
    title, lines = account_box(account)
    text = voucher_qr.saved_text(config, account)
    return {'id': account.id, 'title': title, 'lines': lines, 'qr': voucher_qr.matrix(text) if text else None}


def _balance(row):
    return (row.amount_due or ZERO) - (row.amount_paid or ZERO)


def _category_name(row):
    category = row.monthly_category if row.fee_type == 'MONTHLY' else row.annual_category
    return getattr(category, 'name', None) or row.get_fee_type_display()


def compute_voucher(rows, year, month, show_discount=True):
    """Lines and totals for one student from all their FeePayment rows.

    Returns {'lines': [{'label', 'amount'}], 'current_total', 'discount', 'previous_unpaid', 'paid',
    'total_payable', 'academic_year_id'};
    total_payable == current_total - discount + previous_unpaid - paid.

    Lines show each fee before its discount (FeePayment.discount_amount), and the discounts are one
    "Less: discount" figure, so a parent sees the full fee and what was taken off. A school that turns
    show_discount off gets each fee after its discount instead; the total is the same.
    """
    target = (year, month)
    latest_monthly = {}
    others = []
    for row in sorted(rows, key=lambda r: (r.year, r.month, r.id)):
        if row.handed_over_to_exit_id:
            continue
        if row.fee_type == 'MONTHLY':
            if (row.year, row.month) <= target:
                latest_monthly[row.monthly_category_id] = row
        else:
            others.append(row)

    lines, previous, paid, discount = [], ZERO, ZERO, ZERO
    academic_year_id = None
    for row in latest_monthly.values():
        if (row.year, row.month) == target:
            academic_year_id = academic_year_id or row.academic_year_id
            row_discount = (row.discount_amount or ZERO) if show_discount else ZERO
            discount += row_discount
            lines.append({'label': _category_name(row), 'amount': (row.base_monthly_fee or ZERO) + row_discount})
            previous += row.previous_balance or ZERO
            # Capped at what was due so an overpaid row shows as settled, not as a credit
            # that silently cuts the other fees' total.
            paid += min(row.amount_paid or ZERO, row.amount_due or ZERO)
        else:
            previous += max(_balance(row), ZERO)

    for row in others:
        balance = _balance(row)
        if balance > ZERO:
            label = f"{_category_name(row)} ({row.get_fee_type_display()} {row.year})"
            row_discount = (row.discount_amount or ZERO) if show_discount else ZERO
            discount += row_discount
            lines.append({'label': label, 'amount': balance + row_discount})

    if len(lines) > MAX_LINES:
        folded = sum((line['amount'] for line in lines[MAX_LINES - 1:]), ZERO)
        lines = lines[:MAX_LINES - 1] + [{'label': 'Other charges', 'amount': folded}]

    current = sum((line['amount'] for line in lines), ZERO)
    return {
        'lines': lines,
        'current_total': current,
        'discount': discount,
        'previous_unpaid': previous,
        'paid': paid,
        'total_payable': max(current - discount + previous - paid, ZERO),
        'academic_year_id': academic_year_id,
    }


def build_vouchers(school, student_ids, year, month, only_unpaid=True, due_date=None):
    """Voucher dicts for the given students, sorted by class, roll number, name."""
    from academic_sessions.roster import placements_for, placement_label, placement_roll
    from students.models import Student

    student_ids = list(dict.fromkeys(student_ids))
    if not student_ids:
        return []
    config = voucher_config(school.finance_config)

    rows_by_student = {}
    rows = (
        FeePayment.objects
        .filter(school_id=school.id, student_id__in=student_ids)
        .select_related('monthly_category', 'annual_category')
    )
    for row in rows:
        rows_by_student.setdefault(row.student_id, []).append(row)

    students = {s.id: s for s in Student.objects.filter(school_id=school.id, id__in=student_ids)}

    kuickpay_numbers = {}
    # The same test a bank's enquiry goes through: a number printed while the biller is off is refused.
    kuickpay_on = config['print_kuickpay'] and enabled_mapping(school.id) is not None
    if kuickpay_on:
        # The one ACTIVE bill per student is the payable reference: Kuickpay recomputes its
        # amount from the ledger, so it covers arrears too, whatever month it was opened in.
        kuickpay_numbers = dict(
            KuickpayBill.objects.filter(
                school_id=school.id, student_id__in=student_ids, status=KuickpayBill.Status.ACTIVE,
            ).values_list('student_id', 'consumer_number')
        )

    computed = {}
    for sid in student_ids:
        if sid not in students:
            continue
        result = compute_voucher(
            rows_by_student.get(sid, []), year, month, show_discount=config['voucher_show']['discount'])
        if only_unpaid and result['total_payable'] <= ZERO:
            continue
        computed[sid] = result

    placements = placements_for(
        school.id, ((sid, c['academic_year_id']) for sid, c in computed.items()),
    )

    # A date picked when printing wins over the school's due day (printing after that day passed).
    due = due_date or date(year, month, due_day_for(school))
    vouchers = []
    for sid, result in computed.items():
        student = students[sid]
        enrollment = placements.get((sid, result['academic_year_id']))
        vouchers.append({
            'student_id': sid,
            'student_name': student.name,
            'parent_name': student.parent_name or student.guardian_name or '',
            'class_label': placement_label(enrollment, student) or '',
            'roll_number': placement_roll(enrollment, student) or '',
            'admission_number': student.admission_number or '',
            'voucher_number': f"{year}{month:02d}-{sid}",
            'kuickpay_number': kuickpay_numbers.get(sid, ''),
            'kuickpay_on': kuickpay_on,
            'month_label': f"{calendar.month_name[month]} {year}",
            'due_date': due,
            **result,
        })

    def _roll_key(value):
        text = str(value or '')
        return (0, int(text)) if text.isdigit() else (1, text)

    vouchers.sort(key=lambda v: (v['class_label'], _roll_key(v['roll_number']), v['student_name']))
    return vouchers


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

def voucher_json(v):
    """One voucher as JSON for the in-app preview (the same figures the PDF prints)."""
    return {
        **{k: v[k] for k in ('student_id', 'student_name', 'parent_name', 'class_label', 'roll_number',
                             'voucher_number', 'kuickpay_number', 'month_label')},
        'due_date': v['due_date'].isoformat(),
        'lines': [{'label': line['label'], 'amount': str(line['amount'])} for line in v['lines']],
        **{k: str(v[k]) for k in ('current_total', 'discount', 'previous_unpaid', 'paid', 'total_payable')},
    }


def school_contact_line(school):
    return ' | '.join(
        part for part in ((school.contact_phone or '').strip(), ' '.join((school.address or '').split())) if part
    )


def sample_voucher(school, config):
    """A made-up voucher for the settings screen. Its numbers are plainly not payable."""
    from core.school_time import school_today

    today = school_today(school.id)
    show_discount = config['voucher_show']['discount']
    discount = Decimal('500')
    lines = [
        {'label': 'Tuition', 'amount': Decimal('5000') - (ZERO if show_discount else discount)},
        {'label': 'Transport', 'amount': Decimal('1500')},
    ]
    current = sum((line['amount'] for line in lines), ZERO)
    shown_discount = discount if show_discount else ZERO
    previous, paid = Decimal('2000'), Decimal('1000')
    kuickpay_on = config['print_kuickpay'] and enabled_mapping(school.id) is not None
    return {
        'student_id': 0, 'student_name': 'Sample Student', 'parent_name': 'Sample Parent',
        'class_label': 'Class 1', 'roll_number': '1', 'admission_number': '', 'voucher_number': 'SAMPLE',
        'kuickpay_number': '0000000000000' if kuickpay_on else '', 'kuickpay_on': kuickpay_on,
        'month_label': f"{calendar.month_name[today.month]} {today.year}",
        'due_date': today.replace(day=due_day_for(school, config)),
        'lines': lines, 'current_total': current, 'discount': shown_discount, 'previous_unpaid': previous,
        'paid': paid, 'total_payable': current - shown_discount + previous - paid,
    }


def _note_lines(note, font, size, max_width):
    """The note on at most two lines."""
    from reportlab.lib.utils import simpleSplit

    lines = simpleSplit(note, font, size, max_width)
    return lines if len(lines) <= 2 else [lines[0], ' '.join(lines[1:])]


def _money(value):
    return f"{Decimal(value or 0):,.0f}"


def _fit(c, text, font, size, max_width):
    """Text shortened with an ellipsis until it fits max_width points."""
    text = str(text or '')
    if c.stringWidth(text, font, size) <= max_width:
        return text
    while text and c.stringWidth(text + '…', font, size) > max_width:
        text = text[:-1]
    return text + '…'


def render_vouchers_pdf(school, vouchers, student_copies_only=False, config=None):
    """student_copies_only: two students per strip (Student copy | Student copy), 6 per page, so a
    school that keeps its own record elsewhere prints half the paper. config: unsaved settings to try
    out (the sample voucher) instead of the school's saved ones."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    from core.pdf_branding import school_logo_png

    page_w, page_h = A4
    copy_w = page_w / 2
    pad = 5 * mm

    config = voucher_config(config if config is not None else school.finance_config)
    show = config['voucher_show']
    logo = school_logo_png(school) if show['logo'] else None
    logo_reader = ImageReader(io.BytesIO(logo[0])) if logo else None
    accounts = voucher_accounts(school, config)
    transfer = transfer_line(accounts, config)
    strips = strips_per_page(accounts)
    strip_h = page_h / strips
    roomy = strips == 2
    # The two transfer lines only fit with the rows a little closer together.
    detail_pitch, row_pitch = (3.7, 3.45) if roomy else (3.2, 2.8) if transfer else (3.6, ROW_PITCH)
    note = (config.get('voucher_note') or '').strip()
    contact = school_contact_line(school) if show['contact'] else ''
    stamp = voucher_stamp.stamp_data(school, config)

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"Fee vouchers - {school.name}")
    if stamp:
        voucher_stamp.define(c, stamp, 11 * mm)

    def draw_copy(x0, y_top, v, copy_label):
        inner_w = copy_w - 2 * pad
        x = x0 + pad
        y = y_top - pad

        # Header: logo, school name, copy label
        text_x = x
        if logo_reader:
            lh = 9 * mm
            lw = lh * logo[1] / logo[2]
            c.drawImage(logo_reader, x, y - lh, width=lw, height=lh, mask='auto')
            text_x = x + lw + 2 * mm
        label_w = c.stringWidth(copy_label, 'Helvetica-Bold', 7) + 3 * mm
        title_w = x + inner_w - text_x - label_w - 2 * mm
        # Long school names shrink before they get cut: the name is what a bank clerk reads first.
        name_size = 9.5
        while name_size > 7 and c.stringWidth(school.name, 'Helvetica-Bold', name_size) > title_w:
            name_size -= 0.5
        c.setFont('Helvetica-Bold', name_size)
        c.drawString(text_x, y - 3.5 * mm, _fit(c, school.name, 'Helvetica-Bold', name_size, title_w))
        c.setFont('Helvetica', 7)
        c.drawString(text_x, y - 7 * mm, _fit(c, f"Fee Voucher - {v['month_label']}", 'Helvetica', 7, title_w))
        if contact:
            c.setFont('Helvetica', 6)
            c.drawString(text_x, y - 9.9 * mm, _fit(c, contact, 'Helvetica', 6, x + inner_w - text_x))
        c.setFont('Helvetica-Bold', 7)
        c.roundRect(x + inner_w - label_w, y - 5.5 * mm, label_w, 4.5 * mm, 1 * mm)
        c.drawCentredString(x + inner_w - label_w / 2, y - 4.3 * mm, copy_label)
        y -= 11 * mm

        # Student details: two columns
        c.setLineWidth(0.4)
        c.line(x, y, x + inner_w, y)
        y -= detail_pitch * mm
        half = inner_w / 2
        details = [
            ('Voucher #', v['voucher_number'], 'Due date', v['due_date'].strftime('%d %b %Y')),
            ('Student', v['student_name'], 'Class', v['class_label']),
            ('Father/Guardian' if show['parent_name'] else '', v['parent_name'], 'Roll #', v['roll_number']),
        ]
        for l1, v1, l2, v2 in details:
            c.setFont('Helvetica', 6.5)
            if l1:
                c.drawString(x, y, f"{l1}:")
            c.drawString(x + half, y, f"{l2}:")
            c.setFont('Helvetica-Bold', 7)
            off1 = c.stringWidth(f"{l1}: ", 'Helvetica', 6.5)
            off2 = c.stringWidth(f"{l2}: ", 'Helvetica', 6.5)
            if l1:
                c.drawString(x + off1, y, _fit(c, v1, 'Helvetica-Bold', 7, half - off1 - 2 * mm))
            c.drawString(x + half + off2, y, _fit(c, v2, 'Helvetica-Bold', 7, half - off2))
            y -= detail_pitch * mm

        # Fee lines
        y -= 0.6 * mm
        c.setFillGray(0.9)
        c.rect(x, y - 1.2 * mm, inner_w, 4 * mm, stroke=0, fill=1)
        c.setFillGray(0)
        c.setFont('Helvetica-Bold', 7)
        c.drawString(x + 1 * mm, y, 'Particulars')
        c.drawRightString(x + inner_w - 1 * mm, y, 'Amount (Rs)')
        y -= 4.2 * mm
        # MAX_LINES fixes where this line falls, so every voucher has the same shape.
        rule_y = y - row_pitch * mm * MAX_LINES + 2.2 * mm
        c.line(x, rule_y, x + inner_w, rule_y)
        if stamp:
            # Between the labels and the amounts, and drawn first: a long fee name prints over it.
            voucher_stamp.place(c, x + inner_w * 0.62, rule_y + 1 * mm)
        c.setFont('Helvetica', 7)
        for line in v['lines']:
            c.drawString(x + 1 * mm, y, _fit(c, line['label'], 'Helvetica', 7, inner_w - 22 * mm))
            c.drawRightString(x + inner_w - 1 * mm, y, _money(line['amount']))
            y -= row_pitch * mm
        y -= row_pitch * mm * (MAX_LINES - len(v['lines']))

        totals = [('Current charges', v['current_total'], False)]
        if v.get('discount', ZERO) > ZERO:
            totals.append(('Less: discount', -v['discount'], False))
        totals.append(('Previous unpaid', v['previous_unpaid'], False))
        if v['paid'] > ZERO:
            totals.append(('Less: already paid', -v['paid'], False))
        totals.append(('Total payable', v['total_payable'], True))
        for label, amount, bold in totals:
            font = 'Helvetica-Bold' if bold else 'Helvetica'
            size = 8 if bold else 7
            c.setFont(font, size)
            c.drawString(x + 1 * mm, y, label)
            c.drawRightString(x + inner_w - 1 * mm, y, _money(amount))
            y -= row_pitch * mm

        # Payment boxes: each way to pay in its own box, so a parent never mixes the references.
        kuickpay = None
        if v['kuickpay_number']:
            kuickpay = ['Kuickpay voucher #', v['kuickpay_number'], 'Any bank app, ATM or agent']
        elif v.get('kuickpay_on'):
            # Never a silent blank: the parent would think Kuickpay is not offered at all.
            kuickpay = ['Kuickpay number not available yet.', 'Ask the school office.']
        boxes = []
        if kuickpay:
            boxes.append(('Pay via Kuickpay', kuickpay, None))
        for account in accounts:
            boxes.append((*account_box(account), voucher_qr.saved_text(config, account)))
        # A line of text, not one more box: there is no room for it.
        office_line = ' You can also pay at the office.' if boxes and config['print_office_line'] else ''
        if not boxes:
            boxes.append(('Payment', ['Pay at the school accounts office.'], None))

        gap = 2 * mm
        y_top_box = y + 0.5 * mm
        if roomy:
            # One under the other: side by side an IBAN and its QR no longer fit.
            placed = []
            for title, rows_, qr in boxes:
                height = (14 if title == 'Pay via Kuickpay' else 18) * mm
                placed.append((title, rows_, qr, x, y_top_box - height, inner_w, height))
                y_top_box -= height + gap
        else:
            height = 15 * mm
            # Kuickpay needs less width, which leaves the account room for its QR beside the IBAN.
            widths = [inner_w] if len(boxes) == 1 else [32.5 * mm, inner_w - gap - 32.5 * mm]
            placed, left = [], x
            for (title, rows_, qr), width in zip(boxes, widths):
                placed.append((title, rows_, qr, left, y_top_box - height, width, height))
                left += width + gap
            y_top_box -= height + gap
        text_size, text_pitch = (7.5, 3.3 * mm) if roomy else (6.3, 2.6 * mm)
        for title, rows_, qr, bx, by, box_w, box_h in placed:
            c.setLineWidth(0.5)
            c.roundRect(bx, by, box_w, box_h, 1.2 * mm)
            text_w = box_w - 3 * mm
            if qr:
                side = box_h - 2 * mm
                voucher_qr.draw(c, qr, bx + box_w - side - 1 * mm, by + 1 * mm, side)
                text_w -= side + 1 * mm
            ty = by + box_h - 3 * mm
            c.setFont('Helvetica-Bold', text_size + 0.5)
            c.drawString(bx + 1.5 * mm, ty, _fit(c, title, 'Helvetica-Bold', text_size + 0.5, text_w))
            for text in rows_:
                ty -= text_pitch
                is_number = text == v['kuickpay_number']
                font, size = ('Helvetica-Bold', text_size + 1.7) if is_number else ('Helvetica', text_size)
                c.setFont(font, size)
                c.drawString(bx + 1.5 * mm, ty, _fit(c, text, font, size, text_w))
        if transfer:
            # y_top_box is already one gap below the boxes.
            first = transfer.removesuffix(NO_SCREENSHOT).rstrip()
            for row, text in enumerate((first, NO_SCREENSHOT)):
                # Shrunk, never cut short: the school's number is at the end.
                size = 6.5 * min(1, inner_w / c.stringWidth(text, 'Helvetica-Bold', 6.5))
                c.setFont('Helvetica-Bold', size)
                c.drawString(x, y_top_box - (0.7 + 2.6 * row) * mm, text)

        # Footer: note + signature
        fy = y_top - strip_h + pad + 1 * mm
        c.setFont('Helvetica-Oblique', 6)
        note_lines = _note_lines(note, 'Helvetica-Oblique', 6, inner_w)
        for left_below, text in zip(range(len(note_lines) - 1, -1, -1), note_lines):
            c.drawString(x, fy + (3 + 2.4 * left_below) * mm, _fit(c, text, 'Helvetica-Oblique', 6, inner_w))
        c.setFont('Helvetica', 6.5)
        c.drawString(x, fy, f"Please pay by {v['due_date'].strftime('%d %b %Y')}.{office_line}")
        if stamp:
            c.setFont('Helvetica', 6)
            c.drawRightString(x + inner_w, fy - 2.5 * mm, 'No signature or stamp needed')
        elif show['signature']:
            c.line(x + inner_w - 28 * mm, fy + 0.5 * mm, x + inner_w, fy + 0.5 * mm)
            c.drawRightString(x + inner_w, fy - 2.5 * mm, 'Signature / Stamp')

    if student_copies_only:
        pairs = [(a, b) for a, b in zip(vouchers[0::2], vouchers[1::2] + [None])]
    else:
        pairs = [(v, v) for v in vouchers]
    for index, (left, right) in enumerate(pairs):
        slot = index % strips
        if index and slot == 0:
            c.showPage()
        y_top = page_h - slot * strip_h
        draw_copy(0, y_top, left, 'STUDENT COPY' if student_copies_only else 'SCHOOL COPY')
        if right is not None:
            draw_copy(copy_w, y_top, right, 'STUDENT COPY')

        # Cut lines: between the two copies and under the strip.
        c.saveState()
        c.setDash(3, 3)
        c.setLineWidth(0.4)
        c.setStrokeGray(0.5)
        c.line(copy_w, y_top - 3 * mm, copy_w, y_top - strip_h + 3 * mm)
        if slot < strips - 1:
            c.line(3 * mm, y_top - strip_h, page_w - 3 * mm, y_top - strip_h)
        c.restoreState()

    if not vouchers:
        c.setFont('Helvetica', 11)
        c.drawCentredString(page_w / 2, page_h / 2, 'No vouchers: nothing is due for the selected students.')
    c.showPage()
    c.save()
    return buffer.getvalue()
