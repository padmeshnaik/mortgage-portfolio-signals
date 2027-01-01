"""Command-line interface for Mortgage Portfolio Signals."""

import argparse
import sys
from importlib.metadata import version

from .engine.synthetic import demo_runs


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        if "verify-pilot" in sys.argv:
            self.exit(2, "Invalid verification arguments. See verify-pilot --help.\n")
        super().error(message)


def demo(seed: int) -> None:
    print(f"Synthetic data | seed {seed} | K=10")
    for result in demo_runs(seed):
        frozen = result.frozen
        meta = frozen.snapshot.metadata
        print(
            f"{meta.params.snapshot} | {len(frozen.scores)} portfolios | "
            f"{len(frozen.snapshot.loans)} loans | run {meta.run_id[:12]} | "
            f"{result.outcomes.availability.mode}"
            + (
                " | Legacy exception: insufficient disclosure time"
                if result.outcomes.availability.legacy_exception
                else ""
            )
        )
        for row in result.comparisons:
            capture = (
                f"{float(row.capture_pct):.2f}%"
                if row.capture_pct is not None
                else row.capture_unavailable_reason
            )
            print(
                f"  {row.method:16} capture {capture} | "
                f"unknown balance {float(row.selected_unknown_balance_pct):.2f}%"
            )


def main() -> None:
    parser = Parser(description="Mortgage Portfolio Signals command line")
    parser.add_argument(
        "--version",
        action="version",
        version=f"Mortgage Portfolio Signals {version('risklens')}",
    )
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("quality-example", help="Reject a synthetic invalid score")
    commands.add_parser("quality-replay", help="Check older synthetic experiments")
    example = commands.add_parser("demo", help="Evaluate synthetic annual snapshots")
    example.add_argument("--seed", type=int, default=42)
    seed = commands.add_parser(
        "seed-demo", help="Publish synthetic snapshots to PostgreSQL"
    )
    seed.add_argument("--seed", type=int, default=42)
    verify = commands.add_parser(
        "verify-pilot", help="Reconcile a private pilot offline"
    )
    verify.add_argument("--root", required=True, help="Read-only input directory")
    verify.add_argument("--output", required=True, help="Separate report directory")
    verify.add_argument("--mode", required=True, choices=("saved", "raw"))
    verify.add_argument(
        "--performance",
        choices=("svcg", "perf"),
        help="Select servicing.psv (svcg) or performance.psv (perf) in raw mode",
    )
    args = parser.parse_args()
    if args.command == "demo":
        demo(args.seed)
    elif args.command == "quality-replay":
        from .storage.quality_replay import replay_experiments

        added, skipped = replay_experiments()
        print(f"Synthetic quality reports added {added} | skipped {skipped}")
    elif args.command == "quality-example":
        from .engine.quality_example import invalid_example

        checks = invalid_example()
        print("Synthetic invalid-data example | Publication blocked")
        for check in checks:
            if check.status == "failed":
                print(f"{check.severity} | {check.name} | count {check.count}")
        raise SystemExit(1)
    elif args.command == "verify-pilot":
        from .offline import verify_pilot

        raise SystemExit(
            verify_pilot(args.root, args.output, args.mode, args.performance)
        )
    elif args.command == "seed-demo":
        from .storage.publish import seed_demo

        print(f"Published {seed_demo(args.seed)} new synthetic runs")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
