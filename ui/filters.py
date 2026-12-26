import streamlit as st

from core.config import Settings

KEYS = ["f_dates", "f_areas", "f_routes", "f_buses", "f_drivers"]


def _reset():
    for key in KEYS:
        st.session_state.pop(key, None)


def settings_panel(toolbar):
    d = Settings()
    with toolbar.popover("Thresholds", icon=":material/tune:"):
        return Settings(
            baseline_mode=st.radio("Bus baseline", ["retrospective", "historical"],
                                   help="Historical uses earlier fills only, like live monitoring."),
            drop_litres=st.slider("Sensor drop alert (L)", 3.0, 30.0, d.drop_litres, 1.0),
            excess_pct=st.slider("Excess fuel tolerance (%)", 5.0, 60.0, d.excess_pct, 1.0),
            excess_litres=st.slider("Minimum excess (litres)", 1.0, 30.0, d.excess_litres, 1.0),
            mismatch_litres=st.slider("Driver/provider gap (L)", 0.5, 10.0, d.mismatch_litres, 0.5),
            route_deviation_pct=st.slider("Route deviation (%)", 5.0, 60.0, d.route_deviation_pct, 1.0),
            idle_minutes=st.slider("Idle limit (min/trip)", 10.0, 60.0, d.idle_minutes, 1.0),
            idle_litres_per_hour=st.slider("Idle burn (L/hour, assumed)", 0.5, 4.0, d.idle_litres_per_hour, 0.1),
            contamination=st.slider("ML outlier share, fuel (%)", 0.5, 10.0, d.contamination * 100, 0.5) / 100,
        )


def filter_panel(model, toolbar):
    """Returns the arguments for apply_filters."""
    lo = min(model.fuel.date.min(), model.trips.date.min()).date()
    hi = max(model.fuel.date.max(), model.trips.date.max()).date()
    dates = toolbar.date_input("Date range", (lo, hi), min_value=lo, max_value=hi, key="f_dates",
                               label_visibility="collapsed", width=250, format="DD.MM.YYYY")
    start, end = dates if isinstance(dates, (list, tuple)) and len(dates) == 2 else (lo, hi)
    active = sum(bool(st.session_state.get(k)) for k in KEYS[1:])
    with toolbar.popover(f"Filters ({active})" if active else "All buses", icon=":material/filter_list:"):
        areas = st.multiselect("Zone", sorted(model.routes.area.unique()), key="f_areas")
        routes = st.multiselect("Route", sorted(model.routes.route_id), key="f_routes",
                                format_func=dict(zip(model.routes.route_id, model.routes.route_name)).get)
        buses = st.multiselect("Bus", sorted(model.buses.bus_id), key="f_buses")
        drivers = st.multiselect("Driver", sorted(model.drivers.driver_id), key="f_drivers",
                                 format_func=dict(zip(model.drivers.driver_id, model.drivers.driver_name)).get)
        st.button("Reset filters", on_click=_reset)
    return dict(start=start, end=end, areas=areas, routes=routes, buses=buses, drivers=drivers)
