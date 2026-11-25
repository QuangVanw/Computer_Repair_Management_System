"""Initial repair management schema."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMBLOB

revision = "20261120_initial"
down_revision = None
branch_labels = None
depends_on = None

TABLE = {"mysql_engine": "InnoDB", "mysql_charset": "utf8mb4"}


def table(name, *columns):
    op.create_table(name, sa.Column("id", sa.Integer, primary_key=True), *columns, **TABLE)


def string(name, length, required=True, unique=False):
    return sa.Column(name, sa.String(length), nullable=not required, unique=unique)


def integer(name):
    return sa.Column(name, sa.Integer, nullable=False)


def foreign(name, target, required=True, unique=False):
    return sa.Column(name, sa.Integer, sa.ForeignKey(f"{target}.id"), nullable=not required, unique=unique)


def money(name):
    return sa.Column(name, sa.Numeric(14, 0), nullable=False)


def created():
    return sa.Column("created", sa.DateTime, nullable=False)


def flag(name):
    return sa.Column(name, sa.Boolean, nullable=False)


def upgrade():
    table("customers", string("name", 120), string("phone", 30),
          string("email", 254, False), string("address", 255, False))
    table("users", string("username", 60, unique=True), string("name", 120),
          string("password_hash", 255), string("role", 15), flag("enabled"),
          foreign("customer_id", "customers", False, True))
    table("parts", string("sku", 60, unique=True), string("name", 120),
          integer("quantity"), integer("minimum"), money("price"))
    table("services", string("name", 120, unique=True), money("price"), integer("warranty_days"))
    table("tickets", string("code", 24, unique=True), foreign("customer_id", "customers"),
          foreign("tech_id", "users", False), string("device", 160), string("serial", 120, False),
          sa.Column("condition", sa.Text, nullable=False), string("status", 15), created(),
          string("approval_token", 32, False), sa.Column("warranty_until", sa.Date))
    table("photos", foreign("ticket_id", "tickets"),
          sa.Column("data", sa.LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), nullable=False))
    table("history", foreign("ticket_id", "tickets"), foreign("actor_id", "users"), string("text", 600), created())
    table("movements", foreign("part_id", "parts"), foreign("ticket_id", "tickets", False),
          foreign("actor_id", "users"), integer("delta"), string("note", 255), string("token", 36, unique=True), created())
    table("quote_lines", foreign("ticket_id", "tickets"), foreign("part_id", "parts", False),
          string("name", 120), money("price"), integer("quantity"), integer("warranty_days"), flag("used"))
    table("invoices", foreign("ticket_id", "tickets", unique=True), money("total"), money("paid"), created())
    table("payments", foreign("invoice_id", "invoices"), foreign("actor_id", "users"),
          money("amount"), string("method", 20), string("token", 36, unique=True), created())
    op.create_index("ix_customers_phone", "customers", ["phone"])
    op.create_index("ix_tickets_status", "tickets", ["status"])
    op.create_index("ix_tickets_created", "tickets", ["created"])
    op.create_index("ix_payments_created", "payments", ["created"])


def downgrade():
    for name in ("payments", "invoices", "quote_lines", "movements", "history", "photos",
                 "tickets", "services", "parts", "users", "customers"):
        op.drop_table(name)