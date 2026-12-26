import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from core import metrics as M
from core.anomaly_detection import bus_risk_report
from core.reports import to_excel
from ui.components import chart, header, kpis, money, need, table


def render(m):
    header("Individual Bus Investigation", "One bus: fills, trips, alerts and a downloadable case file.")
    need(m.buses, "buses")
    s = M.bus_summary(m).sort_values(["leakage", "max_risk"], ascending=False)
    labels = {r.bus_id: f"{r.bus_id} · {r.registration_no} · {int(r.alerts)} alert(s)" for r in s.itertuples()}
    bus_id = st.selectbox("Bus (highest leakage first)", list(labels), format_func=labels.get, key="inv_bus")
    row = s[s.bus_id == bus_id].iloc[0]
    fuel = m.fuel[m.fuel.bus_id == bus_id].sort_values("transaction_datetime")
    trips = m.trips[m.trips.bus_id == bus_id].sort_values("trip_start")
    driver = m.drivers[m.drivers.assigned_bus_id == bus_id]
    who = f"{driver.driver_name.iloc[0]} ({driver.license_status.iloc[0]} licence)" if len(driver) else "Unassigned"
    st.markdown(f"**{row.make_model}** · {row.route_name} · {row.area} · Driver: **{who}**")
    mileage = "n/a" if pd.isna(row.actual_kmpl) else f"{row.actual_kmpl:.2f} km/L"
    kpis([("Fuel cost", money(row.fuel_cost), f"{row.litres:,.0f} L"),
          ("Mileage", mileage, f"Specification {row.expected_mileage_kmpl:.2f}", "var(--text)"),
          ("Alerts", f"{int(row.alerts)}", f"{int(row.route_alerts)} route alert(s)", "#D12B50"),
          ("Suspected leakage", money(row.leakage), "Excess + overcharge", "#B97400")])

    bad = M.alerts(fuel)
    case = bus_risk_report(fuel, trips, m.buses[m.buses.bus_id == bus_id],
                           m.sensor_events[m.sensor_events.bus_id == bus_id], m.settings).iloc[0]
    st.markdown(f"**Engine risk: {case.risk_score}/100 · {case.risk_level}** · confidence: {case.confidence}"
                + (f" · {case.score_breakdown}" if case.score_breakdown else ""))
    if case.anomaly_types:
        box = st.error if case.risk_score >= 35 else st.warning
        box(f"**Investigation recommended:** {case.anomaly_types}")
        st.markdown("\n".join(f"- {line}" for line in case.evidence.split(" | ")))
        st.markdown(f"**Next steps:** {case.recommended_steps}")
    else:
        st.success("No suspicious evidence for this bus in the selected period.")
    if case.data_quality_issues:
        st.info(f"**Data quality (not evidence of theft):** {case.data_quality_issues}. {case.data_quality_steps}")
    if len(fuel):
        fig = go.Figure()
        fig.add_bar(x=fuel.transaction_datetime, y=fuel.litres_filled, name="Litres filled",
                    marker_color=["#D12B50" if v >= 35 else "#7B68EE" for v in fuel.risk_score])
        fig.add_scatter(x=fuel.transaction_datetime, y=fuel.needed_litres, name="Expected from own baseline",
                        mode="lines+markers", line=dict(color="#1F1836"))
        fig.update_layout(title="Filled vs expected litres (red = alert)")
        chart(fig)
    if len(trips):
        chart(px.line(trips, x="trip_start", y=["planned_distance_km", "actual_distance_km"],
                      title="Planned vs actual distance per trip", labels={"trip_start": "", "value": "km", "variable": ""}))
    tab1, tab2 = st.tabs(["Fuel transactions", "Trips"])
    with tab1:
        table(fuel, ["transaction_datetime", "station_name", "litres_filled", "needed_litres", "km_since_fill", "kmpl",
                     "total_cost", "risk_score", "reasons"], key="bus_fuel")
    with tab2:
        table(trips, ["trip_id", "trip_start", "shift", "actual_distance_km", "distance_deviation_pct",
                      "idle_minutes", "trip_flag"], key="bus_trips")
    st.download_button("Download case file (Excel)", to_excel(
        {"Risk": case.to_frame().T.infer_objects(), "Summary": s[s.bus_id == bus_id], "Alerts": bad, "Fuel": fuel, "Trips": trips}),
        f"TAAC_case_{bus_id}.xlsx")
