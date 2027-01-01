"""Private HTTP fixture for the disposable Compose project only."""

import os

from synthetic_auth import private_settings

from risklens.api import create_app

if (
    os.environ.get("RISKLENS_DB_HOST") != "db-test"
    or os.environ.get("RISKLENS_DB_NAME") != "risklens_test"
    or os.environ.get("RISKLENS_BROKER_URL") != "redis://redis:6379/0"
):
    raise RuntimeError("Isolated services required")

app = create_app(private_settings(broker_url=os.environ["RISKLENS_BROKER_URL"]))
