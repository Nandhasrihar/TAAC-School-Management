import pandas as pd
import plotly.express as px
import streamlit as st

from core import anomaly_detection as AD
from core.reports import to_csv
from ui.components import chart, header, kpis, need, table
from ui.theme import RISK_COLORS


@st.cache_data(show_spinner="Injecting test cases…")
def _injection(fuel, trips, settings):
    return AD.injection_test(fuel, trips, settings)


def render(m):
    header("AI Anomaly Detection", "Rules, bus baselines and Isolation Forest combined. Leads to verify, not verdicts.")
    need(m.buses, "buses")
    report = AD.bus_risk_report(m.fuel, m.trips, m.buses, m.sensor_events, m.settings)
    register, fills, quality, proof = st.tabs(["Bus risk register", "ML outliers", "Data quality & sensor",
                                               "Validation & limits"])
    with register:
        counts = report.risk_level.value_counts()
        kpis([(level, f"{counts.get(level, 0):,}", "buses", RISK_COLORS[level] if level != "Clear" else "#7C8298") for level in AD.RISK_ORDER])
        levels = st.multiselect("Risk level", AD.RISK_ORDER, default=AD.RISK_ORDER[:3], key="reg_levels")
        view = report[report.risk_level.isin(levels or AD.RISK_ORDER)]
        table(view, ["bus_id", "registration_no", "risk_score", "risk_level", "confidence", "anomaly_types",
                     "latest_detected", "first_detected", "evidence", "recommended_steps", "score_breakdown"],
              key="register", download=False)
        st.download_button("Download full register for all buses in view (CSV)", to_csv(report),
                           "TAAC_bus_risk_register.csv", "text/csv")
        if len(view):
            who = st.selectbox("Open one bus", view.bus_id, key="reg_bus")
            r = view[view.bus_id == who].iloc[0]
            st.markdown(f"#### {who}: {r.risk_score}/100 · {r.risk_level}")
            st.markdown(f"**Score:** {r.score_breakdown or 'no signals'}")
            st.markdown("**Evidence**\n" + "\n".join(f"- {e}" for e in (r.evidence or "None").split(" | ")))
            st.markdown(f"**Next steps:** {r.recommended_steps or 'None required.'}")
    with fills:
        kind = st.radio("Data", ["Fuel fills", "Trips"], horizontal=True, key="ml_kind")
        df = m.fuel if kind == "Fuel fills" else m.trips
        need(df, "records")
        flagged = df[df.ml_flag].sort_values("ml_score", ascending=False)
        if kind == "Fuel fills":
            x, y, both = "excess_litres", "mismatch_litres", (flagged.risk_score >= AD.ALERT_SCORE).sum()
            cols = ["transaction_datetime", "bus_id", "litres_filled", "excess_litres", "ml_score", "ml_drivers",
                    "risk_score", "reasons"]
        else:
            x, y, both = "distance_deviation_pct", "idle_minutes", (flagged.route_alert | flagged.idle_alert).sum()
            cols = ["trip_start", "bus_id", "route_name", "distance_deviation_pct", "idle_minutes", "ml_score",
                    "ml_drivers", "trip_flag"]
        st.write(f"**{len(flagged):,}** outliers in {len(df):,} records; **{both:,}** are also flagged by rules.")
        if len(flagged):
            plot = df.dropna(subset=[x, y]).assign(result=lambda d: d.ml_flag.map({True: "Outlier", False: "Normal"}))
            chart(px.scatter(plot, x=x, y=y, color="result", hover_data=["bus_id"], render_mode="webgl",
                             color_discrete_map={"Outlier": "#D12B50", "Normal": "#C9C0FF"}))
            table(flagged, cols, key="ml_results")
    with quality:
        st.caption("These problems reduce trust in the data. They add nothing to any risk score.")
        issues = m.fuel.dq_issues.str.split("; ").explode()
        issues = issues[issues.fillna("") != ""]
        if len(issues):
            summary = pd.DataFrame({"issue": issues, "bus": m.fuel.bus_id.loc[issues.index]})
            summary = summary.groupby("issue").agg(fills=("bus", "size"), buses=("bus", "nunique")).reset_index()
            st.dataframe(summary, hide_index=True)
            table(report[report.data_quality_issues != ""], ["bus_id", "data_quality_issues", "data_quality_steps"],
                  key="dq")
        else:
            st.success("No data-quality issues in view.")
        st.subheader("Fuel-level sensor")
        if "Fuel_Sensor" not in st.session_state.tables:
            st.info("No sensor data yet. Add a `Fuel_Sensor` sheet with columns: " + ", ".join(AD.SENSOR_COLUMNS))
        elif len(m.sensor_events):
            table(m.sensor_events, key="sensor")
        else:
            st.success("No unexplained stationary drops in view.")
    with proof:
        full = st.session_state.full_model
        full_report = AD.bus_risk_report(full.fuel, full.trips, full.buses, full.sensor_events, full.settings)
        v = AD.validate(full.fuel, full.trips, full_report)
        if len(v):
            st.markdown("**Against the planted demo labels** (full dataset; labels are never inputs)")
            st.dataframe(v, hide_index=True)
            st.dataframe(AD.recall_by_case(full.fuel), hide_index=True)
            st.caption("Rule thresholds were chosen with these labels visible, so treat this as a consistency check.")
        st.markdown("**Injection test** (plants new cases in unflagged fills; independent of the labels)")
        if st.button("Run injection test", key="run_injection"):
            st.session_state.injected = True
        if st.session_state.get("injected"):
            st.dataframe(_injection(full.fuel, full.trips, full.settings), hide_index=True)
        st.markdown("""
**Limitations**
- Synthetic data: real-world accuracy is unknown until alerts are checked against field investigations.
- About 10 fills per bus is a thin baseline; historical mode cannot judge a bus's first few fills.
- Theft that happens on most fills becomes the baseline and goes unnoticed.
- Isolation Forest finds *unusual*, not *dishonest*; its outlier share is a setting, not something it learns.
- Without a fuel-level sensor, siphoning between fills is only visible through higher later consumption.
- A risk score is not a probability. It never establishes that any person did anything wrong.
""")
