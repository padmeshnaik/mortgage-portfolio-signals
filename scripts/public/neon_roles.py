"""Two-phase setup for Neon projects that reject precomputed SCRAM verifiers."""

import os
import secrets
import sys

import psycopg
from initialize import HERE, require
from psycopg import sql

LOGINS = ("risklens_migrator", "risklens_writer", "risklens_public")


def main(action: str) -> None:
    host = os.environ["RISKLENS_DB_HOST"]
    name = os.environ["RISKLENS_DB_NAME"]
    require(action in ("prepare", "activate"), "Unknown phase")
    require(name == "risklens" and "-pooler." not in host, "Use a direct demo endpoint")
    with psycopg.connect(
        host=host,
        dbname=name,
        user=os.environ["MPS_OWNER"],
        password=os.environ["MPS_OWNER_PASSWORD"],
        connect_timeout=15,
        sslmode="verify-full",
        sslrootcert=os.environ.get(
            "PGSSLROOTCERT", "/etc/ssl/certs/ca-certificates.crt"
        ),
    ) as conn:
        require(conn.info.server_version // 10000 in (17, 18), "Unsupported PostgreSQL")
        require(
            conn.execute(
                "SELECT datdba=current_user::regrole FROM pg_database "
                "WHERE datname=current_database()"
            ).fetchone()[0],
            "Expected database owner",
        )
        require(
            not conn.execute(
                "SELECT FROM pg_class WHERE relnamespace='public'::regnamespace"
            ).fetchall(),
            "Expected an empty database",
        )
        roles = conn.execute(
            "SELECT rolname, rolcanlogin FROM pg_roles "
            "WHERE starts_with(rolname,'risklens_')"
        ).fetchall()
        marker = conn.execute(
            "SELECT nspowner=current_user::regrole FROM pg_namespace "
            "WHERE nspname='risklens_demo'"
        ).fetchone()
        if action == "prepare":
            require(not roles and not marker, "Already initialized or unrelated roles")
            conn.execute("CREATE ROLE risklens_app NOINHERIT NOLOGIN")
            for role in LOGINS:
                # These throwaway passwords cannot be used to log in. Replace all
                # three via the Neon control plane before running activate.
                conn.execute(
                    sql.SQL("CREATE ROLE {} NOINHERIT NOLOGIN PASSWORD {}").format(
                        sql.Identifier(role),
                        sql.Literal(secrets.token_urlsafe(48) + "aA9!"),
                    )
                )
            conn.execute("CREATE SCHEMA risklens_demo")
            conn.execute("REVOKE ALL ON SCHEMA risklens_demo FROM PUBLIC")
        else:
            require(
                marker == (True,)
                and dict(roles) == dict.fromkeys((*LOGINS, "risklens_app"), False),
                "Expected only the four disabled demo roles",
            )
            for role in LOGINS:
                conn.execute(
                    sql.SQL("ALTER ROLE {} LOGIN").format(sql.Identifier(role))
                )
            conn.execute((HERE / "bootstrap.sql").read_text())


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as exc:
        sys.exit(f"Role setup stopped ({type(exc).__name__})")
