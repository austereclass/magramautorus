from argparse import ArgumentParser
from collections import deque
from contextlib import closing, contextmanager
from datetime import timedelta
from html import escape
import json
from pathlib import Path
import re
from secrets import compare_digest, token_bytes, token_urlsafe
import sqlite3
from threading import Lock
from time import monotonic

from flask import Flask, abort, flash, make_response, redirect, render_template, request, send_from_directory, session, url_for
from waitress import serve
from werkzeug.security import check_password_hash, generate_password_hash

from site_content import EDITOR_SECTIONS, PROJECTS, default_values, parse_section, render_site


ROOT = Path(__file__).resolve().parent
PLANS = {
    "landing": "Лендинг",
    "business": "Корпоративный и прочее",
    "content": "Контентный сайт",
}
EDITOR_TABS = {"prices": {"label": "Цены", "title": "Цены на сайты", "anchor": "pricing"}, **EDITOR_SECTIONS}
PRICE_SLOT = re.compile(r"<!--price:([a-z]+)-->.*?<!--/price:\1-->", re.DOTALL)
PRICE_SPACES = str.maketrans("", "", " \u00a0\u202f")
MAX_BODY_SIZE = 16384


@contextmanager
def connect(database):
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.row_factory = sqlite3.Row
        yield connection


