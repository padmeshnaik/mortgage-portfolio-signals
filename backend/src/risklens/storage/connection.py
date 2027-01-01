import os
from functools import lru_cache
from typing import Literal

from sqlalchemy import URL, Engine, create_engine

Role = Literal["app", "writer", "migrator"]


def public_reader() -> bool:
    user = os.environ.get("RISKLENS_DB_APP_USER", "risklens_app")
    if user == "risklens_app":
        return False
    if user != "risklens_public" or os.environ.get("RISKLENS_MODE") != "public":
        raise RuntimeError("Invalid public reader configuration")
    return True


@lru_cache
def database(role: Role = "app") -> Engine:
    password = os.environ.get(f"RISKLENS_{role.upper()}_PASSWORD")
    if not password:
        raise RuntimeError(f"Missing local database configuration for {role}")
    reader = role == "app" and public_reader()
    args: dict[str, str | int] = {"connect_timeout": 5}
    if reader:
        args.update(
            connect_timeout=10,
            sslmode="verify-full",
            sslrootcert=os.environ.get(
                "PGSSLROOTCERT", "/etc/ssl/certs/ca-certificates.crt"
            ),
            options="-c search_path=risklens_demo -c default_transaction_read_only=on",
        )
    url = URL.create(
        "postgresql+psycopg",
        username="risklens_public" if reader else f"risklens_{role}",
        password=password,
        host=os.environ.get("RISKLENS_DB_HOST", "db"),
        database=os.environ.get("RISKLENS_DB_NAME", "risklens"),
    )
    return create_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args=args,
        **(
            {
                "pool_size": 3,
                "max_overflow": 1,
                "pool_timeout": 10,
                "pool_use_lifo": True,
            }
            if reader
            else {}
        ),
    )
