"""Disposable integration checks. No database changes are committed."""

import hashlib
import json
import os
import socket

import psycopg
import sqlalchemy as sa
from verify import verify

from risklens.storage.connection import database

BASELINE = {
    "200912": "4b558089d222f7955789d1c68c541053264c730cace1860a17e08ba503737fb4",
    "201012": "d566b0a8d26f224660a3352a97af30af384af52d9e0fc6fe3acadf555fddd33a",
    "201112": "8394509f4d2a30134bc68df8f6da9ce13e33debb91e9848e570c13d2188d41c8",
}


def check_reader() -> None:
    assert os.environ["RISKLENS_DB_HOST"] == "db-test"
    verify()
    # Reach the same server at its actual address with a mismatched DNS name.
    try:
        with psycopg.connect(
            host="wrong.invalid",
            hostaddr=socket.gethostbyname("db-test"),
            dbname="risklens",
            user="risklens_public",
            password=os.environ["RISKLENS_APP_PASSWORD"],
            sslmode="verify-full",
            connect_timeout=5,
        ):
            raise AssertionError("Expected hostname rejection")
    except psycopg.OperationalError as exc:
        assert "does not match" in str(exc)
    print("Rejected incorrect TLS hostname")
    db = database()
    with db.connect() as conn:
        assert conn.scalar(sa.text("SELECT current_user")) == "risklens_public"
        for month, expected in BASELINE.items():
            rows = []
            for table in (
                "portfolio_metrics",
                "rankings",
                "portfolio_outcomes",
                "comparisons",
            ):
                rows.extend(
                    conn.execute(
                        sa.text(
                            f"SELECT t.* FROM {table} t WHERE snapshot_month=:m "
                            "ORDER BY t::text"
                        ),
                        {"m": month},
                    ).all()
                )
            payload = json.dumps(
                [list(r) for r in rows], default=str, separators=(",", ":")
            )
            assert hashlib.sha256(payload.encode()).hexdigest() == expected, month
        assert (
            conn.scalar(
                sa.text("""
            SELECT policy->>'mode' FROM run_availability WHERE snapshot_month='201112'
        """)
            )
            == "retrospective_compatibility"
        )

    # Check actual ACLs even if a session overrides its read-only default.
    with db.connect() as connection:
        raw = connection.connection.driver_connection
        raw.autocommit = True
        raw.execute("SET default_transaction_read_only=off")
        for query in (
            "SELECT * FROM public.web_sessions",
            "SELECT * FROM public.experiments",
            "SELECT * FROM public.loan_classifications",
            "SELECT * FROM public.runs",
            "SELECT * FROM public.run_exports",
            "DELETE FROM public.experiments WHERE false",
            "UPDATE public.runs SET status='complete' WHERE false",
            "SET ROLE risklens_writer",
            "SET ROLE risklens_migrator",
            "SET ROLE risklens_app",
            "CREATE TABLE risklens_demo.unexpected (x int)",
            "SELECT public.protect_run()",
        ):
            try:
                with raw.transaction():
                    raw.execute(query)
                    raise AssertionError("Unexpected permission")
            except psycopg.errors.InsufficientPrivilege:
                pass
    print("Reader denied restricted SQL. All three financial fingerprints match.")


if __name__ == "__main__":
    check_reader()
