import re

from flask import Blueprint, redirect, render_template, request, url_for

from . import db
from .common import commit, form, invalid, listing, number, record, roles, search, value
from .models import Customer, Service, Ticket

bp = Blueprint("desk", __name__)


@bp.get("/customers")
@roles("admin", "reception")
def customers():
    query = db.select(Customer).where(Customer.name.contains(search(), autoescape=True)
                                     | Customer.phone.contains(search(), autoescape=True))
    return listing(query.order_by(Customer.id.desc()), "Khách hàng", ["Họ tên", "Điện thoại", "Email"],
                   lambda c: ([c.name, c.phone, c.email], url_for("desk.customer", key=c.id)),
                   primary=("Thêm khách hàng", url_for("desk.customer_edit")))


@bp.get("/customers/<int:key>")
@roles("admin", "reception")
def customer(key):
    c = record(Customer, key)
    tickets = db.paginate(db.select(Ticket).where(Ticket.customer_id == key).order_by(Ticket.id.desc()), per_page=12)
    from .models import STATUS
    return render_template("customer.html", customer=c, page=tickets, status=STATUS,
                           query=request.args.to_dict(), title=c.name)


@bp.route("/customers/new", methods=["GET", "POST"])
@bp.route("/customers/<int:key>/edit", methods=["GET", "POST"])
@roles("admin", "reception")
def customer_edit(key=None):
    c = record(Customer, key) if key else Customer()
    if request.method == "POST":
        try:
            name = value("name", 120)
            phone = value("phone", 30)
            email = value("email", 254, False)
            address = value("address", 255, False)
            if not re.fullmatch(r"\+?[0-9 .()-]{7,29}", phone) or not 7 <= sum(ch.isdigit() for ch in phone) <= 15:
                raise ValueError("Số điện thoại không hợp lệ.")
            if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
                raise ValueError("Email không hợp lệ.")
            c.name, c.phone, c.email, c.address = name, phone, email, address
            db.session.add(c)
            commit("Đã lưu khách hàng.")
            return redirect(url_for("desk.customer", key=c.id))
        except ValueError as error:
            invalid(error)
    return form("Hồ sơ khách hàng", [
        ("name", "Họ tên", "text", True), ("phone", "Điện thoại", "tel", True),
        ("email", "Email", "email", False), ("address", "Địa chỉ", "text", False),
    ], vars(c))


@bp.get("/services")
@roles("admin", "reception")
def services():
    return listing(db.select(Service).where(Service.name.contains(search(), autoescape=True)).order_by(Service.name),
                   "Dịch vụ", ["Tên dịch vụ", "Đơn giá (₫)", "Bảo hành (ngày)"],
                   lambda s: ([s.name, s.price, s.warranty_days], url_for("desk.service", key=s.id)),
                   primary=("Thêm dịch vụ", url_for("desk.service")))


@bp.route("/services/new", methods=["GET", "POST"])
@bp.route("/services/<int:key>", methods=["GET", "POST"])
@roles("admin", "reception")
def service(key=None):
    s = record(Service, key) if key else Service()
    if request.method == "POST":
        try:
            s.name = value("name", 120)
            s.price = number("price", 0, 9999999999)
            s.warranty_days = number("warranty_days", 0, 3650)
            db.session.add(s)
            commit("Đã lưu dịch vụ.")
            return redirect(url_for("desk.services"))
        except ValueError as error:
            invalid(error)
    return form("Thông tin dịch vụ", [
        ("name", "Tên dịch vụ", "text", True), ("price", "Đơn giá (₫)", "number", True),
        ("warranty_days", "Bảo hành (ngày)", "number", True),
    ], vars(s))