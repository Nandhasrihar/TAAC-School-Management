from html import escape

import streamlit as st

from core.reports import clean, to_csv


# column name -> display config, shared by every table
_N = st.column_config.NumberColumn
COLUMNS = {
    "transaction_datetime": st.column_config.DatetimeColumn("Date / time", format="DD MMM YYYY, HH:mm"),
    "trip_start": st.column_config.DatetimeColumn("Start", format="DD MMM, HH:mm"),
    "first_detected": st.column_config.DatetimeColumn("First detected", format="DD MMM, HH:mm"),
    "latest_detected": st.column_config.DatetimeColumn("Latest detected", format="DD MMM, HH:mm"),
    "anomaly_types": "Anomaly types", "evidence": "Evidence", "recommended_steps": "Next steps",
    "data_quality_issues": "Data-quality issues", "dq_issues": "Data quality",
    "bus_id": "Bus", "driver_name": "Driver", "registration_no": "Registration", "station_name": "Station",
    "route_name": "Route", "litres_filled": _N("Litres", format="%.1f"), "needed_litres": _N("Expected L", format="%.1f"),
    "excess_litres": _N("Excess L", format="%.1f"), "excess_pct": _N("Excess %", format="%.0f%%"),
    "total_cost": _N("Cost (₹)", format="%.0f"), "fuel_cost": _N("Fuel cost (₹)", format="%.0f"),
    "price_per_litre": _N("₹/L", format="%.2f"), "overcharge": _N("Overcharge (₹)", format="%.0f"),
    "excess_value": _N("Excess value (₹)", format="%.0f"), "leakage": _N("Leakage (₹)", format="%.0f"),
    "risk_score": st.column_config.ProgressColumn("Risk", min_value=0, max_value=100, format="%d"),
    "max_risk": st.column_config.ProgressColumn("Max risk", min_value=0, max_value=100, format="%d"),
    "ml_score": st.column_config.ProgressColumn("Anomaly percentile", min_value=0, max_value=100, format="%.0f"),
    "score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.1f"),
    "actual_kmpl": _N("Actual km/L", format="%.2f"), "kmpl": _N("km/L", format="%.2f"),
    "expected_mileage_kmpl": _N("Spec km/L", format="%.2f"), "spec_gap_pct": _N("vs spec", format="%.0f%%"),
    "km_since_fill": _N("Km since fill", format="%.0f"), "amount": _N("Amount (₹)", format="%.0f"),
}


def header(title, subtitle):
    html = f"<div class='pagehead'><h1>{escape(title)}</h1><div class='sub'>{escape(subtitle)}</div></div>"
    slot = st.session_state.get("title_slot")
    (slot or st).markdown(html, unsafe_allow_html=True)


def money(value):
    if abs(value) >= 1e7:
        return f"₹{value / 1e7:.2f} Cr"
    if abs(value) >= 1e5:
        return f"₹{value / 1e5:.2f} L"
    return f"₹{value:,.0f}"


def kpis(cards):
    """cards: (label, value, note[, value colour])"""
    html = "".join(
        f"<div class='stat'><div class='l'>{escape(c[0])}</div>"
        f"<div class='v' style='color:{c[3] if len(c) > 3 else 'var(--text)'}'>{escape(str(c[1]))}</div>"
        f"<div class='s'>{escape(c[2])}</div></div>" for c in cards)
    st.markdown(f"<div class='ledger'>{html}</div>", unsafe_allow_html=True)


def panel(name):
    """Framed surface for a chart or block. `name` must be unique on the page."""
    return st.container(border=True, key=f"panel_{name}")


def chart(fig, key=None):
    count = st.session_state.get("_charts", 0) + 1
    st.session_state["_charts"] = count
    with panel(f"chart{count}"):
        st.plotly_chart(fig, key=key, theme=None, config={"displayModeBar": False})


def table(df, columns=None, key="table", search=True, download=True, height=None):
    """Searchable, sortable (click a header), downloadable table."""
    view = clean(df[columns] if columns else df)
    if search:
        query = st.text_input("Search", key=f"{key}_q", placeholder="Search any column…",
                              label_visibility="collapsed")
        if query:
            hit = view.astype(str).apply(lambda c: c.str.contains(query, case=False, regex=False)).any(axis=1)
            view = view[hit]
    if view.empty:
        st.info("No records match the current filters.")
        return
    st.dataframe(view, hide_index=True, column_config=COLUMNS, height=height or "auto")
    if download:
        st.download_button(f"Download {len(view):,} rows (CSV)", to_csv(view), f"{key}.csv", "text/csv", key=f"{key}_dl")


def need(df, what):
    """Stop the page with a clear message when filters leave nothing to show."""
    if df.empty:
        st.info(f"No {what} match the current filters. Widen the date range or clear a filter.")
        st.stop()
