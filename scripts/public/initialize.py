"""Trusted local initializer for the dedicated PostgreSQL 17 or 18 demo."""

import os
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql

from risklens.storage.connection import database, public_reader
from risklens.storage.publish import seed_demo

HERE = Path(__file__).resolve().parent


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def bootstrap() -> None:
    host = os.environ["RISKLENS_DB_HOST"]
    name = os.environ["RISKLENS_DB_NAME"]
    require("-pooler." not in host and name == "risklens", "Use a direct demo endpoint")
    with psycopg.connect(
        host=host,
        dbname=name,
        user=os.environ["MPS_OWNER"],
        password=os.environ["MPS_OWNER_PASSWORD"],
        connect_timeout=15,
    ) as conn:
        require(
            conn.info.server_version // 10000 in (17, 18),
            "PostgreSQL 17 or 18 required",
        )
        existing = conn.execute(
            "SELECT rolname FROM pg_roles WHERE starts_with(rolname,'risklens_')"
        ).fetchall()
        # Refuse to adopt unrelated installations, including private workspaces.
        marker = conn.execute("SELECT to_regnamespace('risklens_demo')").fetchone()[0]
        expected = {
            "risklens_app",
            "risklens_migrator",
            "risklens_writer",
            "risklens_public",
        }
        require(
            {row[0] for row in existing} == (expected if marker else set()),
            "Expected a dedicated project",
        )
        if not marker:
            require(
                not conn.execute(
                    "SELECT FROM pg_tables WHERE schemaname='public'"
                ).fetchall(),
                "Use an empty database",
            )
            for role, key in (
                ("risklens_app", None),
                ("risklens_migrator", "RISKLENS_MIGRATOR_PASSWORD"),
                ("risklens_writer", "RISKLENS_WRITER_PASSWORD"),
                ("risklens_public", "RISKLENS_APP_PASSWORD"),
            ):
                options = sql.SQL("NOLOGIN")
                if key:
                    # Only a SCRAM verifier reaches the role creation statement.
                    verifier = conn.pgconn.encrypt_password(
                        os.environ[key].encode(), role.encode(), b"scram-sha-256"
                    )
                    options = sql.SQL("LOGIN PASSWORD {}").format(
                        sql.Literal(verifier.decode())
                    )
                conn.execute(
                    sql.SQL("CREATE ROLE {} NOINHERIT {}").format(
                        sql.Identifier(role), options
                    )
                )
        conn.execute((HERE / "bootstrap.sql").read_text())


def inventory() -> tuple:
    from sqlalchemy import text

    with database("writer").connect() as conn:
        runs = conn.execute(
            text(
                "SELECT run_id,snapshot_month,result_hash FROM runs "
                "WHERE status='complete' ORDER BY snapshot_month"
            )
        ).all()
        require(
            [r.snapshot_month for r in runs] == ["200912", "201012", "201112"],
            "Expected exactly three complete presets",
        )
        artifacts = conn.execute(
            text(
                "SELECT run_id, other_id, kind, artifact_id, checksum FROM run_exports "
                "WHERE version=3 AND prebuilt ORDER BY artifact_id"
            )
        ).all()
        ids = [r.run_id for r in runs]
        expected = {
            (a, b, k)
            for a in ids
            for b in [None, *ids]
            if a != b
            for k in ("pdf", "csv", "json")
        }
        require(
            len(artifacts) == 27 and {tuple(r[:3]) for r in artifacts} == expected,
            "Invalid bundle inventory",
        )
        return tuple(runs), tuple(artifacts)


def main() -> None:
    require(public_reader(), "Expected the public reader")
    os.environ["PGSSLMODE"] = "verify-full"
    os.environ.setdefault("PGSSLROOTCERT", "/etc/ssl/certs/ca-certificates.crt")
    keys = [
        "MPS_OWNER_PASSWORD",
        "RISKLENS_MIGRATOR_PASSWORD",
        "RISKLENS_WRITER_PASSWORD",
        "RISKLENS_APP_PASSWORD",
    ]
    secrets = [os.environ[k] for k in keys]
    require(
        len(set(secrets)) == 4
        and all(v and not v.startswith("replace-") for v in secrets),
        "Supply separate credentials",
    )
    print("Checking dedicated database and roles", flush=True)
    bootstrap()
    env = {k: v for k, v in os.environ.items() if k not in keys or k == keys[1]}
    for args in (["upgrade", "head"], ["current"], ["check"]):
        print("alembic", *args, flush=True)
        subprocess.run(["alembic", *args], env=env, check=True, capture_output=True)
    with database("migrator").begin() as conn:
        conn.connection.driver_connection.execute((HERE / "reader.sql").read_text())
    print("Publishing and verifying seed 42", flush=True)
    seed_demo(42)
    original = inventory()
    require(seed_demo(42) == 0 and inventory() == original, "Seed replay differs")
    from verify import verify

    verify()
    print("Verified three runs and 27 artifacts across nine unchanged bundles")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(
            f"Initialization stopped ({type(exc).__name__}, SQLSTATE "
            f"{getattr(exc, 'sqlstate', None)}). Check the last phase locally."
        )
