import re
from datetime import date
from decimal import Decimal

KINDS = {"income": "Доход", "expense": "Расход", "transfer": "Перевод"}


class Form:
    def __init__(self, values):
        self.values = values
        self.errors = {}

    def text(self, key, *, required=True, length=80):
        value = self.values.get(key, "").strip()
        if required and not value:
            self.errors[key] = "Заполните это поле."
        elif len(value) > length:
            self.errors[key] = f"Максимальная длина — {length} символов."
        return value

    def money(self, key, *, minimum=None):
        value = self.values.get(key, "").strip().replace(",", ".")
        if not re.fullmatch(r"[+-]?[0-9]{1,12}(?:\.[0-9]{1,2})?", value):
            self.errors[key] = "Введите сумму в рублях, до двух знаков после запятой."
            return None
        cents = int(Decimal(value) * 100)
        if minimum is not None and cents < minimum:
            self.errors[key] = "Введите сумму больше нуля." if minimum else "Введите ноль или положительную сумму."
        return cents

    def day(self, key, *, required=True):
        value = self.values.get(key, "")
        if not value and not required:
            return None
        try:
            if date.fromisoformat(value).isoformat() == value:
                return value
        except ValueError:
            pass
        self.errors[key] = "Укажите корректную дату."
        return None

    def choice(self, key, options, *, required=True, identifiers=False):
        value = self.values.get(key, "")
        if not value and not required:
            return None
        if identifiers:
            value = int(value) if re.fullmatch(r"[0-9]{1,18}", value) else None
        if value not in options:
            self.errors[key] = "Выберите значение из списка."
            return None
        return value


def operation_values(form, accounts, categories, existing=None):
    kind = form.choice("kind", KINDS)
    from_accounts = {key for key, account in accounts.items() if account["active"]}
    to_accounts = from_accounts.copy()
    if existing is not None:
        from_accounts.add(existing["account_id"])
        to_accounts.add(existing["recipient_id"])
    account = form.choice("account_id", from_accounts, identifiers=True)
    day = form.day("day")
    amount = form.money("amount", minimum=1)
    comment = form.text("comment", required=False, length=240)
    category, recipient = None, None
    if kind == "transfer":
        to_accounts.discard(None)
        recipient = form.choice("recipient_id", to_accounts, identifiers=True)
        if recipient is not None and recipient == account:
            form.errors["recipient_id"] = "Счёт-получатель должен отличаться от счёта списания."
    elif kind:
        category = form.choice(
            "category_id", {key for key, item in categories.items() if item["kind"] == kind},
            identifiers=True,
        )
    return day, kind, amount, account, category, recipient, comment
