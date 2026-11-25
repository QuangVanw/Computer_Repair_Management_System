import click

from . import db
from .models import Customer, History, Movement, Part, Service, Ticket, User


def register_commands(app):
    @app.cli.command("create-admin")
    @click.option("--username", default="admin")
    @click.password_option()
    def create_admin(username, password):
        import re
        username = username.lower()
        if not re.fullmatch(r"[a-z0-9_.-]{3,60}", username) or not 10 <= len(password) <= 128:
            raise click.ClickException("Tên đăng nhập hoặc mật khẩu không hợp lệ.")
        if User.query.filter_by(username=username).first():
            raise click.ClickException("Tên đăng nhập đã tồn tại.")
        user = User(username=username, name="Quản trị viên", role="admin")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo("Đã tạo quản trị viên.")

    @app.cli.command("seed-demo")
    @click.password_option()
    def seed_demo(password):
        if not 10 <= len(password) <= 128:
            raise click.ClickException("Mật khẩu demo cần từ 10 đến 128 ký tự.")
        if User.query.first():
            raise click.ClickException("Dữ liệu demo chỉ được tạo trên cơ sở dữ liệu chưa có tài khoản.")
        customer = Customer(name="Nguyễn Minh An", phone="0901234567", email="an@example.test")
        db.session.add(customer)
        db.session.flush()
        users = {}
        for role, name in [("admin", "Quản trị viên"), ("reception", "Lê Mai"),
                           ("tech", "Trần Duy"), ("customer", customer.name)]:
            user = User(username=f"demo_{role}", role=role, name=name,
                        customer_id=customer.id if role == "customer" else None)
            user.set_password(password)
            db.session.add(user)
            users[role] = user
        db.session.flush()
        part = Part(sku="SSD-500", name="SSD 500 GB", quantity=4, minimum=4, price=850000)
        from uuid import uuid4
        item = Ticket(code="SC-" + uuid4().hex[:20].upper(), customer_id=customer.id,
                      tech_id=users["tech"].id, device="Dell Latitude 5420",
                      serial="LAT5420-01", condition="Máy khởi động chậm. Có kèm bộ sạc.")
        db.session.add_all([part, item, Service(name="Vệ sinh máy", price=180000, warranty_days=30)])
        db.session.flush()
        db.session.add_all([
            Movement(part_id=part.id, actor_id=users["admin"].id, delta=4,
                     note="Nhập tồn đầu kỳ", token=uuid4().hex),
            History(ticket_id=item.id, actor_id=users["reception"].id, text="Tiếp nhận thiết bị"),
        ])
        db.session.commit()
        click.echo("Đã tạo dữ liệu demo.")