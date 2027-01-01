from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from ..engine.parameters import DEMO_RELEASE, Parameters, add_months
from ..engine.ranking import METHODS
from ..engine.synthetic import BUCKETS, BUFFER, CUTOFF, HORIZON, SNAPSHOTS

VERSION = "synthetic-experiments-v1"
LIMITS = (1, 5, 10)
MIN_ACTIVE = (1, 45, 50)
AVAILABLE = tuple(
    month for month in SNAPSHOTS if add_months(month, HORIZON + BUFFER) <= CUTOFF
)


class Configuration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    dataset_version: str
    vintage: int = 2007
    snapshot_month: str
    horizon_months: int = HORIZON
    dpd: int = 90
    k: int = 10
    min_active: int = 1

    @model_validator(mode="after")
    def supported(self) -> "Configuration":
        if self.dataset_version != VERSION or self.vintage != 2007:
            raise ValueError("Unsupported synthetic dataset or vintage")
        if self.snapshot_month not in AVAILABLE or self.horizon_months != HORIZON:
            raise ValueError(
                "Snapshot lacks a complete supported window and disclosure buffer"
            )
        if self.dpd not in BUCKETS or self.k not in LIMITS:
            raise ValueError("Unsupported DPD threshold or review limit")
        if self.min_active not in MIN_ACTIVE:
            raise ValueError("Unsupported minimum active loan count")
        return self

    def parameters(self) -> Parameters:
        return Parameters(
            seed=42,
            vintage=self.vintage,
            snapshot=self.snapshot_month,
            horizon=self.horizon_months,
            serious_bucket=BUCKETS[self.dpd],
            k=self.k,
            min_active=self.min_active,
        )


class Catalog(BaseModel):
    mode: Literal["bounded_demo"] = "bounded_demo"
    dataset_version: str = VERSION
    release: str = DEMO_RELEASE.name
    dataset_versions: tuple[str, ...] = (VERSION,)
    vintages: tuple[int, ...] = (2007,)
    horizons: tuple[int, ...] = (HORIZON,)
    min_active_choices: tuple[int, ...] = MIN_ACTIVE
    methods: tuple[str, ...] = METHODS
    unavailable_snapshots: dict[str, str] = {
        month: add_months(month, HORIZON + BUFFER)
        for month in SNAPSHOTS
        if month not in AVAILABLE
    }
    cutoff_month: str = CUTOFF
    disclosure_buffer_months: int = BUFFER
    snapshots: tuple[str, ...] = AVAILABLE
    dpd_to_bucket: dict[int, int] = BUCKETS
    k_choices: tuple[int, ...] = LIMITS
    default: Configuration = Configuration(
        dataset_version=VERSION, snapshot_month=AVAILABLE[0]
    )
