import os
import secrets
from decimal import Decimal, ROUND_HALF_UP
from hmac import compare_digest
from itertools import accumulate
from pathlib import Path

import click
from flask import (
    Flask, abort, flash, redirect, render_template, request, session, url_for,
)

from finance import db
from finance.forms import Form, KINDS, operation_values

MONTHS = (
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
)


def money(cents):
    return f"{Decimal(cents) / 100:,.2f}".replace(",", " ").replace(".", ",") + " ₽"


def amount_input(cents):
    return f"{Decimal(cents) / 100:.2f}"


def local_date(value):
    return ".".join(str(value).split("-")[::-1])


def progress(goal):
    return Decimal(goal["saved"]) * 100 / goal["target"]


def percentage(value):
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)).replace(".", ",") + "%"


def record(table, identifier):
    if table not in {"accounts", "operations", "goals"}:
        raise ValueError("Unexpected table")
    row = db.connect().execute(f"SELECT * FROM {table} WHERE id = ?", (identifier,)).fetchone()
    if row is None:
        abort(404)
    return row


def options_by_id(table):
    if table not in {"accounts", "categories"}:
        raise ValueError("Unexpected table")
    return {row["id"]: row for row in db.connect().execute(f"SELECT * FROM {table} ORDER BY id")}


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.environ.get("FINANCE_DATABASE") or Path(app.instance_path) / "finance.sqlite3",
        LOAD_EXAMPLES=os.environ.get("FINANCE_LOAD_EXAMPLES") != "0",
        SECRET_KEY=os.environ.get("FINANCE_SECRET_KEY") or secrets.token_hex(32),
        SESSION_COOKIE_SAMESITE="Strict",
        TRUSTED_HOSTS=["127.0.0.1", "localhost"],
        MAX_CONTENT_LENGTH=64_000,
    )
    if config:
        app.config.update(config)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    app.teardown_appcontext(db.close)
    with app.app_context():
        db.initialize()
        if app.config["LOAD_EXAMPLES"]:
            db.load_examples(fresh_only=True)

    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(32)
        return session["csrf_token"]

    @app.before_request
    def verify_csrf():
        if request.method == "POST":
            expected = session.get("csrf_token")
            provided = request.form.get("csrf_token", "")
            if not expected or not compare_digest(provided.encode("utf-8"), expected.encode("ascii")):
                abort(400, description="Форма устарела. Откройте страницу заново и повторите действие.")

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(413)
    def error_page(error):
        messages = {
            400: error.description,
            404: "Эта страница или запись больше не доступна.",
            413: "Размер запроса слишком велик.",
        }
        return render_template("error.html", code=error.code, message=messages[error.code]), error.code

    app.jinja_env.globals.update(csrf_token=csrf_token, kinds=KINDS, progress=progress)
    app.jinja_env.filters.update(money=money, local_date=local_date, percentage=percentage)

    @app.cli.command("load-examples")
    def load_examples_command():
        """Загрузить учебный набор один раз."""
        loaded = db.load_examples()
        click.echo("Учебные данные загружены." if loaded else "Учебные данные уже загружены.")

    @app.get("/")
    def overview():
        reference = db.today()
        daily, spending = db.month_report(reference)
        accounts = db.accounts_with_balances()
        income, expense = sum(daily["income"]), sum(daily["expense"])
        chart_data = {
            "days": list(range(1, len(daily["income"]) + 1)),
            "income": list(accumulate(daily["income"])),
            "expense": list(accumulate(daily["expense"])),
            "spending": spending,
        }
        return render_template(
            "overview.html", accounts=accounts, balance=sum(account["balance"] for account in accounts),
            income=income, expense=expense, month=f"{MONTHS[reference.month - 1]} {reference.year}",
            chart_data=chart_data, recent=db.operation_list(limit=5),
            demo=db.connect().execute("SELECT 1 FROM settings WHERE key = 'examples_loaded'").fetchone(),
        )

    @app.get("/accounts")
    def accounts():
        return render_template("accounts.html", accounts=db.accounts_with_balances(),
                               categories=options_by_id("categories").values())

    @app.route("/accounts/new", methods=["GET", "POST"])
    def new_account():
        form = Form(request.form)
        if request.method == "POST":
            name = form.text("name")
            opening = form.money("opening")
            if not form.errors:
                with db.connect() as connection:
                    connection.execute("INSERT INTO accounts (name, opening) VALUES (?, ?)", (name, opening))
                flash("Счёт создан.")
                return redirect(url_for("accounts"))
        return render_template("entity_form.html", entity="account", title="Новый счёт",
                               form=form, back="accounts"), 422 if form.errors else 200

    @app.post("/accounts/<int:identifier>/activity")
    def account_activity(identifier):
        account = record("accounts", identifier)
        action = request.form.get("action")
        if action not in {"archive", "restore"}:
            abort(400, description="Выберите действие со счётом.")
        with db.connect() as connection:
            connection.execute("UPDATE accounts SET active = ? WHERE id = ?", (int(action == "restore"), account["id"]))
        flash("Счёт восстановлен." if action == "restore" else "Счёт перенесён в архив.")
        return redirect(url_for("accounts"))

    @app.route("/categories/new", methods=["GET", "POST"])
    def new_category():
        form = Form(request.form)
        if request.method == "POST":
            name = form.text("name")
            kind = form.choice("kind", {"income", "expense"})
            if not form.errors:
                with db.connect() as connection:
                    connection.execute("INSERT INTO categories (name, kind) VALUES (?, ?)", (name, kind))
                flash("Категория создана.")
                return redirect(url_for("accounts"))
        return render_template("entity_form.html", entity="category", title="Новая категория",
                               form=form, back="accounts"), 422 if form.errors else 200

    @app.get("/operations")
    def operations():
        accounts, categories = options_by_id("accounts"), options_by_id("categories")
        form = Form(request.args)
        filters = {
            "start": form.day("start", required=False),
            "end": form.day("end", required=False),
            "account_id": form.choice("account_id", accounts, required=False, identifiers=True),
            "category_id": form.choice("category_id", categories, required=False, identifiers=True),
        }
        start, end = filters["start"], filters["end"]
        if start and end and start > end:
            form.errors["end"] = "Дата окончания должна быть не раньше начала."
        rows = [] if form.errors else db.operation_list(filters)
        return render_template("operations.html", rows=rows, accounts=accounts.values(),
                               categories=categories.values(), form=form), 422 if form.errors else 200

    @app.route("/operations/new", methods=["GET", "POST"], defaults={"identifier": None})
    @app.route("/operations/<int:identifier>/edit", methods=["GET", "POST"])
    def operation_form(identifier):
        connection = db.connect()
        with connection:
            if request.method == "POST":
                connection.execute("BEGIN IMMEDIATE")
            existing = record("operations", identifier) if identifier is not None else None
            accounts, categories = options_by_id("accounts"), options_by_id("categories")
            if request.method == "POST":
                form = Form(request.form)
                values = operation_values(form, accounts, categories, existing)
                if not form.errors:
                    if existing is None:
                        connection.execute("""
                            INSERT INTO operations (day, kind, amount, account_id, category_id, recipient_id, comment)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        """, values)
                    else:
                        connection.execute("""
                            UPDATE operations SET day = ?, kind = ?, amount = ?, account_id = ?,
                                category_id = ?, recipient_id = ?, comment = ? WHERE id = ?
                        """, (*values, identifier))
                    flash("Операция сохранена.")
                    return redirect(url_for("operations"))
            elif existing is None:
                form = Form({"kind": "expense", "day": db.today().isoformat()})
            else:
                values = dict(existing)
                values["amount"] = amount_input(existing["amount"])
                form = Form(values)
        return render_template(
            "operation_form.html", form=form, existing=existing,
            accounts=accounts.values(), categories=categories.values(),
        ), 422 if form.errors else 200

    @app.route("/operations/<int:identifier>/delete", methods=["GET", "POST"])
    def delete_operation(identifier):
        operation = record("operations", identifier)
        if request.method == "POST":
            with db.connect() as connection:
                connection.execute("DELETE FROM operations WHERE id = ?", (identifier,))
            flash("Операция удалена.")
            return redirect(url_for("operations"))
        return render_template("delete_operation.html", operation=operation)

    @app.get("/goals")
    def goals():
        rows = db.connect().execute("SELECT * FROM goals ORDER BY deadline, id").fetchall()
        return render_template("goals.html", goals=rows)

    @app.route("/goals/new", methods=["GET", "POST"], defaults={"identifier": None})
    @app.route("/goals/<int:identifier>/saved", methods=["GET", "POST"])
    def goal_form(identifier):
        goal = record("goals", identifier) if identifier is not None else None
        form = Form(request.form if request.method == "POST" else {"saved": amount_input(goal["saved"]) if goal else "0"})
        if request.method == "POST":
            saved = form.money("saved", minimum=0)
            if goal is None:
                name, target, deadline = form.text("name"), form.money("target", minimum=1), form.day("deadline")
            if not form.errors:
                with db.connect() as connection:
                    if goal is None:
                        connection.execute(
                            "INSERT INTO goals (name, target, saved, deadline) VALUES (?, ?, ?, ?)",
                            (name, target, saved, deadline),
                        )
                    else:
                        connection.execute("UPDATE goals SET saved = ? WHERE id = ?", (saved, identifier))
                flash("Цель сохранена.")
                return redirect(url_for("goals"))
        return render_template("entity_form.html", entity="goal", title=goal["name"] if goal else "Новая цель",
                               goal=goal, form=form, back="goals"), 422 if form.errors else 200

    return app
