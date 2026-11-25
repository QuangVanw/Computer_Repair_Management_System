from datetime import date, datetime, time, timedelta
from io import BytesIO

from flask import Blueprint, abort, current_app, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from fpdf import FPDF
from openpyxl import Workbook
from sqlalchemy import func

from . import db, now
from .common import listing, roles, search
from .models import Invoice, Part, Payment, STATUS, Ticket
from .repairs import DESK, ticket, visible_query

bp = Blueprint("reports", __name__)
CLOSED = ("delivered", "cancelled")
METHODS = {"cash": "Tiền mặt", "transfer": "Chuyển khoản"}


def period():
    today = now().date()
    try:
        start = date.fromisoformat(request.args.get("from") or today.replace(day=1).isoformat())
        end = date.fromisoformat(request.args.get("to") or today.isoformat())
        if not 0 <= (end - start).days <= 365:
            raise ValueError
        return start, end, datetime.combine(start, time.min), datetime.combine(end + timedelta(days=1), time.min)
    except (ValueError, OverflowError):
        abort(400, "Khoảng ngày không hợp lệ. Tối đa 366 ngày.")


def totals(column, start, stop):
    return (column >= start) & (column < stop)


def revenue(start, stop):
    daily = db.session.execute(
        db.select(func.date(Payment.created), func.sum(Payment.amount))
        .where(totals(Payment.created, start, stop)).group_by(func.date(Payment.created))
    )
    return {str(day): int(amount) for day, amount in daily}


@bp.get("/")
@login_required
def dashboard():
    query = visible_query()
    scoped = query.subquery()
    stats = [
        ("Phiếu sửa chữa", db.session.scalar(db.select(func.count()).select_from(scoped))),
        ("Thiết bị đang xử lý", db.session.scalar(db.select(func.count()).select_from(scoped)
                                                 .where(scoped.c.status.not_in(CLOSED)))),
    ]
    chart = {}
    if current_user.role in DESK:
        today = now().date()
        first = today - timedelta(days=6)
        start = datetime.combine(first, time.min)
        stop = datetime.combine(today + timedelta(days=1), time.min)
        daily = revenue(start, stop)
        chart = {(first + timedelta(days=i)).strftime("%d/%m"):
                 daily.get((first + timedelta(days=i)).isoformat(), 0) for i in range(7)}
        month = revenue(datetime.combine(today.replace(day=1), time.min), stop)
        stats.extend([
            ("Đã thu trong tháng", current_app.jinja_env.filters["money"](sum(month.values()))),
            ("Linh kiện tồn thấp", db.session.scalar(db.select(func.count()).select_from(Part)
                                                     .where(Part.quantity <= Part.minimum))),
            ("Tổng số linh kiện tồn", db.session.scalar(db.select(func.coalesce(func.sum(Part.quantity), 0)))),
        ])
    return render_template("dashboard.html", title="Tổng quan", stats=stats, chart=chart, status=STATUS,
                           recent=db.session.scalars(query.order_by(Ticket.id.desc()).limit(8)).all())


@bp.get("/reports")
@roles(*DESK)
def report():
    first, last, start, stop = period()
    daily = revenue(start, stop)
    counts = dict(db.session.execute(db.select(Ticket.status, func.count(Ticket.id))
                                     .where(totals(Ticket.created, start, stop))
                                     .group_by(Ticket.status)).all())
    return render_template("reports.html", title="Báo cáo", first=first, last=last, daily=daily,
                           total=sum(daily.values()), counts=counts, status=STATUS)


def spreadsheet_row(sheet, values):
    sheet.append(values)
    for cell in sheet[sheet.max_row]:
        if cell.data_type == "f":
            cell.data_type = "s"


@bp.get("/reports.xlsx")
@roles(*DESK)
def excel():
    _, _, start, stop = period()
    book = Workbook()
    sheet = book.active
    sheet.title = "Phiếu sửa chữa"
    spreadsheet_row(sheet, ["Mã phiếu", "Thiết bị", "Trạng thái", "Ngày tiếp nhận", "Hết hạn bảo hành"])
    for item in db.session.scalars(db.select(Ticket).where(totals(Ticket.created, start, stop)).order_by(Ticket.id)):
        spreadsheet_row(sheet, [item.code, item.device, STATUS[item.status], item.created, item.warranty_until])
    sheet = book.create_sheet("Thanh toán")
    spreadsheet_row(sheet, ["Hóa đơn", "Mã phiếu", "Số tiền (VND)", "Phương thức", "Thời gian"])
    query = (db.select(Payment, Invoice, Ticket).join(Invoice, Payment.invoice_id == Invoice.id)
             .join(Ticket, Invoice.ticket_id == Ticket.id).where(totals(Payment.created, start, stop))
             .order_by(Payment.id))
    for payment, invoice, item in db.session.execute(query):
        spreadsheet_row(sheet, [invoice.code, item.code, payment.amount, METHODS[payment.method], payment.created])
    for sheet in book:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = 29
    output = BytesIO()
    book.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name="bao-cao-sua-chua.xlsx", max_age=0)


