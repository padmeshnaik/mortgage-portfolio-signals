"""Stream large monthly inputs to the worker's private volume, never the web root."""

from collections.abc import Iterable
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds

ROOT = Path("/var/lib/risklens/monthly")


def write_monthly(dataset_id: str, batches: Iterable[pa.RecordBatch]) -> Path:
    """Write a new immutable dataset directory. Never reuse an existing destination."""
    import re

    if not re.fullmatch("[a-f0-9]{64}", dataset_id):
        raise ValueError("Expected a dataset digest")
    iterator = iter(batches)
    first = next(iterator, None)
    if first is None:
        raise ValueError("No monthly batches")
    schema = first.schema
    if "reporting_month" not in schema.names or not pa.types.is_string(
        schema.field("reporting_month").type
    ):
        raise ValueError("reporting_month must be YYYYMM text")

    def validated() -> Iterable[pa.RecordBatch]:
        from itertools import chain

        for batch in chain([first], iterator):
            months = batch.column("reporting_month")
            if (
                months.null_count
                or not pc.all(
                    pc.match_substring_regex(months, "^[0-9]{4}(0[1-9]|1[0-2])$")
                ).as_py()
            ):
                raise ValueError("Invalid reporting month")
            yield batch

    dest = ROOT / dataset_id
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    ds.write_dataset(
        validated(),
        dest,
        schema=schema,
        format="parquet",
        partitioning=["reporting_month"],
        partitioning_flavor="hive",
        existing_data_behavior="error",
        max_open_files=16,
        max_rows_per_file=1_000_000,
        max_rows_per_group=100_000,
    )
    return dest
