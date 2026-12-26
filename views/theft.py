import plotly.express as px
import streamlit as st

from core import metrics as M
from core.anomaly_detection import DATA, RISK_ORDER, RULES
from ui.components import chart, header, kpis, money, need, table
from ui.theme import RISK_COLORS


def render(m):
    header("Diesel Theft Detection", "Explainable rules over every fill. Alerts are leads to verify, not proof of theft.")
    need(m.fuel, "fuel records")
    c1, c2 = st.columns(2)
    levels = c1.multiselect("Risk level", RISK_ORDER[:3], default=RISK_ORDER[:2], key="theft_levels")
    reasons = c2.multiselect("Reason", [n for n, r in RULES.items() if r[0] != DATA and "sensor" not in r[2] and "Fuel-level" not in n], key="theft_reasons")
    view = m.fuel[m.fuel.risk_level.isin(levels or RISK_ORDER[:3])]
    if reasons:
        view = view[view.reasons.map(lambda r: any(x in r for x in reasons))]
    view = view.sort_values(["risk_score", "transaction_datetime"], ascending=False)

    kpis([("Fills listed", f"{len(view):,}", f"of {len(m.fuel):,} in view", "#D12B50"),
          ("Critical", f"{(view.risk_level == 'Critical').sum():,}", "Score 60 or more", "#D12B50"),
          ("Excess litres", f"{view.excess_litres[view.excess_value > 0].sum():,.0f}", "Above own-bus baseline", "#B97400"),
          ("Value at risk", money(view.excess_value.sum() + view.overcharge.sum()), "Excess + overcharge", "#B97400")])
    need(view, "alerts")

    left, right = st.columns(2)
    with left:
        counts = view.reasons.str.split("; ").explode().value_counts().reset_index()
        chart(px.bar(counts, x="count", y="reasons", orientation="h", title="Why fills were flagged",
                     labels={"count": "Fills", "reasons": ""}))
    with right:
        chart(px.scatter(view, x="transaction_datetime", y="litres_filled", color="risk_level", size="risk_score",
                         hover_data=["bus_id", "reasons"], color_discrete_map=RISK_COLORS,
                         title="When flagged fills happened", labels={"transaction_datetime": "", "litres_filled": "Litres"}))
    st.subheader("Investigation queue")
    table(view, ["transaction_id", "transaction_datetime", "bus_id", "driver_name", "station_name", "litres_filled",
                 "needed_litres", "excess_litres", "price_per_litre", "risk_score", "reasons", "evidence", "action", "dq_issues"],
          key="theft_alerts")
    with st.expander("How the score works"):
        st.markdown(f"""
- **Baseline:** this bus's median km per litre from its *other* fills (or earlier fills only, in historical mode).
- **Points:** """ + ", ".join(f"{n} {r[1]}" for n, r in RULES.items() if r[1]) + f""". Excess above 35% scores 50.
- **Thresholds:** excess over {m.settings.excess_pct:.0f}% and {m.settings.excess_litres:.0f} L.
- **Levels:** Critical ≥60, High ≥35 (both are alerts), Watch ≥15.
- **Data-quality issues** (tank capacity, odometer, specification) add no points.
- **Blind spot:** a bus losing fuel on *most* fills shifts its own baseline and can pass.
""")
