import plotly.express as px
import streamlit as st

from core import metrics as M
from ui.components import chart, header, kpis, money, need, table


def render(m):
    header("Fuel Consumption Analytics", "Consumption, mileage and spend by bus, station and period.")
    need(m.fuel, "fuel records")
    stations = st.multiselect("Fuel station", sorted(m.fuel.station_name.unique()), key="fuel_stations")
    f = m.fuel[m.fuel.station_name.isin(stations)] if stations else m.fuel
    measured = f.dropna(subset=["kmpl"])
    kpis([("Litres", f"{f.litres_filled.sum():,.0f}", f"{len(f):,} fills"),
          ("Spend", money(f.total_cost.sum()), f"Avg ₹{M.safe_div(f.total_cost.sum(), f.litres_filled.sum()):.2f}/L", "var(--text)"),
          ("Average fill", f"{f.litres_filled.mean():.1f} L", "Per transaction"),
          ("Mileage", f"{M.safe_div(measured.km_since_fill.sum(), measured.litres_filled.sum()):.2f} km/L",
           "Fill-to-fill distance", "var(--text)")])
    by = st.radio("Group by", ["Day", "Week"], horizontal=True, key="fuel_period")
    period = f.date if by == "Day" else f.date.dt.to_period("W").dt.start_time
    trend = f.groupby(period.rename("period"))[["litres_filled", "total_cost"]].sum().reset_index()
    chart(px.bar(trend, x="period", y="litres_filled", hover_data=["total_cost"], title=f"Litres by {by.lower()}",
                 labels={"period": "", "litres_filled": "Litres"}))
    left, right = st.columns(2)
    with left:
        station = f.groupby("station_name", as_index=False).litres_filled.sum().sort_values("litres_filled")
        chart(px.bar(station, x="litres_filled", y="station_name", orientation="h", title="Litres by station",
                     labels={"litres_filled": "Litres", "station_name": ""}))
    with right:
        chart(px.histogram(measured, x="kmpl", nbins=50, title="Distribution of km/L per fill", labels={"kmpl": "km/L"}))

    st.subheader("Actual mileage vs specification")
    summary = M.bus_summary(m).dropna(subset=["actual_kmpl"])
    if summary.empty:
        st.info("At least two fills per bus are needed to measure mileage. Widen the date range.")
        return
    fig = px.scatter(summary, x="expected_mileage_kmpl", y="actual_kmpl", color="make_model", hover_name="bus_id",
                     labels={"expected_mileage_kmpl": "Specification km/L", "actual_kmpl": "Actual km/L"})
    lo, hi = summary.expected_mileage_kmpl.min(), summary.expected_mileage_kmpl.max()
    fig.add_shape(type="line", x0=lo, y0=lo, x1=hi, y1=hi, line=dict(dash="dash", color="#7C8298"))
    chart(fig)
    low = (summary.spec_gap_pct < -20).sum()
    st.warning(f"{low} of {len(summary)} buses run more than 20% below specification. Calibrate the specification "
               "values against controlled full-tank tests before treating this gap as theft.")
    st.caption("Mileage uses all fills for the listed buses in view (all stations).")
    table(summary.sort_values("spec_gap_pct"), ["bus_id", "registration_no", "make_model", "fills", "litres", "fuel_cost",
                                                "expected_mileage_kmpl", "actual_kmpl", "spec_gap_pct"], key="mileage")
