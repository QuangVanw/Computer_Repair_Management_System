import os
from datetime import datetime, timedelta, timezone

from flask import Flask, render_template
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect
from sqlalchemy import URL
from sqlalchemy.exc import IntegrityError, OperationalError

db = SQLAlchemy()
login = LoginManager()
csrf = CSRFProtect()
migrate = Migrate()
BANGKOK = timezone(timedelta(hours=7))


def now():
    return datetime.now(BANGKOK).replace(tzinfo=None)


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY"),
        SQLALCHEMY_DATABASE_URI=URL.create(
            "mysql+pymysql", username=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"), host=os.getenv("DB_HOST"),
            port=int(os.getenv("DB_PORT", "3306")), database=os.getenv("DB_NAME"),
            query={"charset": "utf8mb4"},
        ),
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "isolation_level": "READ COMMITTED"},
        MAX_CONTENT_LENGTH=12 * 1024 * 1024,
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE") == "1",
        SESSION_COOKIE_SAMESITE="Lax",
        PDF_FONT=os.getenv("PDF_FONT", "C:/Windows/Fonts/arial.ttf"),
    )
    if config:
        app.config.update(config)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("Thiếu SECRET_KEY. Kiểm tra file .env.")
    db.init_app(app)
    login.init_app(app)
    login.login_view = "auth.signin"
    login.login_message = "Vui lòng đăng nhập."
    csrf.init_app(app)
    migrate.init_app(app, db)

    from . import auth, desk, repairs, stock, reports
    from .commands import register_commands
    from .models import User

    for module in (auth, desk, repairs, stock, reports):
        app.register_blueprint(module.bp)
    register_commands(app)

    @login.user_loader
    def load_user(user_id):
        user = db.session.get(User, int(user_id))
        return user if user and user.enabled else None

    @app.errorhandler(IntegrityError)
    @app.errorhandler(OperationalError)
    def database_error(error):
        db.session.rollback()
        app.logger.warning("Database operation failed: %s", type(error).__name__)
        return render_template("error.html", message="Không thể lưu hoặc đọc dữ liệu. Kiểm tra thông tin và thử lại."), 409

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def request_error(error):
        return render_template("error.html", message=error.description), error.code

    app.jinja_env.filters["money"] = lambda value: f"{value:,.0f}".replace(",", ".") + " ₫"
    return app