import io
from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from core import anomaly_detection as AD
from core import assistant
from core import metrics as M
from core.config import DEFAULT_DATASET
from core.loader import DataError, load_workbook
from core.model import apply_filters, build_model
from core.reports import clean, to_excel

ROOT = Path(__file__).resolve().parents[1]
VIEWS = ["vehicles", "executive", "theft", "fuel", "gps", "drivers", "financial", "bus", "anomaly", "data"]


@pytest.fixture(scope="module")
def tables():
    return load_workbook(DEFAULT_DATASET)[0]


@pytest.fixture(scope="module")
def model(tables):
    return build_model(tables)


def test_joins_keep_row_counts(tables, model):
    assert len(model.fuel) == len(tables["Fuel_Transactions"])
    assert len(model.trips) == len(tables["Trip_Summary"])


def test_totals_reconcile_with_source(tables, model):
    spend = tables["Fuel_Transactions"].total_cost.sum()
    assert M.kpis(model)["spend"] == pytest.approx(spend)
    assert M.bus_summary(model).fuel_cost.sum() == pytest.approx(spend)


def test_labels_are_not_model_inputs(tables, model):
    blind = dict(tables)
    blind["Fuel_Transactions"] = tables["Fuel_Transactions"].drop(columns="planted_case_label")
    blind["Trip_Summary"] = tables["Trip_Summary"].drop(columns="route_anomaly_planted")
    other = build_model(blind)
    assert (other.fuel.risk_score == model.fuel.risk_score).all()
    assert (other.trips.ml_flag == model.trips.ml_flag).all()


def test_filters(model):
    one = apply_filters(model, buses=["BUS023"], start="2026-11-10", end="2026-11-20")
    assert set(one.fuel.bus_id) == set(one.trips.bus_id) == {"BUS023"}
    assert one.fuel.date.between("2026-11-10", "2026-11-20").all()
    assert set(one.gps.trip_id) <= set(one.trips.trip_id)
    empty = apply_filters(model, buses=["NOPE"])
    assert M.kpis(empty)["spend"] == 0
    M.bus_summary(empty), M.loss_breakdown(empty), M.driver_scorecard(empty)


def test_missing_sheet_is_reported():
    buf = io.BytesIO()
    pd.DataFrame({"a": [1]}).to_excel(buf, index=False)
    buf.seek(0)
    with pytest.raises(DataError, match="Missing worksheet"):
        load_workbook(buf)


def test_export_blocks_formulas_and_hides_labels():
    df = pd.DataFrame({"name": ["=1+1"], "planted_case_label": ["x"]})
    assert clean(df).columns.tolist() == ["name"]
    wb = openpyxl.load_workbook(io.BytesIO(to_excel({"s": df})))
    assert wb["s"]["A2"].data_type == "s"


def _script(view, filters):
    return f"""
import streamlit as st
from core.config import DEFAULT_DATASET
from core.loader import load_workbook
from core.model import build_model, apply_filters
from ui import theme
from views import {view}
theme.apply()
tables, issues = load_workbook(DEFAULT_DATASET)
full = build_model(tables)
st.session_state.update(full_model=full, tables=tables, issues=issues)
{view}.render(apply_filters(full, **{filters!r}))
"""


@pytest.mark.parametrize("view", VIEWS)
@pytest.mark.parametrize("filters", [{}, {"buses": ["BUS023"]}, {"buses": ["NOPE"]},
                                     {"start": "2026-11-01", "end": "2026-11-01"},
                                     {"start": "2026-11-30", "end": "2026-11-30"}],
                         ids=["all", "one-bus", "empty", "one-day", "trips-only"])
def test_every_view_renders(view, filters):
    at = AppTest.from_string(_script(view, filters), default_timeout=90).run()
    assert not at.exception, [e.value for e in at.exception]


def test_app_boots_and_thresholds_apply():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90).run()
    assert not at.exception and not at.error[1:]
    next(s for s in at.slider if s.label.startswith("Excess fuel")).set_value(40.0).run()
    assert not at.exception


def _sensor(levels, speed=0, ignition=0):
    times = pd.date_range("2026-11-10 22:00", periods=len(levels), freq="10min")
    return pd.DataFrame({"bus_id": "BUS001", "reading_time": times, "fuel_level_litres": levels,
                         "speed_kmph": speed, "ignition_on": ignition})


def test_sensor_detects_stationary_drop():
    events = AD.detect_fuel_level_drops(_sensor([60, 60, 60, 45, 45, 45]))
    assert events.bus_id.tolist() == ["BUS001"] and events.drop_litres.iloc[0] == 15


@pytest.mark.parametrize("readings", [_sensor([60, 60, 45, 60, 60, 60]),          # single-reading slosh
                                      _sensor([60, 60, 60, 45, 45, 45], speed=30),  # moving: not judged
                                      _sensor([60, 59.9, 59.8, 59.7, 59.6], ignition=1)],  # idle burn
                         ids=["slosh", "moving", "idling"])
def test_sensor_ignores_normal_behaviour(readings):
    assert AD.detect_fuel_level_drops(readings).empty


def test_sensor_sheet_flows_into_bus_report(tables):
    model = build_model({**tables, "Fuel_Sensor": _sensor([60, 60, 60, 40, 40, 40])})
    report = AD.bus_risk_report(model.fuel, model.trips, model.buses, model.sensor_events)
    row = report[report.bus_id == "BUS001"].iloc[0]
    assert row.risk_score >= 60 and "Fuel-level drop" in row.anomaly_types


def test_bus_report_rules(model):
    report = AD.bus_risk_report(model.fuel, model.trips, model.buses)
    assert len(report) == len(model.buses) and report.risk_score.between(0, 100).all()
    assert (report[report.confidence == "ML only"].risk_score <= 15).all()
    quality_only = model.fuel[(model.fuel.reasons == "") & (model.fuel.dq_issues != "")]
    assert len(quality_only) and (quality_only.risk_score == 0).all()
    flagged = report[report.risk_score >= AD.ALERT_SCORE]
    assert (flagged.evidence != "").all() and (flagged.recommended_steps != "").all()


def test_identifiers_are_not_model_features():
    assert not {"bus_id", "driver_id", "planted_case_label"} & set(AD.FUEL_FEATURES + AD.TRIP_FEATURES)


def test_asgi_entrypoint():
    from starlette.testclient import TestClient

    from asgi import app
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/_stcore/health").status_code == 200


def test_assistant_answers_from_data(model):
    report = AD.bus_risk_report(model.fuel, model.trips, model.buses)
    assert "BUS044" in assistant.answer("tell me about bus 44", model, report)
    assert f"{model.fuel.total_cost.sum():,.0f}" in assistant.answer("total spend", model, report)
    assert "Ask about" in assistant.answer("hello", model, report)
