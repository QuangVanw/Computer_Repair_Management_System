from datetime import timedelta
from io import BytesIO
from uuid import uuid4

from flask import Blueprint, abort, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from PIL import Image, ImageOps, UnidentifiedImageError

from . import db, now
from .common import commit, invalid, listing, number, record, roles, search, token, value
from .models import Customer, History, Invoice, Part, Payment, Photo, QuoteLine, Service, STATUS, Ticket, User
from .stock import change_stock

bp = Blueprint("repairs", __name__)
DESK = ("admin", "reception")
STAFF = (*DESK, "tech")
TRANSITIONS = {
    "received": {"inspect": "inspection", "cancel": "cancelled"},
    "inspection": {"quote": "quoted", "cancel": "cancelled"},
    "quoted": {"send": "pending", "revise": "inspection", "cancel": "cancelled"},
    "pending": {"approve": "repairing", "revise": "inspection", "cancel": "cancelled"},
    "repairing": {"complete": "completed"},
    "completed": {"deliver": "delivered"},
}
LABELS = {
    "inspect": "Bắt đầu kiểm tra", "quote": "Lập báo giá", "send": "Gửi chờ duyệt",
    "revise": "Kiểm tra lại", "approve": "Duyệt báo giá", "complete": "Hoàn thành",
    "deliver": "Bàn giao", "cancel": "Hủy phiếu",
}
ACTIONS = {
    "admin": set(LABELS), "reception": {"send", "approve", "cancel", "revise", "deliver"},
    "tech": {"inspect", "quote", "complete", "revise"}, "customer": {"approve"},
}


def visible_query():
    query = db.select(Ticket)
    if current_user.role == "customer":
        query = query.where(Ticket.customer_id == current_user.customer_id)
    if current_user.role == "tech":
        query = query.where(Ticket.tech_id == current_user.id)
    return query


def ticket(key, lock=False):
    item = record(Ticket, key, lock)
    if current_user.role == "customer" and item.customer_id != current_user.customer_id:
        abort(404)
    if current_user.role == "tech" and item.tech_id != current_user.id:
        abort(404)
    return item


def log(item, message):
    db.session.add(History(ticket_id=item.id, actor_id=current_user.id, text=message))


def technicians():
    return User.query.filter_by(role="tech", enabled=True).order_by(User.name).all()


@bp.get("/tickets")
@login_required
def index():
    term = search()
    query = visible_query().where(Ticket.code.contains(term, autoescape=True)
                                  | Ticket.device.contains(term, autoescape=True))
    status = request.args.get("status")
    if status in STATUS:
        query = query.where(Ticket.status == status)
    return listing(query.order_by(Ticket.id.desc()), "Phiếu sửa chữa",
                   ["Mã phiếu", "Thiết bị", "Trạng thái", "Ngày tiếp nhận"],
                   lambda t: ([t.code, t.device, STATUS[t.status], t.created.strftime("%d/%m/%Y")],
                              url_for("repairs.detail", key=t.id)),
                   filters=[("status", "Trạng thái", STATUS.items())],
                   primary=("Tiếp nhận thiết bị", url_for("repairs.create")) if current_user.role in DESK else None)


def encode_photo(upload):
    try:
        with Image.open(upload.stream, formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > 20_000_000:
                raise ValueError("Ảnh vượt quá 20 megapixel.")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1600, 1600))
            out = BytesIO()
            image.save(out, format="JPEG", quality=82)
            if out.tell() > 2_500_000:
                raise ValueError("Ảnh đã xử lý vượt quá giới hạn.")
            return out.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("Chỉ chấp nhận ảnh JPEG, PNG hoặc WebP hợp lệ.") from error


@bp.route("/tickets/new", methods=["GET", "POST"])
@roles(*DESK)
def create():
    if request.method == "POST":
        try:
            uploads = [f for f in request.files.getlist("photos") if f.filename]
            if len(uploads) > 4:
                raise ValueError("Có thể đính kèm tối đa 4 ảnh.")
            item = Ticket(code="SC-" + uuid4().hex[:20].upper(),
                          customer_id=record(Customer, number("customer_id")).id,
                          device=value("device", 160), serial=value("serial", 120, False),
                          condition=value("condition", 3000))
            item.photos = [Photo(data=encode_photo(upload)) for upload in uploads]
            db.session.add(item)
            db.session.flush()
            log(item, "Tiếp nhận thiết bị")
            commit("Đã tạo phiếu tiếp nhận.")
            return redirect(url_for("repairs.detail", key=item.id))
        except ValueError as error:
            invalid(error)
    customers = Customer.query.order_by(Customer.name).all()
    return render_template("intake.html", title="Tiếp nhận thiết bị", customers=customers, values=request.form)


@bp.get("/tickets/<int:key>")
@login_required
def detail(key):
    item = ticket(key)
    role = current_user.role
    actions = [(a, LABELS[a]) for a in TRANSITIONS.get(item.status, {}) if a in ACTIONS[role]]
    editable = role in ("admin", "tech") and item.status == "inspection"
    return render_template("ticket.html", title=item.code, item=item, status=STATUS, actions=actions,
                           desk=role in DESK, staff=role in STAFF, editable=editable,
                           technicians=technicians() if role in DESK else [],
                           services=Service.query.order_by(Service.name).all() if editable else [],
                           parts=Part.query.order_by(Part.name).all() if editable else [],
                           token=uuid4().hex, total=sum(line.total for line in item.quotes))


