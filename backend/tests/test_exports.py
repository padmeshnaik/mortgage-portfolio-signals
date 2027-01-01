"""All public fixtures and session comparisons use the isolated synthetic database."""

import asyncio
import csv
from hashlib import sha256
from io import BytesIO, StringIO
from uuid import uuid4

import httpx
import pytest
from pypdf import PdfReader
from synthetic_auth import login, private_settings

from risklens.api import Settings, create_app
from risklens.dashboard import _published
from risklens.experiments import tasks
from risklens.portfolios import published_context
from risklens.report_pdf import printable
from risklens.reports import Manifest, aggregate_csv, csv_cell, differences
from risklens.storage.connection import database
from risklens.storage.exports import project


@pytest.fixture
def projection(postgres):
    with database().connect() as conn:
        ctx = published_context(conn, conn.execute(_published()).first())
        return project(conn, ctx)


def test_unicode_pagination_long_ids_signed_and_null(projection):
    report, _ = projection
    report.release = "Café • São Paulo – 東京 & <audit>"
    long_id = "PR_" + "abc0123" * 44 + "_END"
    report.methods[0].selected[0] = long_id
    report.methods[0].metrics.selected_net_loss_cents = -10203
    report.methods[0].metrics.capture_pct = None
    data = printable(Manifest(runs=[report], comparison=None))
    pdf = PdfReader(BytesIO(data))
    pages = [p.extract_text() for p in pdf.pages]
    text = "\n".join(pages)
    assert pdf.metadata.author == "Mortgage Portfolio Signals"
    assert pdf.metadata.title == "Mortgage Portfolio Signals | Synthetic run report"
    assert all("Mortgage Portfolio Signals" in page for page in pages)
    assert len(pages) > 1
    assert "Café" in text and "São Paulo" in text and "東京" in text
    assert "<audit>" in text and long_id in "".join(text.split())
    assert "-$102.03" in text and "Unavailable" in text
    assert "Selected signed net loss (USD)" in text
    assert sum("State-vintage portfolio" in page for page in pages) >= 2
    assert all(f"Page {n}" in page for n, page in enumerate(pages, 1))


@pytest.mark.parametrize(
    "raw", ["=2+3", "  +42", "-1+1", "@SUM(A1)", "\tbad", "\n=1", "\ufeff=1"]
)
def test_formula_injection_only_escapes_strings(raw):
    assert csv_cell(raw) == "'" + raw
    assert csv_cell(-10203) == -10203


def test_csv_budget_curve_and_exclusions(projection):
    report, curve = projection
    report.release = '  =SUM(1,2)\n"danger"'
    point = curve.methods[0].curve[0]
    point.selected_net_loss_cents = -10203
    point.capture_pct = None
    curve.capture_unavailable_reason = "No positive total"
    content = aggregate_csv(Manifest(runs=[report], comparison=None), [curve])
    rows = list(csv.DictReader(StringIO(content.decode("utf-8-sig"))))
    assert len(rows) == 4 * report.parameters.population
    assert sum(int(r["is_saved_budget"]) for r in rows) == 4
    assert rows[0]["selected_net_loss_cents"] == "-10203"
    assert rows[0]["capture_pct"] == ""
    assert rows[0]["capture_unavailable_reason"] == "No positive total"
    assert rows[0]["release"] == "'" + report.release
    assert not {"loan_id", "portfolio_id", "run_id"}.intersection(rows[0])


def test_configuration_comparison_matches_methods_by_name(projection):
    run, _ = projection
    other = run.model_copy(deep=True)
    other.methods.reverse()
    match = differences(run, other)
    assert not match.warnings and all(o.share_a_pct == 100 for o in match.overlap)
    other.methods.pop()
    other.parameters.total_net_loss_cents = 0
    other.parameters.min_active = 50
    other.parameters.snapshot_month = "201012"
    pair = differences(run, other)
    warnings = " ".join(pair.warnings)
    assert all(k in warnings for k in ("Cohorts", "Methods", "Dates", "Denominators"))
    assert len(pair.overlap) == 3 and "nonpositive" in warnings


def client(local: bool):
    app = create_app(private_settings() if local else Settings())
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


