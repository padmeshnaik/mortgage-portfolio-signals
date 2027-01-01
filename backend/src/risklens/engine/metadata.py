"""Stable identity for the pre-outcome side of a run."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass

from .parameters import Parameters


def digest(records: Iterable[object]) -> str:
    result = hashlib.sha256()
    for record in records:
        result.update(
            json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        )
        result.update(b"\n")
    return result.hexdigest()


@dataclass(frozen=True)
class RunMetadata:
    params: Parameters
    input_digest: str
    run_id: str
    engine_version: str

    @classmethod
    def create(cls, params: Parameters, input_digest: str) -> "RunMetadata":
        version = "engine-v1"
        config = asdict(params)
        config["release"]["jurisdictions"] = sorted(params.release.jurisdictions)
        config["release"]["buckets"] = sorted(params.release.buckets)
        return cls(
            params, input_digest, digest([version, config, input_digest]), version
        )
