"""Named regressions for the scenario tool. Synthetic data only."""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest

from mobility_lab.data import parse_network
from mobility_lab.domain import Principal, ToolResult
from mobility_lab.errors import InvalidRequest
from mobility_lab.tools import AgentToolAdapter, ToolContext

from ..conftest import INES, ROOT, Env

pytestmark = pytest.mark.regression


def tool(env: Env, name: str, **args):
    adapter = AgentToolAdapter(ToolContext(lab=env.service.lab, principal=INES, role="analyst"))
    return ToolResult.model_validate(adapter.call(name, args))


def values(result: ToolResult) -> dict[str, Any]:
    return {v.id: v.value for v in result.values}


def test_a_scenario_that_changes_nothing_returns_the_forecast_unchanged(env: Env):
    for spec in (
        {"headway_factor": 1.0},
        {"headway_minutes": 10.0},
    ):  # R2 runs every 10 minutes in the am peak
        got = values(tool(env, "run_scenario", route_id="R2", band="am_peak", **spec))
        assert got["scenario_boardings"] == got["baseline_boardings"]
        assert (
            got["scenario_weak_response"]
            == got["scenario_strong_response"]
            == got["baseline_boardings"]
        )
        assert got["boardings_change"] == 0 and got["boardings_change_percent"] == 0
        assert got["network_after"] == got["network_before"]
        assert got["trips_after"] == got["trips_before"]


def test_the_same_request_gives_the_same_result_and_the_same_id(env: Env):
    first = tool(env, "run_scenario", route_id="R1", band="midday", headway_minutes=9.0)
    second = tool(env, "run_scenario", route_id="R1", band="midday", headway_minutes=9.0)
    assert first == second
    other = tool(env, "run_scenario", route_id="R1", band="midday", headway_minutes=10.0)
    assert other.result_id != first.result_id


@pytest.mark.parametrize(
    ("spec", "code"),
    [
        ({"headway_minutes": 0.0}, "IMPOSSIBLE_CHANGE"),
        ({"headway_minutes": -4.0}, "IMPOSSIBLE_CHANGE"),
        ({"headway_factor": 0.0}, "IMPOSSIBLE_CHANGE"),
        ({"headway_factor": float("inf")}, "IMPOSSIBLE_CHANGE"),
        ({"headway_minutes": 1.0}, "CHANGE_OUT_OF_RANGE"),
        ({"headway_factor": 5.0}, "CHANGE_OUT_OF_RANGE"),
        ({}, "CHANGE_NOT_STATED"),
        ({"headway_factor": 2.0, "headway_minutes": 12.0}, "CHANGE_NOT_STATED"),
    ],
)
def test_impossible_inputs_are_refused_with_a_reason(env: Env, spec, code):
    with pytest.raises(InvalidRequest) as err:
        tool(env, "run_scenario", route_id="R1", band="am_peak", **spec)
    assert err.value.code == code


def test_a_headway_outside_2_to_120_minutes_is_refused(env: Env):
    # R6 runs every 60 minutes in the evening. Twice that is inside the factor range and outside the headway range.
    with pytest.raises(InvalidRequest) as err:
        tool(env, "run_scenario", route_id="R6", band="evening", headway_factor=2.5)
    assert err.value.code == "HEADWAY_OUT_OF_RANGE"


def test_unknown_route_band_and_extra_fields_are_refused(env: Env):
    for args, code in (
        ({"route_id": "R99", "band": "am_peak", "headway_minutes": 10.0}, "UNKNOWN_ROUTE"),
        ({"route_id": "R1", "band": "night", "headway_minutes": 10.0}, "INVALID_TOOL_ARGUMENTS"),
        (
            {"route_id": "R1", "band": "am_peak", "headway_minutes": 10.0, "sql": "select 1"},
            "INVALID_TOOL_ARGUMENTS",
        ),
        (
            {"route_id": "R1", "band": "am_peak", "headway_minutes": 10.0, "week": 9},
            "INVALID_TOOL_ARGUMENTS",
        ),
        ({"route_id": "R3", "band": "midday", "headway_minutes": 10.0}, "NO_SERVICE_IN_BAND"),
    ):
        with pytest.raises(InvalidRequest) as err:
            tool(env, "run_scenario", **args)
        assert err.value.code == code


