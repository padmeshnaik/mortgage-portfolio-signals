"""Fixed input locations and lossless scalar adapters for the offline pilot."""

import csv
import json
import re
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from ..engine.loader import ORIG_WIDTH, PERFORMANCE_WIDTH
from ..engine.parameters import Release

FILES = {
    "snapshot": "data/processed/snapshot_200912.parquet",
    "loans": "data/processed/loan_outcomes_2010.parquet",
    "portfolios": "data/processed/portfolio_outcomes_2010.parquet",
    "scores": "results/tables/pilot_portfolio_scores.csv",
    "rankings": "results/tables/pilot_rankings.csv",
    "comparison": "results/tables/pilot_method_comparison.csv",
}
Row = dict[str, object]


class Invalid(Exception):
    """Only constant diagnostic codes may cross the verification boundary."""


def require(ok: bool, code: str) -> None:
    if not ok:
        raise Invalid(code)


def location(root: Path, relative: str) -> Path:
    # All relative names come from application constants, never from a manifest.
    path = root
    for part in Path(relative).parts:
        path = path / part
        require(not path.is_symlink() and not path.is_junction(), "unsafe_input")
    if path.exists():
        info = path.stat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unsafe_input")
    return path


def text(value: object) -> str:
    require(isinstance(value, str) and bool(value.strip()), "invalid_string_key")
    return str(value).strip()


def blank(value: object) -> bool:
    return value is None or isinstance(value, str) and not value.strip()


def number(value: object) -> Decimal:
    token = str(value).strip()
    require(
        bool(re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", token))
        and len(token) <= 64,
        "invalid_number",
    )
    amount = Decimal(token)
    require(-100 <= amount.adjusted() <= 30, "invalid_scale")
    return amount


def integer(value: object) -> int:
    amount = number(value)
    require(amount == amount.to_integral_value(), "fractional_count")
    return int(amount)


def cents(value: object) -> int:
    # as_integer_ratio avoids Decimal context rounding, including for large sums.
    num, den = number(value).as_integer_ratio()
    result, remainder = divmod(num * 100, den)
    require(not remainder, "fractional_cent")
    return result


def optional_cents(value: object) -> int | None:
    return None if blank(value) else cents(value)


def flag(value: object) -> bool:
    token = str(value).strip().lower()
    require(token in {"true", "false", "1", "0"}, "invalid_flag")
    return token in ("true", "1")


def rate(value: object) -> Fraction | None:
    return None if blank(value) else Fraction(number(value))


def _unique(pairs: list[tuple[str, object]]) -> dict:
    require(len(dict(pairs)) == len(pairs), "duplicate_schema_key")
    return dict(pairs)


@dataclass(frozen=True)
class Inputs:
    root: Path
    columns: dict[str, dict[str, str]]
    dictionary: Release | None
    widths: tuple[int, int] | None

    @classmethod
    def open(cls, root: Path, raw: bool) -> "Inputs":
        path = location(root, "pilot_schema.json")
        schema = {}
        if path.exists():
            require(path.stat().st_size <= 65536, "invalid_schema")
            schema = json.loads(path.read_text("utf-8-sig"), object_pairs_hook=_unique)
        require(
            isinstance(schema, dict)
            and schema.keys()
            <= {
                "columns",
                "release",
                "layout",
                "orig_fields",
                "performance_fields",
                "jurisdictions",
                "buckets",
            },
            "unsupported_schema",
        )
        columns = schema.get("columns", {})
        require(
            isinstance(columns, dict) and columns.keys() <= FILES.keys(),
            "invalid_column_map",
        )
        release = schema.get("release")
        dictionary = None
        if "jurisdictions" in schema or "buckets" in schema:
            require(
                isinstance(schema.get("jurisdictions"), list)
                and isinstance(schema.get("buckets"), list),
                "incomplete_dictionary",
            )
            dictionary = Release(
                text(release),
                frozenset(schema["jurisdictions"]),
                frozenset(schema["buckets"]),
            )
        widths = None
        if raw:
            require(
                isinstance(release, str) and bool(release.strip()),
                "release_metadata_required",
            )
            require(schema.get("layout") == "risklens-pipe-v1", "unsupported_layout")
            a, b = schema.get("orig_fields"), schema.get("performance_fields")
            require(
                type(a) is int
                and type(b) is int
                and a == ORIG_WIDTH
                and b == PERFORMANCE_WIDTH,
                "invalid_declared_widths",
            )
            widths = (a, b)
        return cls(root, columns, dictionary, widths)

    def _projection(
        self, table: str, names: list[str], required: str, optional: str
    ) -> dict[str, str]:
        mapping = self.columns.get(table, {})
        fields = required.split()
        extras = optional.split()
        require(
            isinstance(mapping, dict)
            and mapping.keys() <= set(fields + extras)
            and len(names) == len(set(names)),
            "invalid_column_map",
        )
        selected = {}
        for field in fields + extras:
            source = text(mapping.get(field, field))
            if source in names:
                selected[field] = source
            else:
                require(field in extras and field not in mapping, "missing_column")
        require(len(set(selected.values())) == len(selected), "ambiguous_column_map")
        return selected

    def rows(self, table: str, required: str, optional: str = "") -> Iterator[Row]:
        path = location(self.root, FILES[table])
        require(path.is_file(), "missing_" + table)
        if path.suffix == ".csv":
            # csv.reader never infers numbers or NA tokens. All keys remain strings.
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.reader(stream, strict=True)
                names = next(reader)
                selected = self._projection(table, names, required, optional)
                for values in reader:
                    require(len(values) == len(names), "invalid_csv_width")
                    row = dict(zip(names, values, strict=True))
                    yield {k: row[v].strip() for k, v in selected.items()}
            return
        import pyarrow as pa
        import pyarrow.parquet as pq

        # Passing a single file handle avoids directory/partition discovery.
        with path.open("rb") as binary:
            parquet = pq.ParquetFile(binary)
            schema = parquet.schema_arrow
            selected = self._projection(table, schema.names, required, optional)
            for key in ("loan_id", "portfolio_id", "property_state", "snapshot_month"):
                if key in selected:
                    dtype = schema.field(selected[key]).type
                    require(
                        pa.types.is_string(dtype) or pa.types.is_large_string(dtype),
                        "non_string_key",
                    )
            for batch in parquet.iter_batches(
                batch_size=8192, columns=list(selected.values())
            ):
                for item in batch.to_pylist():
                    yield {k: item[v] for k, v in selected.items()}
