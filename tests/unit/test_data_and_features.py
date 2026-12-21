"""Fixtures, the demand parser and the leakage rule. Synthetic data only."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from mobility_lab import benchmark
from mobility_lab.data import load_future_window, load_history, load_network, parse_demand
from mobility_lab.errors import InvalidRequest
from mobility_lab.features import assert_no_future, build_lags, training_rows
from mobility_lab.forecast import fit_poisson, naive_artifact, predict
from mobility_lab.synth import generator, questions

from ..conftest import ROOT


@pytest.fixture(scope="module")
def network():
    return load_network(ROOT)


@pytest.fixture(scope="module")
def history(network):
    return load_history(network, ROOT)


def test_committed_fixtures_match_the_generator():
    assert generator.out_of_sync(ROOT) == []
    assert questions.out_of_sync(ROOT) == []


def test_generator_is_repeatable_and_seeded():
    assert generator.render() == generator.render()
    assert (
        generator.render(seed=7)["demand_history.csv"] != generator.render()["demand_history.csv"]
    )


def test_the_future_window_is_sealed(network):
    with pytest.raises(InvalidRequest) as err:
        load_future_window(network, purpose="a quick look", root=ROOT)
    assert err.value.code == "FUTURE_WINDOW_IS_SEALED"


def test_no_module_other_than_final_scoring_opens_the_future_window():
    """The sealed file is named in the generator, the loader and the final scoring only."""
    allowed = {"synth/generator.py", "data.py", "evalkit/benchmark_report.py"}
    users = {
        str(path.relative_to(ROOT / "src" / "mobility_lab")).replace("\\", "/")
        for path in (ROOT / "src" / "mobility_lab").rglob("*.py")
        if "future_window" in path.read_text(encoding="utf-8")
    }
    assert users <= allowed


@pytest.mark.parametrize(
    ("edit", "code"),
    [
        (
            lambda t: t.replace("date,route_id,hour,boardings", "date,route,hour,boardings", 1),
            "UNEXPECTED_COLUMNS",
        ),
        (lambda t: t.replace(",R1,6,", ",R99,6,", 1), "UNKNOWN_ROUTE"),
        (lambda t: t.replace(",R1,6,169", ",R1,6,many", 1), "VALUE_NOT_PARSEABLE"),
        (lambda t: t.replace(",R1,6,169", ",R1,5,169", 1), "HOUR_OUTSIDE_SERVICE_DAY"),
        (lambda t: t.replace(",R1,6,169", ",R1,6,-3", 1), "NEGATIVE_BOARDINGS"),
        (lambda t: t + t.splitlines()[1] + "\n", "DUPLICATE_ROW"),
        (lambda t: "date,route_id,hour,boardings\n", "EMPTY_TABLE"),
        (
            lambda t: (
                "\n".join(
                    line for line in t.splitlines() if not line.startswith("2030-09-02,R1,7,")
                )
                + "\n"
            ),
            "MISSING_ROWS",
        ),
        (
            lambda t: (
                "\n".join(line for line in t.splitlines() if not line.startswith("2030-09-02"))
                + "\n"
            ),
            "START_NOT_MONDAY",
        ),
        (
            lambda t: (
                "\n".join(line for line in t.splitlines() if not line.startswith("2030-09-10"))
                + "\n"
            ),
            "DATE_GAP",
        ),
        (
            lambda t: (
                "\n".join(line for line in t.splitlines() if not line.startswith("2031-03-02"))
                + "\n"
            ),
            "NOT_WHOLE_WEEKS",
        ),
    ],
)
def test_a_defective_demand_table_is_refused_with_a_reason(network, edit, code):
    text = (ROOT / "fixtures" / "demand_history.csv").read_text(encoding="utf-8")
    with pytest.raises(InvalidRequest) as err:
        parse_demand(edit(text), network.route_ids)
    assert err.value.code == code


def test_slots_without_service_have_no_boardings_and_no_forecast(network, history):
    idle = ~network.in_service()
    weeks = history.values.reshape(len(network.route_ids), history.weeks, 7, -1)
    assert weeks[:, :, idle.any(axis=0)].shape[0] == len(network.route_ids)
    assert int(weeks.transpose(1, 0, 2, 3)[:, idle].sum()) == 0
    for artifact in (
        naive_artifact(history, network, history.weeks),
        fit_poisson(history, network, history.weeks, "full"),
    ):
        block = predict(artifact, history, network, history.weeks)
        assert float(block.transpose(1, 0, 2, 3)[:, idle].sum()) == 0.0
        assert float(block.min()) >= 0.0


@pytest.mark.regression
def test_features_and_forecasts_ignore_everything_from_the_origin_week_on(network, history):
    """Future leakage: overwrite the origin week and all later weeks, then compare."""
    origin = 18
    tampered_values = history.values.copy()
    tampered_values[:, 7 * origin :, :] = 99999
    tampered = dataclasses.replace(history, values=tampered_values)
    for name in ("mean4", "last"):
        assert np.array_equal(
            getattr(build_lags(history, network, origin), name),
            getattr(build_lags(tampered, network, origin), name),
        )
    x1, y1 = training_rows(history, network, origin, "full")
    x2, y2 = training_rows(tampered, network, origin, "full")
    assert np.array_equal(x1, x2) and np.array_equal(y1, y2)
    fitted, fitted_tampered = (fit_poisson(d, network, origin, "full") for d in (history, tampered))
    assert fitted["coef"] == fitted_tampered["coef"]
    assert np.array_equal(
        predict(fitted, history, network, origin), predict(fitted, tampered, network, origin)
    )


@pytest.mark.regression
def test_a_feature_source_that_reaches_the_origin_week_is_refused():
    assert_no_future(7 * 10, 10)
    with pytest.raises(InvalidRequest) as err:
        assert_no_future(7 * 10 + 1, 10)
    assert err.value.code == "FUTURE_LEAKAGE"


def test_break_weeks_are_left_out_of_the_recent_level(network, history):
    # Weeks 16 and 17 are published break weeks. As of week 18 the level uses weeks 12 to 15.
    lags = build_lags(history, network, 18)
    weeks = history.values.reshape(len(network.route_ids), history.weeks, 7, -1)
    assert np.allclose(lags.mean4, weeks[:, 12:16].mean(axis=1))
    assert np.array_equal(lags.last, weeks[:, 17])


def test_training_columns_are_not_collinear(network, history):
    for feature_set in ("full", "hour_only"):
        x, _ = training_rows(history, network, 20, feature_set)
        with_intercept = np.hstack([np.ones((x.shape[0], 1)), x])
        assert np.linalg.matrix_rank(with_intercept) == with_intercept.shape[1]


@pytest.mark.regression
def test_fitting_twice_gives_the_same_artifact_version(network, history):
    first, second = (fit_poisson(history, network, history.weeks, "full") for _ in range(2))
    assert first == second and first["model_version"].startswith("pr-")
    assert naive_artifact(history, network, history.weeks)["model_version"].startswith("sn-")


@pytest.mark.regression
def test_a_slice_with_no_actual_demand_has_an_undefined_wape_not_zero(network, history):
    """Zero-denominator handling: R3 has no midday service, so its WAPE there is undefined."""
    report = benchmark.run_folds(history, network, ("full",))
    for model in ("baseline", "full"):
        cell = report["models"][model]["pooled"]["route_band:R3:midday"]
        assert cell["wape"] is None and cell["undefined"] == "NO_SCHEDULED_SERVICE"
        assert report["models"][model]["pooled"]["overall"]["wape"] > 0
    cell = benchmark.metrics({"quiet": {"n": 10, "abs_error": 10.0, "error": 10.0, "actual": 0.0}})[
        "quiet"
    ]
    assert cell["wape"] is None and cell["undefined"] == "ZERO_ACTUAL_DEMAND"
    assert cell["mae"] == 1.0
