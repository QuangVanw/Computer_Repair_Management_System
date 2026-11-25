import re

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import generate_password_hash, check_password_hash

from . import db
from .common import commit, form, invalid, listing, number, record, roles, search, value
from .models import Customer, ROLES, User

bp = Blueprint("auth", __name__)
DUMMY = generate_password_hash("invalid-account-placeholder")


@bp.route("/login", methods=["GET", "POST"])
def signin():
    if current_user.is_authenticated:
        return redirect(url_for("reports.dashboard"))
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first() if len(username) <= 60 else None
        verified = len(password) <= 128 and check_password_hash(user.password_hash if user else DUMMY, password)
        if verified and user and user.enabled:
            login_user(user)
            return redirect(url_for("reports.dashboard"))
        flash("Tên đăng nhập hoặc mật khẩu không đúng.", "danger")
    return render_template("login.html")


@bp.post("/logout")
@login_required
def signout():
    logout_user()
    return redirect(url_for("auth.signin"))


@bp.route("/password", methods=["GET", "POST"])
@login_required
def password():
    if request.method == "POST":
        try:
            if not current_user.verify(value("current", 128)):
                raise ValueError("Mật khẩu hiện tại không đúng.")
            change_password(current_user)
            commit("Đã đổi mật khẩu.")
            return redirect(url_for("reports.dashboard"))
        except ValueError as error:
            invalid(error)
    return form("Đổi mật khẩu", [
        ("current", "Mật khẩu hiện tại", "password", True),
        ("password", "Mật khẩu mới", "password", True),
    ])


def change_password(user):
    password = value("password", 128)
    if len(password) < 10:
        raise ValueError("Mật khẩu cần ít nhất 10 ký tự.")
    user.set_password(password)


@bp.get("/accounts")
@roles("admin")
def accounts():
    query = db.select(User).where(User.username.contains(search(), autoescape=True)
                                 | User.name.contains(search(), autoescape=True))
    role = request.args.get("role")
    if role in ROLES:
        query = query.where(User.role == role)
    return listing(query.order_by(User.id.desc()), "Tài khoản",
                   ["Tên đăng nhập", "Họ tên", "Vai trò", "Trạng thái"],
                   lambda u: ([u.username, u.name, ROLES[u.role], "Hoạt động" if u.enabled else "Đã khóa"],
                              url_for("auth.account", key=u.id)),
                   filters=[("role", "Vai trò", ROLES.items())],
                   primary=("Tạo tài khoản", url_for("auth.account")))


@bp.route("/accounts/new", methods=["GET", "POST"])
@bp.route("/accounts/<int:key>", methods=["GET", "POST"])
@roles("admin")
def account(key=None):
    user = record(User, key) if key else User(enabled=True)
    customers = db.session.scalars(db.select(Customer).order_by(Customer.name)).all()
    if request.method == "POST":
        try:
            # Serialize administrator edits so all active admins cannot be removed concurrently.
            db.session.scalars(db.select(User).where(User.role == "admin").order_by(User.id)
                               .with_for_update().execution_options(populate_existing=True)).all()
            if key:
                user = record(User, key, True)
            if current_user.role != "admin" or not current_user.enabled:
                abort(403)
            username = value("username", 60).lower()
            role = value("role", 15)
            enabled = value("enabled", 1) == "1"
            if not re.fullmatch(r"[a-z0-9_.-]{3,60}", username) or role not in ROLES:
                raise ValueError("Tên đăng nhập hoặc vai trò không hợp lệ.")
            if key == current_user.id and (role != "admin" or not enabled):
                raise ValueError("Bạn không thể tự khóa hoặc hạ quyền tài khoản.")
            user.username = username
            user.name = value("name", 120)
            user.role = role
            user.enabled = enabled
            user.customer_id = record(Customer, number("customer_id")).id if role == "customer" else None
            if not key or request.form.get("password"):
                change_password(user)
            db.session.add(user)
            commit("Đã lưu tài khoản.")
            return redirect(url_for("auth.accounts"))
        except ValueError as error:
            invalid(error)
    return form("Tài khoản", [
        ("username", "Tên đăng nhập", "text", True), ("name", "Họ tên", "text", True),
        ("role", "Vai trò", list(ROLES.items()), True),
        ("enabled", "Trạng thái", [("1", "Hoạt động"), ("0", "Khóa")], True),
        ("customer_id", "Hồ sơ liên kết nếu là khách hàng", [(c.id, f"{c.name} · {c.phone}") for c in customers], False),
        ("password", "Mật khẩu (ít nhất 10 ký tự)", "password", not key),
    ], {"username": user.username, "name": user.name, "role": user.role,
        "enabled": int(user.enabled), "customer_id": user.customer_id})