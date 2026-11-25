from flask_login import UserMixin
from sqlalchemy.dialects.mysql import MEDIUMBLOB
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, now

ROLES = {"admin": "Quản trị", "reception": "Tiếp nhận", "tech": "Kỹ thuật viên", "customer": "Khách hàng"}
STATUS = {
    "received": "Tiếp nhận", "inspection": "Kiểm tra", "quoted": "Báo giá",
    "pending": "Chờ duyệt", "repairing": "Đang sửa", "completed": "Hoàn thành",
    "delivered": "Bàn giao", "cancelled": "Hủy",
}
MONEY = db.Numeric(14, 0)
TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}


class Customer(db.Model):
    __tablename__ = "customers"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(30), nullable=False, index=True)
    email = db.Column(db.String(254))
    address = db.Column(db.String(255))


class User(UserMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(60), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(15), nullable=False)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    customer_id = db.Column(db.ForeignKey("customers.id"), unique=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def verify(self, password):
        return check_password_hash(self.password_hash, password)


class Ticket(db.Model):
    __tablename__ = "tickets"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(24), unique=True, nullable=False)
    customer_id = db.Column(db.ForeignKey("customers.id"), nullable=False)
    tech_id = db.Column(db.ForeignKey("users.id"))
    device = db.Column(db.String(160), nullable=False)
    serial = db.Column(db.String(120))
    condition = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(15), nullable=False, default="received", index=True)
    created = db.Column(db.DateTime, nullable=False, default=now, index=True)
    approval_token = db.Column(db.String(32))
    warranty_until = db.Column(db.Date)
    customer = db.relationship(Customer)
    technician = db.relationship(User)
    history = db.relationship("History", order_by="History.id")
    photos = db.relationship("Photo", order_by="Photo.id")
    quotes = db.relationship("QuoteLine", order_by="QuoteLine.id")
    invoice = db.relationship("Invoice", uselist=False)


class Photo(db.Model):
    __tablename__ = "photos"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.ForeignKey("tickets.id"), nullable=False)
    data = db.Column(db.LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), nullable=False)


class History(db.Model):
    __tablename__ = "history"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.ForeignKey("tickets.id"), nullable=False)
    actor_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    text = db.Column(db.String(600), nullable=False)
    created = db.Column(db.DateTime, nullable=False, default=now)
    actor = db.relationship(User)


class Part(db.Model):
    __tablename__ = "parts"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(60), nullable=False, unique=True)
    name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=0)
    minimum = db.Column(db.Integer, nullable=False, default=0)
    price = db.Column(MONEY, nullable=False)


class Movement(db.Model):
    __tablename__ = "movements"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    part_id = db.Column(db.ForeignKey("parts.id"), nullable=False)
    ticket_id = db.Column(db.ForeignKey("tickets.id"))
    actor_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    delta = db.Column(db.Integer, nullable=False)
    note = db.Column(db.String(255), nullable=False)
    token = db.Column(db.String(36), unique=True, nullable=False)
    created = db.Column(db.DateTime, nullable=False, default=now)
    part = db.relationship(Part)
    ticket = db.relationship(Ticket)
    actor = db.relationship(User)


class Service(db.Model):
    __tablename__ = "services"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    price = db.Column(MONEY, nullable=False)
    warranty_days = db.Column(db.Integer, nullable=False)


class QuoteLine(db.Model):
    __tablename__ = "quote_lines"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.ForeignKey("tickets.id"), nullable=False)
    part_id = db.Column(db.ForeignKey("parts.id"))
    name = db.Column(db.String(120), nullable=False)
    price = db.Column(MONEY, nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    warranty_days = db.Column(db.Integer, nullable=False, default=0)
    used = db.Column(db.Boolean, nullable=False, default=False)

    @property
    def total(self):
        return self.price * self.quantity


class Invoice(db.Model):
    __tablename__ = "invoices"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.ForeignKey("tickets.id"), unique=True, nullable=False)
    total = db.Column(MONEY, nullable=False)
    paid = db.Column(MONEY, nullable=False, default=0)
    created = db.Column(db.DateTime, nullable=False, default=now)
    payments = db.relationship("Payment", order_by="Payment.id")

    @property
    def code(self):
        return f"HD-{self.id:06d}"


class Payment(db.Model):
    __tablename__ = "payments"
    __table_args__ = TABLE
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.ForeignKey("invoices.id"), nullable=False)
    actor_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    amount = db.Column(MONEY, nullable=False)
    method = db.Column(db.String(20), nullable=False)
    token = db.Column(db.String(36), unique=True, nullable=False)
    created = db.Column(db.DateTime, nullable=False, default=now, index=True)