def test_no_output_is_negative_over_the_whole_allowed_range(env: Env):
    signed = {"boardings_change", "boardings_change_percent"}
    for route in ("R1", "R3", "R6"):
        for factor in (0.25, 0.5, 1.0, 2.0, 4.0):
            for band in ("am_peak", "all"):
                try:
                    got = values(
                        tool(env, "run_scenario", route_id=route, band=band, headway_factor=factor)
                    )
                except InvalidRequest as exc:
                    assert exc.code == "HEADWAY_OUT_OF_RANGE"
                    continue
                assert all(v is None or v >= 0 for k, v in got.items() if k not in signed)
                assert (got["boardings_change"] > 0) == (factor < 1) or factor == 1


def test_route_parts_add_up_to_the_network_totals(env: Env):
    for band in ("pm_peak", "weekend", "all"):
        result = tool(env, "run_scenario", route_id="R4", band=band, headway_factor=0.5)
        got = values(result)
        assert sum(p["before"] for p in result.table.values()) == got["network_before"]
        assert sum(p["after"] for p in result.table.values()) == got["network_after"]
        assert got["network_after"] - got["network_before"] == got["boardings_change"]
        assert result.table["R4"] == {
            "before": got["baseline_boardings"],
            "after": got["scenario_boardings"],
        }
        # Only the changed route moves.
        assert all(p["before"] == p["after"] for route, p in result.table.items() if route != "R4")


def test_the_weak_and_strong_response_bracket_the_central_value(env: Env):
    more = values(tool(env, "run_scenario", route_id="R1", band="am_peak", headway_minutes=6.0))
    assert (
        more["baseline_boardings"]
        < more["scenario_weak_response"]
        < more["scenario_boardings"]
        < more["scenario_strong_response"]
    )
    fewer = values(tool(env, "run_scenario", route_id="R1", band="am_peak", headway_minutes=12.0))
    assert (
        fewer["baseline_boardings"]
        > fewer["scenario_weak_response"]
        > fewer["scenario_boardings"]
        > fewer["scenario_strong_response"]
    )


def test_a_zero_forecast_gives_an_undefined_percentage_and_a_note(env: Env):
    """Zero demand: the baseline is zero, so the percentage is undefined, not zero and not an error."""
    lab = env.service.lab
    serving = lab.serving()
    block = serving.block.copy()
    block[lab.network.route_ids.index("R6")] = 0.0
    lab._serving[(serving.model_version, serving.demand.sha256)] = dataclasses.replace(
        serving, block=block
    )
    result = tool(env, "run_scenario", route_id="R6", band="am_peak", headway_minutes=20.0)
    got = values(result)
    assert (
        got["baseline_boardings"] == 0
        and got["scenario_boardings"] == 0
        and got["boardings_change"] == 0
    )
    assert got["boardings_change_percent"] is None
    assert result.value("boardings_change_percent").display == "undefined"
    assert any("undefined" in note for note in result.notes)
    assert got["boardings_per_trip_before"] == 0


def test_a_route_with_a_missing_link_cannot_be_timed(env: Env):
    """Missing links: vehicle hours need every link of the route. A gap is an error, not a zero."""
    lab = env.service.lab
    text = (ROOT / "fixtures" / "network.json").read_text(encoding="utf-8")
    broken = parse_network(text)
    key = next(k for k in broken.link_minutes if k[0] == "R4")
    links = dict(broken.link_minutes)
    del links[key]
    lab.network = dataclasses.replace(lab.network, link_minutes=links)
    with pytest.raises(InvalidRequest) as err:
        tool(env, "run_scenario", route_id="R4", band="am_peak", headway_minutes=15.0)
    assert err.value.code == "MISSING_LINK"
    # Other routes are not affected, and nothing is reported for the broken one.
    assert (
        values(tool(env, "run_scenario", route_id="R1", band="am_peak", headway_minutes=6.0))[
            "vehicle_hours_after"
        ]
        > 0
    )


def test_history_tools_count_what_the_table_holds(env: Env):
    total = values(tool(env, "history_total", route_id="R3", band="all", weeks=2))
    peaks = sum(
        values(tool(env, "history_total", route_id="R3", band=band, weeks=2))["total_boardings"]
        for band in ("am_peak", "pm_peak")
    )
    assert total["total_boardings"] == peaks  # R3 runs in the two peaks only
    with pytest.raises(InvalidRequest) as err:
        tool(env, "history_total", route_id="R1", band="all", weeks=13)
    assert err.value.code == "INVALID_TOOL_ARGUMENTS"
    assert Principal(principal_id="x", roles=[]).roles == []
