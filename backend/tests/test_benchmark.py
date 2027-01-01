import json
from unittest.mock import Mock

import benchmark


def test_nearest_rank_percentiles_do_not_interpolate_or_invent_values():
    samples = list(range(20, 0, -1))
    assert benchmark.percentile_ms(samples, 0.50) == 10
    assert benchmark.percentile_ms(samples, 0.95) == 19
    assert benchmark.percentile_ms([], 0.95) is None


def test_changed_response_and_timeout_are_failures(monkeypatch):
    def demo(loans):
        snapshot = {"portfolios": [{"loans": loans}], "selections": [1, 2, 3, 4]}
        return json.dumps([snapshot] * 3).encode()

    replies = iter([b'{"status":"ok"}', demo(5), demo(6), None] + [demo(5)] * 18)

    def read(path):
        assert path in {"/api/health", "/api/demo/runs"}
        body = next(replies)
        if body is None:
            raise TimeoutError
        return body

    monkeypatch.setattr(benchmark, "read", read)
    process = Mock()
    process.poll.return_value = None
    result = benchmark.measure(process)
    assert result["failures"] == 2
    assert result["warm_successes"] == 18
    assert result["loan_snapshot_rows"] == 15
    assert result["portfolio_snapshot_rows"] == 3
