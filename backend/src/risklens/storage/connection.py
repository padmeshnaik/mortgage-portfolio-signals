import os
from functools import lru_cache
from typing import Literal

from sqlalchemy import URL, Engine, create_engine

Role = Literal["app", "writer", "migrator"]


@lru_cache
def database(role: Role = "app") -> Engine:
    password = os.environ.get(f"RISKLENS_{role.upper()}_PASSWORD")
    if not password:
        raise RuntimeError(f"Missing local database configuration for {role}")
    url = URL.create(
        "postgresql+psycopg",
        username=f"risklens_{role}",
        password=password,
        host=os.environ.get("RISKLENS_DB_HOST", "db"),
        database=os.environ.get("RISKLENS_DB_NAME", "risklens"),
    )
    return create_engine(
        url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )
