import pandas as pd
import plotly.express as px
import streamlit as st

from core import metrics as M
from ui.components import chart, header, kpis, money, need, table


def render(m):
    header("Financial Loss Analysis", "What the alerts are worth, separated by how certain each figure is.")
    need(m.fuel, "fuel records")
    loss = M.loss_breakdown(m)
    spend, total = m.fuel.total_cost.sum(), loss.amount.sum()
    dates = pd.concat([m.fuel.date, m.trips.date])
    days = (dates.max() - dates.min()).days + 1
    kpis([("Fuel spend", money(spend), f"{days} days in view", "var(--text)"),
          ("Potential loss", money(total), f"{M.safe_div(total, spend) * 100:.2f}% of spend", "#D12B50"),
          ("Billing variance", money(loss.amount.iloc[0]), "Claimable from provider", "#B97400")])
    st.caption("Categories can overlap (a detour raises fuel use), so the total is an upper estimate.")
    left, right = st.columns(2)
    with left:
        chart(px.bar(loss, x="category", y="amount", color="confidence", title="Loss by category",
                     labels={"category": "", "amount": "₹"}))
    with right:
        rate = st.slider("Share of potential loss you expect to recover (%)", 0, 100, 50, key="recover")
        school = st.slider("Operating days per year", 180, 365, 220, key="opdays")
        annual = M.safe_div(total, days) * school
        st.metric("Projected annual loss", money(annual))
        st.metric("Projected annual saving", money(annual * rate / 100))
        st.caption("Straight-line projection from the days in view. It is a scenario, not a forecast.")
    table(loss, key="loss_categories", search=False)
    st.subheader("Leakage by bus")
    b = M.bus_summary(m)
    b = b[b.leakage > 0].sort_values("leakage", ascending=False)
    if b.empty:
        st.success("No fuel leakage flagged for the current filters.")
        return
    chart(px.treemap(b, path=["area", "bus_id"], values="leakage", title="Where the money is"))
    table(b, ["bus_id", "registration_no", "route_name", "alerts", "excess_value", "overcharge", "leakage",
              "fuel_cost"], key="bus_leakage")
