import pandas as pd
import streamlit as st

from core import metrics as M
from core.anomaly_detection import bus_risk_report
from core.loader import DataError, load_workbook
from core.reports import to_excel
from ui.components import header, table


def render(m):
    header("Data Management & Reports", "Replace the workbook, check data quality and export reports.")
    tab1, tab2, tab3 = st.tabs(["Reports", "Upload & quality", "Browse data"])
    with tab1:
        st.write("Reports follow the sidebar filters.")
        sheets = {"KPIs": pd.DataFrame(M.kpis(m).items(), columns=["measure", "value"]),
                  "Fuel alerts": M.alerts(m.fuel),
                  "Bus risk register": bus_risk_report(m.fuel, m.trips, m.buses, m.sensor_events, m.settings),
                  "Bus summary": M.bus_summary(m),
                  "Driver scorecard": M.driver_scorecard(m) if len(m.trips) else pd.DataFrame(),
                  "Route alerts": m.trips[m.trips.trip_flag != "Normal"], "Loss analysis": M.loss_breakdown(m)}
        st.download_button("Download management report (Excel)", to_excel(sheets), "TAAC_Report.xlsx",
                           type="primary")
    with tab2:
        up = st.file_uploader("Upload a workbook with the same sheets and columns", type="xlsx", key="uploader")
        if up is not None and st.button("Use this workbook"):
            try:
                load_workbook(up)
            except DataError as exc:
                st.error(f"Not loaded. {exc}")
            else:
                st.session_state.upload_bytes = up.getvalue()
                for key in [k for k in st.session_state if k.startswith("f_")]:
                    del st.session_state[key]
                st.rerun()
        if st.session_state.get("upload_bytes") and st.button("Return to bundled dataset"):
            del st.session_state["upload_bytes"]
            st.rerun()
        issues = st.session_state.issues
        if issues:
            for item in issues:
                st.warning(item)
        else:
            st.success("Schema, keys and relationships passed validation.")
        full = st.session_state.full_model
        over = (full.fuel.litres_filled > full.fuel.tank_capacity_litres).sum()
        if over:
            st.warning(f"{over:,} fills exceed the bus's recorded tank capacity. Verify capacities in Bus_Master.")
        st.dataframe(pd.DataFrame([(n, len(d), len(d.columns)) for n, d in st.session_state.tables.items()],
                                  columns=["Worksheet", "Rows", "Columns"]), hide_index=True)
    with tab3:
        name = st.selectbox("Worksheet", list(st.session_state.tables), key="browse")
        df = st.session_state.tables[name]
        if len(df) > 5000:
            st.caption(f"Showing the first 5,000 of {len(df):,} rows.")
        table(df.head(5000), key=f"sheet_{name}")