@bp.get("/tickets/<int:key>/photos/<int:photo_id>")
@login_required
def photo(key, photo_id):
    ticket(key)
    image = record(Photo, photo_id)
    if image.ticket_id != key:
        abort(404)
    response = send_file(BytesIO(image.data), mimetype="image/jpeg", max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.post("/tickets/<int:key>/<action>")
@login_required
def update(key, action):
    operations = {
        "assign": assign, "line": add_line, "remove-line": remove_line, "use": use_line,
        "pay": pay, "note": note, "warranty": warranty,
    }
    try:
        item = ticket(key, True)
        if action in operations:
            operations[action](item)
        else:
            advance(item, action)
        commit("Đã cập nhật phiếu.")
    except ValueError as error:
        invalid(error)
    return redirect(url_for("repairs.detail", key=key))


def require(*allowed):
    if current_user.role not in allowed:
        abort(403)


def active(item):
    if item.status in ("delivered", "cancelled"):
        raise ValueError("Phiếu đã đóng.")


def assign(item):
    require(*DESK)
    active(item)
    user = record(User, number("tech_id"))
    if user.role != "tech" or not user.enabled:
        raise ValueError("Kỹ thuật viên không hoạt động.")
    item.tech_id = user.id
    log(item, f"Phân công {user.name}")


def note(item):
    require(*STAFF)
    active(item)
    log(item, value("note", 600))


def add_line(item):
    require("admin", "tech")
    if item.status != "inspection":
        raise ValueError("Chỉ chỉnh sửa báo giá trong giai đoạn kiểm tra.")
    kind = value("kind", 10)
    if kind not in ("service", "part"):
        raise ValueError("Loại hạng mục không hợp lệ.")
    catalog = record(Service if kind == "service" else Part, number("catalog_id"))
    if len(item.quotes) >= 100:
        raise ValueError("Báo giá giới hạn 100 dòng.")
    db.session.add(QuoteLine(ticket_id=item.id, part_id=catalog.id if kind == "part" else None,
                             name=catalog.name, price=catalog.price, quantity=number("quantity", 1, 100),
                             warranty_days=catalog.warranty_days if kind == "service" else 0))
    log(item, f"Thêm hạng mục {catalog.name}")


def selected_line(item):
    line = record(QuoteLine, number("line_id"))
    if line.ticket_id != item.id:
        abort(404)
    return line


def remove_line(item):
    require("admin", "tech")
    if item.status != "inspection":
        raise ValueError("Báo giá đã khóa.")
    line = selected_line(item)
    db.session.delete(line)
    log(item, f"Bỏ hạng mục {line.name}")


def use_line(item):
    require("admin", "tech")
    if item.status != "repairing":
        raise ValueError("Chỉ xác nhận linh kiện khi đang sửa.")
    line = selected_line(item)
    if not line.part_id:
        raise ValueError("Hạng mục này là dịch vụ.")
    if not line.used:
        part = record(Part, line.part_id, True)
        change_stock(part, -line.quantity, "Sử dụng linh kiện sửa chữa", uuid4().hex, item.id)
        line.used = True
        log(item, f"Đã sử dụng {line.quantity} × {line.name}")


def advance(item, action):
    if action not in ACTIONS[current_user.role]:
        abort(403)
    target = TRANSITIONS.get(item.status, {}).get(action)
    if not target:
        raise ValueError("Thao tác không phù hợp trạng thái hiện tại.")
    if action == "quote" and not item.quotes:
        raise ValueError("Cần có ít nhất một hạng mục.")
    if action == "send":
        item.approval_token = uuid4().hex
    if action == "approve" and token() != item.approval_token:
        raise ValueError("Báo giá đã thay đổi. Hãy kiểm tra phiên bản hiện tại trước khi duyệt.")
    if action == "complete":
        if any(line.part_id and not line.used for line in item.quotes):
            raise ValueError("Cần xác nhận sử dụng tất cả linh kiện.")
        db.session.add(Invoice(ticket_id=item.id, total=sum(line.total for line in item.quotes)))
    if action == "deliver":
        if item.invoice.paid != item.invoice.total:
            raise ValueError("Hóa đơn còn số dư cần thanh toán.")
        days = max((line.warranty_days for line in item.quotes), default=0)
        item.warranty_until = now().date() + timedelta(days=days) if days else None
    item.status = target
    log(item, LABELS[action])


def pay(item):
    require(*DESK)
    if item.status != "completed":
        raise ValueError("Chỉ thu tiền cho phiếu đã hoàn thành và chưa bàn giao.")
    operation = token()
    if db.session.scalar(db.select(Payment.id).where(Payment.token == operation).with_for_update()):
        return
    invoice = record(Invoice, item.invoice.id, True)
    amount = number("amount", 1, 99999999999999)
    method = value("method", 20)
    if method not in ("cash", "transfer") or invoice.paid + amount > invoice.total:
        raise ValueError("Phương thức hoặc số tiền thanh toán không hợp lệ.")
    invoice.paid += amount
    db.session.add(Payment(invoice_id=invoice.id, amount=amount, method=method,
                           actor_id=current_user.id, token=operation))
    log(item, f"Đã ghi nhận thanh toán {amount:,} ₫")


def warranty(item):
    require(*DESK)
    if item.status != "delivered":
        raise ValueError("Chỉ cập nhật bảo hành sau bàn giao.")
    days = number("days", 0, 3650)
    item.warranty_until = now().date() + timedelta(days=days) if days else None
    log(item, f"Cập nhật bảo hành: {item.warranty_until or 'không áp dụng'}")


@bp.get("/lookup")
def lookup():
    code = request.args.get("code", "").strip().upper()[:24]
    item = db.session.execute(db.select(Ticket.status).where(Ticket.code == code)).first() if code else None
    return render_template("lookup.html", title="Tra cứu sửa chữa", code=code,
                           result=STATUS[item.status] if item else None)