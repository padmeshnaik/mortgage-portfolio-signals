from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from risklens.storage import monthly


def test_monthly_partitions_are_private_and_write_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(monthly, "ROOT", tmp_path)
    batch = pa.record_batch(
        {
            "reporting_month": ["200912", "201001"],
            "loan_id": ["synthetic", "synthetic"],
        }
    )
    dest = monthly.write_monthly("a" * 64, [batch])
    assert {p.name for p in dest.iterdir()} == {
        "reporting_month=200912",
        "reporting_month=201001",
    }
    assert pq.read_table(dest).num_rows == 2
    with pytest.raises(FileExistsError):
        monthly.write_monthly("a" * 64, [batch])
    with pytest.raises(ValueError, match="digest"):
        monthly.write_monthly("../public", [batch])
