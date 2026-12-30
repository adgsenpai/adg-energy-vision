from zoneinfo import ZoneInfo

import pytest

from server import model, stats
from server.db import DB
from server.demo import seed

TZ = ZoneInfo("Africa/Johannesburg")
T = 1_760_000_400


def steady(kw, start, hours):
    step = 0.1 / kw * 3600
    return [(start + i * step, start + (i + 1) * step, 0.1) for i in range(int(hours * 3600 / step))]


def test_demand_is_the_slope_of_the_balance():
    d = model.demand(steady(1.5, T, 3), T + 3 * 3600)
    assert all(k == pytest.approx(1.5, rel=0.05) for _, k in d[:-1])


def test_demand_falls_while_no_step_arrives():
    d = model.demand(steady(3.0, T, 1), T + 3 * 3600)
    assert d[-1][1] == pytest.approx(0.05, rel=0.2)


def test_surge_starts_and_ends():
    normal = [0.8] * 24
    calm = steady(0.8, T, 4)
    end = calm[-1][1]
    high = steady(4.0, end, 0.5)
    assert not model.surge(model.demand(calm, end), normal, TZ)["active"]
    s = model.surge(model.demand(calm + high, high[-1][1]), normal, TZ)
    assert s["active"] and 0 <= s["since"] - end < 900
    after = steady(0.5, high[-1][1], 2)
    assert not model.surge(model.demand(calm + high + after, after[-1][1]), normal, TZ)["active"]


def test_kettle_does_not_alert():
    calm = steady(0.8, T, 4)
    kettle = steady(3.0, calm[-1][1], 4 / 60)
    assert not model.surge(model.demand(calm + kettle, kettle[-1][1]), [0.8] * 24, TZ)["active"]


def test_forecast_waits_for_three_days_and_is_tested(tmp_path):
    for days, ready in ((1, False), (20, True)):
        db = DB(tmp_path / f"{days}.db")
        seed(db, days=days, end=T)
        f = stats.compute(db, "Africa/Johannesburg", T)["forecast"]
        assert f["ready"] is ready
    assert len(f["hours"]) == 24 and f["error"] == min(f["error_model"], f["error_average"]) < 0.35
