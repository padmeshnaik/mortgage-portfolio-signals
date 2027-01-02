"""Validate the hosted reader through a real connection, without writing any rows."""

from hashlib import sha256

import sqlalchemy as sa

from risklens.storage.connection import database, public_reader


def verify() -> None:
    if not public_reader():
        raise RuntimeError("Public reader required")
    with database().connect() as conn:

        def check(query: str, label: str) -> None:
            if not conn.scalar(sa.text(query)):
                raise RuntimeError(label)

        check(
            """
            SELECT current_user='risklens_public' AND current_schema()='risklens_demo'
            AND current_setting('transaction_read_only')='on'
            AND NOT (rolinherit OR rolsuper OR rolcreaterole OR rolcreatedb
                     OR rolreplication OR rolbypassrls)
            AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid)
            AND NOT has_database_privilege(current_database(),'CREATE,TEMP')
            AND NOT has_schema_privilege('public','CREATE')
            AND NOT has_schema_privilege('risklens_demo','CREATE')
            FROM pg_roles r WHERE rolname=current_user
        """,
            "Reader role or membership drift",
        )
        check(
            """
            SELECT NOT EXISTS (
              SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
              WHERE n.nspname IN ('public','risklens_demo')
              AND relkind IN ('r','p','v','m')
              AND (has_table_privilege(c.oid,
                    'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER,REFERENCES')
                OR has_any_column_privilege(c.oid,'INSERT,UPDATE,REFERENCES')
                OR (n.nspname='public' AND has_any_column_privilege(c.oid,'SELECT'))))
        """,
            "Unexpected base table or write privilege",
        )
        check(
            """
            SELECT NOT EXISTS (
              SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
              WHERE n.nspname IN ('public','risklens_demo')
              AND has_function_privilege(p.oid,'EXECUTE'))
        """,
            "Unexpected executable application routine",
        )
        check("SELECT count(*)=3 FROM runs", "Incomplete preset visibility")
        rows = conn.execute(
            sa.text(
                "SELECT payload,checksum FROM run_exports WHERE version=3 AND prebuilt"
            )
        ).all()
        if len(rows) != 27 or any(
            sha256(bytes(r.payload)).hexdigest() != r.checksum for r in rows
        ):
            raise RuntimeError("Artifact visibility or checksum failure")
    print("Verified restricted reader, complete presets and 27 payload digests")


if __name__ == "__main__":
    verify()