@pytest.mark.usefixtures("postgres")
def test_public_files_are_prebuilt_and_cannot_be_generated(monkeypatch):
    def unexpected(*args):
        pytest.fail("a public request tried to render a PDF")

    monkeypatch.setattr("risklens.report_pdf.printable", unexpected)

    async def check():
        async with client(False) as public:
            a, b, *_ = (await public.get("/api/demo/presets")).json()
            path = "/api/runs/" + a["run_id"] + "/exports"
            query = path + "?compare=" + b["run_id"]
            assert (await public.post(query)).status_code == 403
            index = (await public.get(query)).raise_for_status().json()
            assert index == (await public.get(query)).json()
            assert {r["kind"] for r in index} == {"pdf", "csv", "json"}
            for entry in index:
                url = "/api/artifacts/" + entry["artifact_id"]
                response = (await public.get(url)).raise_for_status()
                assert "no-store" in response.headers["cache-control"]
                assert "attachment" in response.headers["content-disposition"]
                assert (
                    'filename="mortgage-portfolio-signals-'
                    in response.headers["content-disposition"]
                )
                assert len(response.content) == entry["size_bytes"]
                assert sha256(response.content).hexdigest() == entry["checksum"]
                if entry["kind"] == "json":
                    manifest = Manifest.model_validate_json(response.content)
                    assert [r.result_hash for r in manifest.runs] == [
                        a["result_hash"],
                        b["result_hash"],
                    ]
                    assert len(manifest.comparison.overlap) == 4
                    assert manifest.runs[0].excluded is not None
                    assert (
                        "SYN-" not in response.text and "loan_id" not in response.text
                    )
                elif entry["kind"] == "pdf":
                    assert response.content.startswith(b"%PDF")
                else:
                    assert len(list(csv.reader(StringIO(response.text)))) == 129
            assert (await public.get("/api/artifacts/..%2Ffile")).status_code == 404
            assert (
                await public.get("/api/artifacts/" + uuid4().hex)
            ).status_code == 404
            assert (
                await public.get(path + "?compare=" + a["run_id"])
            ).status_code == 422
            assert (
                await public.get(path + "?compare=" + uuid4().hex)
            ).status_code == 404

    asyncio.run(check())


@pytest.mark.usefixtures("postgres")
def test_owner_checks_on_both_runs_and_every_artifact_and_clone_immutability():
    async def check():
        async with (
            client(True) as owner,
            client(True) as stranger,
            client(False) as public,
        ):
            login(owner)
            login(stranger)
            config = (await owner.get("/api/catalog")).json()["default"]
            await stranger.get("/api/catalog")

            async def submit(session, params):
                result = await session.post(
                    "/api/experiments",
                    json=params,
                    headers={"Idempotency-Key": uuid4().hex},
                )
                key = result.raise_for_status().json()["run_id"]
                tasks.execute(key)
                return key

            first = await submit(owner, config)
            original = (await owner.get("/api/experiments/" + first)).json()
            url = "/api/runs/" + first
            single = (await owner.post(url + "/exports")).raise_for_status().json()
            clone = await submit(owner, original["parameters"] | {"k": 1, "dpd": 120})
            assert clone != first
            assert (await owner.get("/api/experiments/" + first)).json() == original
            assert (await owner.post(url + "/exports")).json() == single
            foreign = await submit(stranger, config)
            for action in ("exports", "history-comparison"):
                call = owner.post if action == "exports" else owner.get
                assert (
                    await call(url + "/" + action + "?compare=" + foreign)
                ).status_code == 404
            pair = (
                (await owner.post(url + "/exports?compare=" + clone))
                .raise_for_status()
                .json()
            )
            assert len(single) == len(pair) == 3
            for item in single + pair:
                path = "/api/artifacts/" + item["artifact_id"]
                response = (await owner.get(path)).raise_for_status()
                assert (await stranger.get(path)).status_code == 404
                assert (await public.get(path)).status_code == 404
                if item["kind"] == "json":
                    report = Manifest.model_validate_json(response.content)
                    assert report.runs[0].result_hash == original["result_hash"]
                    assert report.runs[0].parameters.k == config["k"]
                    assert report.runs[0].source_revision.startswith("sha256:")
                    assert report.runs[0].dataset_checksum
                    if item in pair:
                        assert report.runs[1].parameters.k == 1
                        assert any("Methods" in w for w in report.comparison.warnings)
                        assert len(report.comparison.overlap) == 4
            assert (await stranger.post(url + "/exports")).status_code == 404
            assert (await public.post(url + "/exports")).status_code == 403
            assert (await public.get(url + "/exports")).status_code == 404

    asyncio.run(check())


def test_legacy_export_lookup_preserves_bytes(postgres, monkeypatch):
    import sqlalchemy as sa

    from risklens.storage import exports

    with database("writer").connect() as conn:
        ctx = published_context(conn, conn.execute(_published()).first())
        current = exports.bundle(conn, [ctx], build=False)
        assert len(current) == 3
        monkeypatch.setattr(exports, "BUNDLE_VERSION", 2)
        previous = exports.bundle(conn, [ctx], build=True)
        assert len(previous) == 3
        assert {f.artifact_id for f in previous}.isdisjoint(
            f.artifact_id for f in current
        )
        # Simulate a reader without a matching prebuilt version.
        monkeypatch.setattr(exports, "BUNDLE_VERSION", 4)
        assert exports.bundle(conn, [ctx], build=False) == previous
        monkeypatch.setattr(exports, "BUNDLE_VERSION", 3)
        assert exports.bundle(conn, [ctx], build=True) == current
        for item in previous + current:
            table = exports.files
            payload = conn.scalar(
                sa.select(table.c.payload).where(
                    table.c.artifact_id == item.artifact_id
                )
            )
            assert sha256(payload).hexdigest() == item.checksum
