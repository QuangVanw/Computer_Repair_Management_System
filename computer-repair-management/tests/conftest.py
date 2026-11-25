import os
from threading import Thread

import pytest
from flask_migrate import upgrade
from sqlalchemy import make_url
from werkzeug.serving import make_server

from app import create_app, db
from app.models import Customer, Part, Service, User

PASSWORD = "Test-password-2026"


@pytest.fixture
def app(tmp_path):
    uri = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'test.sqlite').as_posix()}"
    url = make_url(uri)
    mysql = url.get_backend_name() in ("mysql", "mariadb")
    if mysql and not (url.database or "").endswith("_test"):
        pytest.fail("TEST_DATABASE_URL phải trỏ tới database riêng có hậu tố _test.")
    if not mysql and os.getenv("TEST_DATABASE_URL"):
        pytest.fail("Chỉ đặt TEST_DATABASE_URL khi kiểm thử MySQL/MariaDB.")
    application = create_app({
        "TESTING": True, "SECRET_KEY": "pytest-secret",
        "SQLALCHEMY_DATABASE_URI": uri,
        "SQLALCHEMY_ENGINE_OPTIONS": {"isolation_level": "READ COMMITTED"} if mysql else {},
    })
    with application.app_context():
        if mysql:
            assert not db.inspect(db.engine).get_table_names(), "Database kiểm thử phải trống."
        upgrade()
        try:
            customers = [Customer(name="Nguyễn Minh An", phone="0901234567"),
                         Customer(name="Trần Hải", phone="0901234568")]
            db.session.add_all(customers)
            db.session.flush()
            accounts = [("admin", "admin", None), ("reception", "reception", None),
                        ("tech", "tech", None), ("customer", "customer", customers[0].id),
                        ("other", "customer", customers[1].id)]
            for username, role, customer_id in accounts:
                user = User(username=username, name=username.title(), role=role, customer_id=customer_id)
                user.set_password(PASSWORD)
                db.session.add(user)
            db.session.add_all([Part(sku="P-001", name="SSD", quantity=5, minimum=2, price=100000),
                                Service(name="Vệ sinh máy", price=50000, warranty_days=30)])
            db.session.commit()
            application.config["TEST_CUSTOMER_ID"] = customers[0].id
        except Exception:
            db.session.rollback()
            if mysql:
                from flask_migrate import downgrade
                downgrade(revision="base")
                db.session.execute(db.text("DROP TABLE alembic_version"))
                db.session.commit()
            raise
    yield application
    if mysql:
        from flask_migrate import downgrade
        with application.app_context():
            downgrade(revision="base")
            db.session.execute(db.text("DROP TABLE alembic_version"))
            db.session.commit()


@pytest.fixture
def server(app):
    http = make_server("127.0.0.1", 0, app)
    thread = Thread(target=http.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{http.server_port}"
    http.shutdown()
    thread.join(timeout=5)
    http.server_close()