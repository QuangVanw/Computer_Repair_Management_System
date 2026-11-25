from uuid import uuid4

from flask import Blueprint, redirect, render_template, request, url_for
from flask_login import current_user

from . import db
from .common import commit, form, invalid, listing, number, record, roles, search, token, value
from .models import Movement, Part

bp = Blueprint("stock", __name__)


def change_stock(part, delta, note, operation, ticket_id=None):
    if not 0 <= part.quantity + delta <= 2147483647:
        raise ValueError("Tồn kho không đủ hoặc số lượng vượt giới hạn.")
    part.quantity += delta
    db.session.add(Movement(part_id=part.id, delta=delta, note=note, token=operation,
                            actor_id=current_user.id, ticket_id=ticket_id))


@bp.get("/stock")
@roles("admin", "reception")
def index():
    query = db.select(Part).where(Part.name.contains(search(), autoescape=True)
                                 | Part.sku.contains(search(), autoescape=True))
    if request.args.get("level") == "low":
        query = query.where(Part.quantity <= Part.minimum)
    return listing(query.order_by(Part.name), "Kho linh kiện",
                   ["Mã SKU", "Linh kiện", "Tồn kho", "Ngưỡng", "Đơn giá (₫)", "Cảnh báo"],
                   lambda p: ([p.sku, p.name, p.quantity, p.minimum, p.price,
                               "Tồn thấp" if p.quantity <= p.minimum else "Đủ tồn"],
                              url_for("stock.part", key=p.id)),
                   filters=[("level", "Tồn kho", [("low", "Tồn thấp")])],
                   primary=("Thêm linh kiện", url_for("stock.part_edit")))


@bp.get("/stock/<int:key>")
@roles("admin", "reception")
def part(key):
    item = record(Part, key)
    page = db.paginate(db.select(Movement).where(Movement.part_id == key)
                       .order_by(Movement.id.desc()), per_page=12)
    return render_template("part.html", title=item.name, part=item, page=page,
                           query=request.args.to_dict(), token=uuid4().hex)


@bp.post("/stock/<int:key>/adjust")
@roles("admin", "reception")
def adjust(key):
    try:
        item = record(Part, key, True)
        operation = token()
        direction = value("direction", 3)
        if direction not in ("in", "out"):
            raise ValueError("Loại giao dịch không hợp lệ.")
        if not db.session.scalar(db.select(Movement.id).where(Movement.token == operation).with_for_update()):
            amount = number("quantity", 1, 1000000)
            change_stock(item, amount if direction == "in" else -amount, value("note", 255), operation)
        commit("Đã ghi nhận giao dịch kho.")
    except ValueError as error:
        invalid(error)
    return redirect(url_for("stock.part", key=key))


@bp.route("/stock/new", methods=["GET", "POST"])
@bp.route("/stock/<int:key>/edit", methods=["GET", "POST"])
@roles("admin", "reception")
def part_edit(key=None):
    item = record(Part, key) if key else Part()
    if request.method == "POST":
        try:
            item.sku = value("sku", 60).upper()
            item.name = value("name", 120)
            item.minimum = number("minimum", 0, 1000000)
            item.price = number("price", 0, 9999999999)
            db.session.add(item)
            commit("Đã lưu linh kiện.")
            return redirect(url_for("stock.part", key=item.id))
        except ValueError as error:
            invalid(error)
    return form("Thông tin linh kiện", [
        ("sku", "Mã SKU", "text", True), ("name", "Tên linh kiện", "text", True),
        ("minimum", "Ngưỡng tồn", "number", True), ("price", "Đơn giá (₫)", "number", True),
    ], vars(item))