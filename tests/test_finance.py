import re
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from app import create_app
from finance import db


class FinanceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = {
            "TESTING": True,
            "DATABASE": Path(directory.name) / "finance.sqlite3",
            "LOAD_EXAMPLES": False,
        }
        self.today = date(2026, 12, 12)
        clock = patch("finance.db.today", return_value=self.today)
        clock.start()
        self.addCleanup(clock.stop)
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def post(self, url, fields, status=302):
        page = self.client.get(url if not url.endswith("/activity") else "/accounts")
        self.assertEqual(page.status_code, 200)
        token = re.search(rb'name="csrf_token" value="([a-f0-9]+)"', page.data).group(1).decode()
        response = self.client.post(url, data={**fields, "csrf_token": token})
        self.assertEqual(response.status_code, status, response.get_data(as_text=True) if status != 302 else "")
        return response.get_data(as_text=True)

    def balances(self):
        with self.app.app_context():
            return {item["id"]: item["balance"] for item in db.accounts_with_balances()}

    def totals(self):
        with self.app.app_context():
            daily, _ = db.month_report(self.today)
        return sum(daily["income"]), sum(daily["expense"])

    def operations(self):
        with self.app.app_context():
            return db.operation_list()

    def accounts_and_categories(self):
        self.post("/accounts/new", {"name": "Основной", "opening": "10000"})
        self.post("/accounts/new", {"name": "Второй", "opening": "0"})
        self.post("/categories/new", {"name": "Зарплата", "kind": "income"})
        self.post("/categories/new", {"name": "Покупки", "kind": "expense"})

    def add_operation(self, kind, amount, **values):
        return self.post("/operations/new", {
            "kind": kind, "amount": amount, "day": self.today.isoformat(),
            "account_id": "1", **values,
        })

    def test_acceptance_scenario_and_persistence(self):
        self.accounts_and_categories()
        self.add_operation("income", "5000", category_id="1")
        self.add_operation("expense", "2000", category_id="2")
        self.assertEqual(self.balances(), {1: 1300000, 2: 0})
        self.add_operation("transfer", "3000", recipient_id="2")
        self.assertEqual(self.balances(), {1: 1000000, 2: 300000})
        self.assertEqual(sum(self.balances().values()), 1300000)
        self.assertEqual(self.totals(), (500000, 200000))

        deletion = self.client.get("/operations/2/delete").get_data(as_text=True)
        self.assertIn("Удалить операцию?", deletion)
        self.assertEqual(len(self.operations()), 3)
        self.post("/operations/2/delete", {})
        self.assertEqual(self.balances(), {1: 1200000, 2: 300000})
        self.assertEqual(self.totals(), (500000, 0))

        self.post("/goals/new", {
            "name": "Резерв", "saved": "2500", "target": "10000", "deadline": "2027-01-31",
        })
        self.assertIn("25,00%", self.client.get("/goals").get_data(as_text=True))
        self.post("/goals/1/saved", {"saved": "3750,50"})
        self.assertIn("37,51%", self.client.get("/goals").get_data(as_text=True))
        self.assertEqual(sum(self.balances().values()), 1500000)

        self.app = create_app(self.config)
        self.assertEqual(self.balances(), {1: 1200000, 2: 300000})
        self.assertEqual(len(self.operations()), 2)
        self.assertEqual(self.totals(), (500000, 0))
        self.assertIn("37,51%", self.app.test_client().get("/goals").get_data(as_text=True))

    def test_edits_filters_and_archive(self):
        self.accounts_and_categories()
        self.add_operation("transfer", "15000", recipient_id="2", comment="Между счетами")
        self.assertEqual(self.balances(), {1: -500000, 2: 1500000})
        self.assertIn('class="numeric negative"', self.client.get("/accounts").get_data(as_text=True))
        self.add_operation("expense", "10.10", category_id="2", comment="<script>alert(1)</script>")
        self.post("/accounts/1/activity", {"action": "archive"})
        self.assertIn("Архив", self.client.get("/accounts").get_data(as_text=True))
        self.assertEqual(self.balances(), {1: -501010, 2: 1500000})
        self.post("/operations/1/edit", {
            "kind": "transfer", "amount": "5000", "day": self.today.isoformat(),
            "account_id": "1", "recipient_id": "2", "comment": "Между счетами",
        })
        self.assertEqual(self.balances(), {1: 498990, 2: 500000})
        inclusive = {"start": self.today.isoformat(), "end": self.today.isoformat()}
        hits = self.client.get("/operations", query_string={**inclusive, "account_id": "2"}).get_data(as_text=True)
        self.assertIn("Между счетами", hits)
        self.assertNotIn("alert(1)", hits)
        hits = self.client.get("/operations", query_string={**inclusive, "category_id": "2"}).get_data(as_text=True)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", hits)
        self.assertNotIn("Между счетами", hits)
        hits = self.client.get("/operations?end=2026-12-11").get_data(as_text=True)
        self.assertIn("По выбранным условиям операций нет.", hits)
        self.assertEqual(self.client.get("/operations?start=2026-12-13&end=2026-12-11").status_code, 422)
        self.post("/accounts/1/activity", {"action": "restore"})
        self.add_operation("expense", "0,01", category_id="2")
        self.assertEqual(self.balances()[1], 498989)

    def test_invalid_input_and_csrf_do_not_change_data(self):
        self.accounts_and_categories()
        common = {"kind": "expense", "amount": "12.34", "account_id": "1", "category_id": "2", "day": "2026-12-12"}
        for changes, message in (
            ({"amount": "0"}, "Введите сумму больше нуля."),
            ({"amount": "12.345"}, "до двух знаков"),
            ({"day": "2026-02-31"}, "корректную дату"),
            ({"account_id": "999"}, "из списка"),
            ({"category_id": "1"}, "из списка"),
            ({"kind": "transfer", "recipient_id": "1"}, "должен отличаться"),
            ({"kind": "transfer", "recipient_id": "999"}, "из списка"),
        ):
            with self.subTest(changes=changes):
                self.assertIn(message, self.post("/operations/new", {**common, **changes}, 422))
        self.post("/accounts/1/activity", {"action": "archive"})
        self.assertIn("из списка", self.post("/operations/new", common, 422))
        self.assertEqual(self.client.post("/operations/new", data=common).status_code, 400)
        self.assertEqual(self.client.post("/operations/new", data={**common, "csrf_token": "ошибка"}).status_code, 400)
        self.assertEqual(self.operations(), [])
        self.assertEqual(self.balances(), {1: 1000000, 2: 0})

    def test_examples_are_visible_by_default_and_idempotent(self):
        app = create_app({**self.config, "LOAD_EXAMPLES": True})
        page = app.test_client().get("/").get_data(as_text=True)
        self.assertIn("Учебные данные", page)
        self.assertIn("83 500,00 ₽", page)
        self.assertIn("58 250,00 ₽", page)
        self.assertIn('id="cashflow"', page)
        self.assertIn('id="spending"', page)
        self.assertEqual(app.test_cli_runner().invoke(args=["load-examples"]).exit_code, 0)
        with app.app_context():
            connection = db.connect()
            for table, count in (("accounts", 2), ("categories", 6), ("operations", 20), ("goals", 2)):
                self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], count)
            self.assertEqual({row["day"][:7] for row in db.operation_list()}, {"2026-11", "2026-12"})

    def test_cli_examples_append_to_existing_data_once(self):
        self.accounts_and_categories()
        self.add_operation("income", "100", category_id="1")
        app = create_app({**self.config, "LOAD_EXAMPLES": True})
        with app.app_context():
            self.assertEqual(len(db.operation_list()), 1)
        runner = app.test_cli_runner()
        self.assertEqual(runner.invoke(args=["load-examples"]).exit_code, 0)
        self.assertEqual(runner.invoke(args=["load-examples"]).exit_code, 0)
        self.assertEqual(len(self.operations()), 21)
        self.assertEqual(self.balances()[1], 1010000)


if __name__ == "__main__":
    unittest.main()
