from decimal import Decimal
import uuid
from db import run_transaction


def create_account(name: str, initial_balance: Decimal, account_id: str | None = None) -> dict:
    """Idempotent account creation using a client-generated UUID."""
    acc_id = account_id or str(uuid.uuid4())

    def _op(conn):
        row = conn.execute(
            """
            INSERT INTO accounts (id, name, balance)
            VALUES (%s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            RETURNING id, name, balance, created_at
            """,
            (acc_id, name, initial_balance),
        ).fetchone()

        if row is None:
            row = conn.execute(
                "SELECT id, name, balance, created_at FROM accounts WHERE id = %s",
                (acc_id,),
            ).fetchone()

        return {
            "id": str(row[0]),
            "name": row[1],
            "balance": row[2],
            "created_at": str(row[3]),
        }

    return run_transaction(_op)


def get_account(account_id: str) -> dict | None:
    def _op(conn):
        row = conn.execute(
            "SELECT id, name, balance, created_at FROM accounts WHERE id = %s",
            (account_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "id": str(row[0]),
            "name": row[1],
            "balance": row[2],
            "created_at": str(row[3]),
        }

    return run_transaction(_op)


def list_accounts() -> list[dict]:
    def _op(conn):
        rows = conn.execute(
            "SELECT id, name, balance, created_at FROM accounts ORDER BY name"
        ).fetchall()
        return [
            {"id": str(r[0]), "name": r[1], "balance": r[2], "created_at": str(r[3])}
            for r in rows
        ]

    return run_transaction(_op)


def transfer(
    from_account_id: str,
    to_account_id: str,
    amount: Decimal,
    idempotency_key: str | None = None,
) -> dict:
    """
    Idempotent ACID money transfer.
    Safe to retry on serialization failure (40001) or node crash mid-request.
    """
    if amount <= 0:
        raise ValueError("Transfer amount must be positive.")
    if from_account_id == to_account_id:
        raise ValueError("Cannot transfer to the same account.")

    idem_key = idempotency_key or str(uuid.uuid4())

    def _op(conn):
        # 1. Lock both accounts FIRST in deterministic UUID order (prevents WriteTooOldError)
        conn.execute(
            "SELECT id FROM accounts WHERE id IN (%s, %s) ORDER BY id FOR UPDATE",
            (from_account_id, to_account_id),
        ).fetchall()

        # 2. Claim the idempotency key (ON CONFLICT DO NOTHING prevents double-debit)
        inserted = conn.execute(
            """
            INSERT INTO transfers (idempotency_key, from_account_id, to_account_id, amount)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (idempotency_key) DO NOTHING
            RETURNING id, created_at
            """,
            (idem_key, from_account_id, to_account_id, amount),
        ).fetchone()

        if inserted is None:
            existing = conn.execute(
                "SELECT id, created_at FROM transfers WHERE idempotency_key = %s",
                (idem_key,),
            ).fetchone()
            return {
                "transfer_id": str(existing[0]),
                "idempotency_key": idem_key,
                "duplicate": True,
                "created_at": str(existing[1]),
            }

        # 3. Debit sender
        sender = conn.execute(
            """
            UPDATE accounts
            SET balance = balance - %s
            WHERE id = %s AND balance >= %s
            RETURNING balance
            """,
            (amount, from_account_id, amount),
        ).fetchone()
        if sender is None:
            raise ValueError("Insufficient funds or sender account not found.")

        # 4. Credit receiver
        receiver = conn.execute(
            """
            UPDATE accounts
            SET balance = balance + %s
            WHERE id = %s
            RETURNING balance
            """,
            (amount, to_account_id),
        ).fetchone()
        if receiver is None:
            raise ValueError("Receiver account not found.")

        return {
            "transfer_id": str(inserted[0]),
            "idempotency_key": idem_key,
            "duplicate": False,
            "sender_balance": sender[0],
            "receiver_balance": receiver[0],
            "created_at": str(inserted[1]),
        }

    return run_transaction(_op, max_retries=20)


def get_total_balance() -> Decimal:
    """Helper to verify money is never created or lost during stress tests."""
    def _op(conn):
        row = conn.execute("SELECT COALESCE(SUM(balance), 0) FROM accounts").fetchone()
        return row[0]

    return run_transaction(_op)