@bp.get("/tickets/<int:key>/pdf/<kind>")
@login_required
def pdf(key, kind):
    item = ticket(key)
    if kind not in ("receipt", "invoice") or (kind == "invoice" and not item.invoice):
        abort(404)
    doc = FPDF()
    doc.add_page()
    try:
        doc.add_font("Unicode", fname=current_app.config["PDF_FONT"])
    except OSError:
        abort(400, "Chưa cấu hình đúng font PDF có hỗ trợ tiếng Việt.")
    doc.set_font("Unicode", size=17)
    doc.multi_cell(0, 10, "Phiếu tiếp nhận" if kind == "receipt" else "Hóa đơn dịch vụ", new_x="LMARGIN")
    doc.set_font("Unicode", size=11)
    lines = [f"Mã phiếu: {item.code}", f"Khách hàng: {item.customer.name}",
             f"Thiết bị: {item.device}", f"Tiếp nhận: {item.created:%d/%m/%Y %H:%M}"]
    if kind == "receipt":
        lines.extend([f"Sê-ri: {item.serial or '—'}", f"Tình trạng: {item.condition}"])
    else:
        invoice = item.invoice
        money = current_app.jinja_env.filters["money"]
        lines.append(f"Số hóa đơn: {invoice.code}")
        lines.extend(f"{line.name} × {line.quantity} · {money(line.total)}" for line in item.quotes)
        lines.extend([f"Tổng cộng: {money(invoice.total)}", f"Đã thu: {money(invoice.paid)}",
                      f"Còn lại: {money(invoice.total - invoice.paid)}"])
    for line in lines:
        doc.multi_cell(0, 7, line, new_x="LMARGIN")
    response = send_file(BytesIO(doc.output()), mimetype="application/pdf", as_attachment=True,
                         download_name=f"{item.code}-{kind}.pdf", max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.get("/warranties")
@roles(*DESK)
def warranties():
    from flask import url_for
    from .common import listing, search
    term = search()
    query = db.select(Ticket).where(Ticket.warranty_until.is_not(None),
                                   Ticket.code.contains(term, autoescape=True) | Ticket.device.contains(term, autoescape=True))
    today = now().date()
    state = request.args.get("state")
    if state == "active":
        query = query.where(Ticket.warranty_until >= today)
    if state == "expired":
        query = query.where(Ticket.warranty_until < today)
    return listing(query.order_by(Ticket.warranty_until.desc()), "Bảo hành",
                   ["Mã phiếu", "Thiết bị", "Hết hạn", "Tình trạng"],
                   lambda t: ([t.code, t.device, t.warranty_until.strftime("%d/%m/%Y"),
                               "Còn hạn" if t.warranty_until >= today else "Hết hạn"],
                              url_for("repairs.detail", key=t.id)),
                   filters=[("state", "Tình trạng", [("active", "Còn hạn"), ("expired", "Hết hạn")])])

@bp.get("/invoices")
@roles(*DESK)
def invoices():
    term = search()
    query = db.select(Invoice).join(Ticket, Invoice.ticket_id == Ticket.id)
    if term:
        condition = Ticket.code.contains(term, autoescape=True) | Ticket.device.contains(term, autoescape=True)
        code = term.upper().removeprefix("HD-")
        if code.isascii() and code.isdigit() and 0 < int(code) <= 2147483647:
            condition = condition | (Invoice.id == int(code))
        query = query.where(condition)
    state = request.args.get("state")
    if state == "paid":
        query = query.where(Invoice.paid == Invoice.total)
    elif state == "unpaid":
        query = query.where(Invoice.paid < Invoice.total)
    return listing(query.order_by(Invoice.id.desc()), "Hóa đơn",
                   ["Hóa đơn", "Ngày lập", "Tổng (₫)", "Đã thu (₫)", "Còn lại (₫)"],
                   lambda inv: ([inv.code, inv.created.strftime("%d/%m/%Y"),
                                 inv.total, inv.paid, inv.total - inv.paid],
                                url_for("repairs.detail", key=inv.ticket_id)),
                   filters=[("state", "Thanh toán", [("paid", "Đã thanh toán"), ("unpaid", "Còn số dư")])])
