"""Offline entry point. Only fixed labels and aggregate values leave this boundary."""

import json
import os
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .audit import Audit
from .inputs import Inputs, Invalid, require
from .raw import reconcile_raw
from .saved import reconcile


@contextmanager
def _quiet() -> Iterator[None]:
    """Contain native parser diagnostics as well as Python warnings in the CLI."""
    with warnings.catch_warnings(), open(os.devnull, "w") as sink:
        warnings.simplefilter("ignore")
        stderr = os.dup(2)
        try:
            os.dup2(sink.fileno(), 2)
            yield
        finally:
            os.dup2(stderr, 2)
            os.close(stderr)


def _directories(root: Path, output: Path) -> None:
    for path in (root, output):
        require(
            path.is_absolute()
            and ".." not in path.parts
            and path.resolve(strict=True) == path
            and path.is_dir()
            and not path.is_symlink()
            and not path.is_junction(),
            "invalid_directory",
        )
    require(
        not root.is_relative_to(output)
        and not output.is_relative_to(root)
        and not root.samefile(output),
        "overlapping_directories",
    )


def verify_pilot(
    root: str, output: str, mode: str, performance: str | None = None
) -> int:
    audit = Audit()
    failure = None
    try:
        directory, reports = Path(root), Path(output)
        _directories(directory, reports)
        require(mode in ("saved", "raw"), "invalid_mode")
        require(mode == "raw" or performance is None, "invalid_performance_option")
        target = reports / f"pilot-{mode}.report.json"
        # Exclusive creation prevents a report symlink or reuse from altering any file.
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            try:
                with _quiet():
                    inputs = Inputs.open(directory, mode == "raw")
                    saved = reconcile(inputs, audit)
                    if mode == "raw":
                        reconcile_raw(inputs, saved, audit, performance)
            except Invalid as error:
                failure = str(error)
            except Exception:
                # Library exceptions may include data, field names or local paths.
                failure = "invalid_or_unreadable_input"
            status = "mismatch" if any(audit.differences.values()) else "match"
            if failure:
                status = "invalid"
            json.dump(
                {
                    "format_version": 2,
                    "evaluation_mode": "retrospective_compatibility",
                    "information_cutoff": None,
                    "performance_cutoff": None,
                    "outcome_end": "201012",
                    "disclosure_eligible": None,
                    "mode": mode,
                    "status": status,
                    "failure": failure,
                    "compatibility": {
                        "counts": audit.counts,
                        "cutoff_ties": audit.ties,
                        "differences": audit.differences,
                    },
                    "strict_findings": audit.strict,
                },
                stream,
                indent=2,
                sort_keys=True,
            )
            stream.write("\n")
    except Invalid as error:
        print("Verification stopped:", str(error))
        return 2
    except FileExistsError:
        print(
            "Verification stopped: report already exists. Use a fresh output directory."
        )
        return 2
    except (Exception, KeyboardInterrupt):
        print("Verification stopped. Check the mounts and permissions.")
        return 2
    if failure:
        print("Verification stopped:", failure)
        return 2
    print("Pilot verification:", status)
    return int(status != "match")