def initialize(database):
    with connect(database) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                password_hash TEXT,
                landing INTEGER,
                business INTEGER,
                content INTEGER,
                revision INTEGER NOT NULL DEFAULT 0
            )
        """)
        connection.execute("""
            INSERT OR IGNORE INTO settings (id, landing, business, content)
            VALUES (1, 10000, 25000, NULL)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS site_sections (
                name TEXT PRIMARY KEY,
                payload TEXT NOT NULL DEFAULT '{}',
                revision INTEGER NOT NULL DEFAULT 0
            )
        """)
        connection.executemany("INSERT OR IGNORE INTO site_sections (name) VALUES (?)", ((name,) for name in EDITOR_SECTIONS))


def rubles(amount):
    return f"{amount:,} ₽".replace(",", " ")


def parse_price(text):
    if text is None:
        raise ValueError("Missing price field")

    digits = text.strip().translate(PRICE_SPACES)
    if not digits:
        return None
    if not re.fullmatch(r"[0-9]{1,7}", digits) or int(digits) == 0:
        raise ValueError("Expected a price from 1 to 9,999,999")
    return int(digits)


def render_home(settings, sections):
    prices = {plan: settings[plan] for plan in PLANS}
    lowest = min((amount for amount in prices.values() if amount is not None), default=None)
    suffix = f" от {rubles(lowest)}" if lowest is not None else ""
    seo = sections["seo"]
    title = seo["title"] or f"Loom — дизайн и разработка сайтов{suffix}"
    description = seo["description"] or (
        f"Loom — студия веб-разработки. Создаём сайты{suffix}. Посмотрите работы, узнайте цены и обсудите проект."
    )
    share_description = seo["description"] or f"Дизайн и разработка сайтов{suffix}. Портфолио, услуги и связь напрямую."
    slots = {
        "metadata": (
            f"<title>{escape(title)}</title>\n"
            f'  <meta name="description" content="{escape(description)}">\n'
            f'  <meta property="og:description" content="{escape(share_description)}">'
        ),
        "hero": f"Сайт от <strong>{rubles(lowest)}</strong>" if suffix else "Стоимость — <strong>по запросу</strong>",
    }
    for plan, amount in prices.items():
        slots[plan] = f"<span>от</span> {rubles(amount)}" if amount is not None else "По запросу"

    # The slots let index.html also work as a standalone portfolio preview.
    document = (ROOT / "index.html").read_text(encoding="utf-8")
    document = PRICE_SLOT.sub(lambda match: slots[match[1]], document)
    return render_site(document, sections)


def create_app(data_dir=ROOT / "instance", https_host=None):
    data_dir = Path(data_dir)
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = data_dir / "loom.sqlite3"
    initialize(database)

    def read_settings():
        with connect(database) as connection:
            return connection.execute("SELECT * FROM settings WHERE id = 1").fetchone()

    def read_section(section):
        with connect(database) as connection:
            return connection.execute("SELECT payload, revision FROM site_sections WHERE name = ?", (section,)).fetchone()

    if https_host and not read_settings()["password_hash"]:
        raise ValueError("Сначала запустите Loom локально и задайте пароль через 🚀.")

    app = Flask(__name__, static_folder=None)
    app.config.update(
        SECRET_KEY=token_bytes(32),
        TRUSTED_HOSTS=[https_host] if https_host else ["localhost", "127.0.0.1"],
        MAX_CONTENT_LENGTH=MAX_BODY_SIZE,
        SESSION_COOKIE_NAME="loom_admin",
        SESSION_COOKIE_PATH="/admin",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=bool(https_host),
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_REFRESH_EACH_REQUEST=False,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    )
    login_attempts = deque(maxlen=8)
    login_lock = Lock()

    def show_admin(view, status=200, **context):
        session.setdefault("csrf", token_urlsafe(32))
        return render_template(
            "admin.html", view=view, csrf=session["csrf"], plans=PLANS, tabs=EDITOR_TABS, projects=PROJECTS, **context
        ), status

    def price_form(settings, status=200, **context):
        values = {plan: settings[plan] if settings[plan] is not None else "" for plan in PLANS}
        return show_admin("prices", status, values=values, revision=settings["revision"], **context)

    def section_form(section, status=200, **context):
        stored = read_section(section)
        values = {**default_values(section), **json.loads(stored["payload"])}
        return show_admin(section, status, values=values, revision=stored["revision"], **context)

    def sign_in():
        session.clear()
        session.permanent = True
        session["owner"] = True
        return redirect(url_for("admin"), code=303)

    def require_local_setup():
        if https_host or request.remote_addr != "127.0.0.1":
            abort(403)

    @app.before_request
    def check_form_token():
        if request.method == "POST" and request.endpoint:
            token = session.get("csrf")
            submitted = request.form.get("csrf", "")
            if not token or not compare_digest(token.encode(), submitted.encode()):
                abort(403, "Обновите страницу админ-панели и повторите действие.")

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.path == "/admin" or request.path.startswith("/admin/"):
            response.cache_control.no_store = True
            response.headers["X-Robots-Tag"] = "noindex"
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; style-src 'self'; font-src 'self'; img-src 'self'; "
                "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
            )
        return response

    @app.get("/index.html")
    @app.get("/")
    def home():
        with connect(database) as connection:
            connection.execute("BEGIN")
            prices = connection.execute("SELECT landing, business, content FROM settings WHERE id = 1").fetchone()
            stored = {row["name"]: json.loads(row["payload"]) for row in connection.execute("SELECT name, payload FROM site_sections")}
        sections = {name: {**default_values(name), **stored.get(name, {})} for name in EDITOR_SECTIONS}
        response = make_response(render_home(prices, sections))
        response.cache_control.no_cache = True
        return response

    @app.get("/styles.css", defaults={"filename": "styles.css"})
    @app.get("/script.js", defaults={"filename": "script.js"})
    def public_file(filename):
        return send_from_directory(ROOT, filename)

    @app.get("/assets/<path:filename>")
    def public_asset(filename):
        return send_from_directory(ROOT / "assets", filename)

    @app.get("/admin/prices")
    @app.get("/admin")
    def admin():
        settings = read_settings()
        if not settings["password_hash"]:
            require_local_setup()
            return show_admin("setup")
        if not session.get("owner"):
            return show_admin("login")
        return price_form(settings)

    @app.get("/admin/<section>")
    def admin_section(section):
        if section not in EDITOR_SECTIONS:
            abort(404)
        if not session.get("owner"):
            return redirect(url_for("admin"), code=303)
        return section_form(section)

    @app.post("/admin/setup")
    def setup():
        require_local_setup()
        if read_settings()["password_hash"]:
            abort(403)
        password = request.form.get("password", "")
        if not 10 <= len(password) <= 128:
            return show_admin("setup", 422, error="Пароль должен содержать от 10 до 128 символов.")
        if password != request.form.get("confirmation"):
            return show_admin("setup", 422, error="Пароли не совпадают. Проверьте оба поля.")

        password_hash = generate_password_hash(password)
        with connect(database) as connection:
            created = connection.execute(
                "UPDATE settings SET password_hash = ? WHERE id = 1 AND password_hash IS NULL", (password_hash,)
            ).rowcount
        if not created:
            abort(403)
        return sign_in()

    @app.post("/admin/login")
    def login():
        password_hash = read_settings()["password_hash"]
        if not password_hash:
            return redirect(url_for("admin"), code=303)

        with login_lock:
            now = monotonic()
            if len(login_attempts) == login_attempts.maxlen and now - login_attempts[0] < 60:
                return show_admin("login", 429, error="Слишком много попыток. Попробуйте через минуту.")
            login_attempts.append(now)

        password = request.form.get("password", "")
        if not 10 <= len(password) <= 128 or not check_password_hash(password_hash, password):
            return show_admin("login", 401, error="Неверный пароль. Попробуйте ещё раз.")
        return sign_in()

    @app.post("/admin/prices")
    def save_prices():
        if not session.get("owner"):
            abort(403)

        values = {plan: request.form.get(plan) for plan in PLANS}
        revision = request.form.get("revision", "")
        prices = {}
        for plan, value in values.items():
            try:
                prices[plan] = parse_price(value)
            except ValueError:
                error = f"«{PLANS[plan]}»: введите целое число от 1 до 9 999 999 или оставьте поле пустым."
                return show_admin("prices", 422, values=values, revision=revision, invalid=plan, error=error)

        with connect(database) as connection:
            saved = connection.execute("""
                UPDATE settings SET landing = :landing, business = :business, content = :content, revision = revision + 1
                WHERE id = 1 AND CAST(revision AS TEXT) = :revision
            """, {**prices, "revision": revision}).rowcount
        if not saved:
            return price_form(read_settings(), 409, error="Цены уже обновились. Проверьте текущие значения и сохраните снова.")

        flash("Цены сохранены. Посетители уже видят новые значения.")
        return redirect(url_for("admin"), code=303)

    @app.post("/admin/<section>")
    def save_section(section):
        if section not in EDITOR_SECTIONS:
            abort(404)
        if not session.get("owner"):
            abort(403)

        values, errors = parse_section(section, request.form)
        revision = request.form.get("revision", "")
        if errors:
            return show_admin(section, 422, values=values, revision=revision, errors=errors,
                              error="Проверьте отмеченные поля.")

        with connect(database) as connection:
            saved = connection.execute("""
                UPDATE site_sections SET payload = ?, revision = revision + 1
                WHERE name = ? AND CAST(revision AS TEXT) = ?
            """, (json.dumps(values, ensure_ascii=False), section, revision)).rowcount
        if not saved:
            return section_form(section, 409, error="Этот раздел уже изменился. Проверьте текущие значения и сохраните снова.")

        flash("Настройки сохранены. Изменения уже на сайте.")
        return redirect(url_for("admin_section", section=section), code=303)

    @app.post("/admin/logout")
    def logout():
        session.clear()
        return redirect(url_for("admin"), code=303)

    return app


def main():
    parser = ArgumentParser(description="Сайт и админ-панель Loom")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "instance")
    parser.add_argument("--https-host", help="Домен сайта при запуске за HTTPS-прокси")
    args = parser.parse_args()

    try:
        app = create_app(args.data_dir, args.https_host)
    except ValueError as error:
        parser.error(str(error))

    print(f"Loom: http://127.0.0.1:{args.port}/", flush=True)
    serve(app, host="127.0.0.1", port=args.port, max_request_body_size=MAX_BODY_SIZE)


if __name__ == "__main__":
    main()
