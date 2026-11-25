import os
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from openpyxl import load_workbook
from PIL import Image

from app import db
from app.models import Invoice, Movement, Part, Payment, Ticket, User
from conftest import PASSWORD


def csrf(client, path):
    response = client.get(path)
    assert response.status_code == 200, response.status_code
    return re.search(rb'name="csrf_token" value="([^"]+)"', response.data)[1].decode()


def login(client, user, password=PASSWORD):
    return client.post("/login", data={"username": user, "password": password,
                                      "csrf_token": csrf(client, "/login")})


def post(client, path, source, **values):
    return client.post(path, data={**values, "csrf_token": csrf(client, source)})


def intake(client, app, photo=None):
    values = {"customer_id": app.config["TEST_CUSTOMER_ID"], "device": "Máy tính ASUS",
              "condition": "Màn hình chập chờn.", "serial": "ASUS-100"}
    if photo is not None:
        values["photos"] = (photo, "may.png")
    response = post(client, "/tickets/new", "/tickets/new", **values)
    assert response.status_code == 302
    return response.location


def test_login_csrf_roles(app):
    client = app.test_client()
    assert client.get("/").status_code == 302
    assert client.post("/login", data={"username": "admin", "password": PASSWORD}).status_code == 400
    assert b"alert-danger" in login(client, "admin", "wrong").data
    assert login(client, "reception").status_code == 302
    assert client.get("/accounts").status_code == 403
    assert client.get("/customers").status_code == 200
    assert post(client, "/logout", "/").status_code == 302
    assert client.get("/tickets").status_code == 302
    with app.app_context():
        assert User.query.filter_by(username="admin").one().password_hash != PASSWORD


def test_full_repair_workflow(app):
    reception, tech, customer, outsider = (app.test_client() for _ in range(4))
    for client, user in zip((reception, tech, customer, outsider), ("reception", "tech", "customer", "other")):
        assert login(client, user).status_code == 302
    image = BytesIO()
    Image.new("RGB", (30, 30), "blue").save(image, format="PNG")
    image.seek(0)
    url = intake(reception, app, image)

    with app.app_context():
        item = Ticket.query.one()
        code = item.code
        photo_url = f"{url}/photos/{item.photos[0].id}"
        tech_id = User.query.filter_by(username="tech").one().id
    assert b"SC-" in reception.get(url).data
    for path in (url, photo_url, f"{url}/pdf/receipt"):
        assert outsider.get(path).status_code == 404
    assert code.encode() not in outsider.get("/").data
    assert outsider.get("/tickets/new").status_code == 403
    assert post(customer, f"{url}/assign", url, tech_id=tech_id).status_code == 403
    assert tech.get(url).status_code == 404
    assert customer.get(photo_url).mimetype == "image/jpeg"
    assert "Tiếp nhận".encode() in app.test_client().get("/lookup", query_string={"code": code}).data

    def action(client, name, **data):
        assert post(client, f"{url}/{name}", url, **data).status_code == 302

    action(reception, "assign", tech_id=tech_id)
    action(tech, "inspect")
    action(tech, "quote")  # Empty quotes must remain editable.
    action(tech, "line", kind="part", catalog_id=1, quantity=2)
    action(tech, "line", kind="service", catalog_id=1, quantity=1)
    action(tech, "quote")
    action(reception, "send")
    with app.app_context():
        stale = Ticket.query.one().approval_token
    action(reception, "revise")
    action(tech, "quote")
    action(reception, "send")
    action(customer, "approve", token=stale)
    with app.app_context():
        assert Ticket.query.one().status == "pending"
        approval = Ticket.query.one().approval_token
    action(customer, "approve", token=approval)
    action(tech, "complete")  # Confirmation of part use is required.
    with app.app_context():
        assert Ticket.query.one().status == "repairing"
        assert Invoice.query.count() == 0
        line = next(line for line in Ticket.query.one().quotes if line.part_id)
        line_id = line.id
    action(tech, "use", line_id=line_id)
    action(tech, "use", line_id=line_id)
    action(tech, "complete")
    action(reception, "deliver")  # Full payment is required first.
    action(reception, "pay", token=uuid4().hex, amount=260000, method="cash")
    payment_token = uuid4().hex
    action(reception, "pay", token=payment_token, amount=100000, method="cash")
    action(reception, "pay", token=payment_token, amount=100000, method="cash")
    with app.app_context():
        assert Part.query.one().quantity == 3
        assert Movement.query.one().delta == -2
        assert Invoice.query.one().paid == 100000
        assert Ticket.query.one().status == "completed"
    action(reception, "pay", token=uuid4().hex, amount=150000, method="transfer")
    action(reception, "deliver")
    with app.app_context():
        assert Ticket.query.one().status == "delivered"
        assert Ticket.query.one().warranty_until is not None
        assert Invoice.query.one().paid == Invoice.query.one().total == 250000
        assert Payment.query.count() == 2
    if Path(app.config["PDF_FONT"]).is_file():
        for path in (f"{url}/pdf/receipt", f"{url}/pdf/invoice"):
            pdf = customer.get(path)
            assert pdf.status_code == 200
            assert pdf.data.startswith(b"%PDF")
    assert b"HD-000001" in reception.get("/invoices?state=paid&q=HD-000001").data
    export = reception.get("/reports.xlsx")
    assert load_workbook(BytesIO(export.data))["Thanh toán"].max_row == 3
    assert reception.get("/reports").status_code == 200
    assert code.encode() in reception.get("/warranties?state=active").data


def test_stock_adjustment(app):
    client = app.test_client()
    login(client, "admin")
    path = "/stock/1"
    for quantity, operation in [(10, uuid4().hex), (3, "a" * 32), (3, "a" * 32)]:
        assert post(client, path + "/adjust", path, direction="out", quantity=quantity,
                    note="Kiểm kê", token=operation).status_code == 302
    with app.app_context():
        assert Part.query.one().quantity == 2
        assert Movement.query.count() == 1
    assert b"P-001" in client.get("/stock?level=low").data

@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="Cần InnoDB để kiểm tra khóa dòng.")
def test_concurrent_stock_retry(app):
    clients = [app.test_client(), app.test_client()]
    path = "/stock/1"
    tokens = []
    for client in clients:
        login(client, "admin")
        tokens.append(csrf(client, path))
    operation = uuid4().hex
    barrier = Barrier(2)

    def submit(index):
        barrier.wait(timeout=5)
        return clients[index].post(path + "/adjust", data={
            "csrf_token": tokens[index], "direction": "out", "quantity": 3,
            "note": "Xuất kho", "token": operation,
        }).status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert list(workers.map(submit, range(2))) == [302, 302]
    with app.app_context():
        assert Part.query.one().quantity == 2
        assert Movement.query.count() == 1
