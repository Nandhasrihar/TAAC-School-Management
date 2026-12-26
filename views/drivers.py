import plotly.express as px
import streamlit as st

from core import metrics as M
from ui.components import chart, header, kpis, need, table


def render(m):
    header("Driver Performance Analytics", "Activity and a rate-based score from idling, routing and fuel alerts.")
    need(m.trips, "trips")
    d = M.driver_scorecard(m)
    kpis([("Drivers", f"{len(d):,}", "With activity in view"),
          ("Average score", f"{d.score.mean():.1f}", "Out of 100", "var(--text)"),
          ("Need coaching", f"{d.grade.isin(['C', 'D']).sum():,}", "Grade C or D", "#B97400"),
          ("With fuel alerts", f"{(d.get('fuel_alerts', 0) > 0).sum():,}", "Review with fleet manager", "#D12B50")])
    st.caption("Each driver is assigned to one bus in this data, so driver and vehicle effects cannot be separated. "
               "Do not use the score alone for disciplinary decisions.")
    left, right = st.columns(2)
    with left:
        chart(px.histogram(d, x="score", nbins=30, title="Score distribution"))
    with right:
        chart(px.scatter(d, x="avg_idle", y="avg_deviation", color="grade", hover_name="driver_name", size="trips",
                         title="Idling vs route deviation", category_orders={"grade": list("ABCD")},
                         labels={"avg_idle": "Avg idle (min)", "avg_deviation": "Avg deviation (%)"}))
    who = st.selectbox("Driver detail", d.driver_id, format_func=dict(zip(d.driver_id, d.driver_name)).get, key="drv")
    row = d[d.driver_id == who].iloc[0]
    kpis([("Score", f"{row.score:.1f}", f"Grade {row.grade}"), ("Trips", f"{int(row.trips):,}", f"{row.km:,.0f} km"),
          ("Avg idle", f"{row.avg_idle:.1f} min", f"{int(row.idle_alerts)} alerts"),
          ("Fuel alerts", f"{int(row.fuel_alerts)}", f"of {int(row.fills)} fills")])
    daily = m.trips[m.trips.driver_id == who].groupby("date", as_index=False).idle_minutes.sum()
    if len(daily):
        chart(px.bar(daily, x="date", y="idle_minutes", title="Daily idle minutes",
                     labels={"date": "", "idle_minutes": "Minutes"}))
    st.subheader("Scorecard")
    table(d.round(2), key="drivers")
    with st.expander("Score formula"):
        st.write("100 − 1.5 × (avg idle − 10 min) − 1.5 × avg deviation % − 200 × route-alert rate "
                 "− 100 × idle-alert rate − 100 × fuel-alert rate − 3 × avg driver/provider litre gap. "
                 "Weights are a starting policy, to be agreed with management.")
