import re
from functools import wraps

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import select

from . import db


def roles(*allowed):
    def decorate(view):
        @wraps(view)
        @login_required
        def guarded(*args, **kwargs):
            if current_user.role not in allowed:
                abort(403)
            return view(*args, **kwargs)
        return guarded
    return decorate


def record(model, key, lock=False):
    if lock:
        row = db.session.scalar(select(model).where(model.id == key).with_for_update()
                                .execution_options(populate_existing=True))
    else:
        row = db.session.get(model, key)
    if row is None:
        abort(404)
    return row


def value(key, limit, required=True):
    result = request.form.get(key, "").strip()
    if len(result) > limit or (required and not result):
        raise ValueError(f"Trường {key} phải có tối đa {limit} ký tự và đáp ứng yêu cầu bắt buộc.")
    return result


def number(key, low=1, high=999999):
    raw = value(key, 16)
    if not re.fullmatch(r"[0-9]+", raw) or not low <= int(raw) <= high:
        raise ValueError(f"Trường {key} phải là số nguyên từ {low} đến {high}.")
    return int(raw)


def token():
    raw = value("token", 36)
    if not re.fullmatch(r"[0-9a-f]{32}", raw):
        raise ValueError("Mã thao tác không hợp lệ. Hãy tải lại trang.")
    return raw


def commit(message):
    db.session.commit()
    flash(message, "success")


def invalid(error):
    db.session.rollback()
    flash(str(error), "danger")


def listing(query, title, columns, row, fields=(), filters=(), primary=None):
    page = db.paginate(query, per_page=12, max_per_page=12, error_out=False)
    return render_template("list.html", title=title, page=page, columns=columns,
                           rows=[row(item) for item in page.items], fields=fields,
                           filters=filters, primary=primary, query=request.args.to_dict())


def form(title, fields, values=None):
    return render_template("form.html", title=title, fields=fields,
                           values=request.form if request.method == "POST" else values or {})


def search():
    return request.args.get("q", "").strip()[:120]