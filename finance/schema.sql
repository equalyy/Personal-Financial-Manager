CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    opening INTEGER NOT NULL,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1))
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('income', 'expense'))
);

CREATE TABLE IF NOT EXISTS operations (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('income', 'expense', 'transfer')),
    amount INTEGER NOT NULL CHECK (amount > 0),
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    category_id INTEGER REFERENCES categories(id),
    recipient_id INTEGER REFERENCES accounts(id),
    comment TEXT NOT NULL DEFAULT '',
    CHECK (
        (kind = 'transfer' AND recipient_id IS NOT NULL AND recipient_id != account_id AND category_id IS NULL)
        OR (kind IN ('income', 'expense') AND recipient_id IS NULL AND category_id IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS operations_day ON operations(day);
CREATE INDEX IF NOT EXISTS operations_account ON operations(account_id);
CREATE INDEX IF NOT EXISTS operations_recipient ON operations(recipient_id);

CREATE TABLE IF NOT EXISTS goals (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    target INTEGER NOT NULL CHECK (target > 0),
    saved INTEGER NOT NULL CHECK (saved >= 0),
    deadline TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY
);
