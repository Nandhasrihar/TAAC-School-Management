from html import escape

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from ui.components import chart, header, kpis, need, panel, table
from ui.theme import COLORS


def _status(trip):
    if trip.route_alert:
        return "Route deviation", "#FFEBDD", "#A84A00"
    if trip.idle_alert:
        return "Excess idling", "#FFF3D1", "#7A5600"
    return "On route", "#E0F7EB", "#13703F"


def _select(trip_id):
    st.session_state.gps_sel = trip_id


def _trip_card(r):
    label, bg, fg = _status(r)
    initials = str(r.bus_id)[-3:]
    selected = st.session_state.gps_sel == r.trip_id
    with panel(f"trip_{r.trip_id}"):
        st.markdown(
            f"<div class='tripcard'><div class='h'><span>{escape(r.trip_id)}</span><span>{escape(r.bus_id)}</span></div>"
            f"<div class='b'><div class='avatar'>{escape(initials)}</div>"
            f"<div><span>Driver</span>{escape(str(r.driver_name))}<span>Trip time</span>{r.trip_start:%d %b, %H:%M}</div>"
            f"<div><span>Deviation</span>{r.distance_deviation_pct:.1f}%<span>Status</span>"
            f"<b class='pill' style='background:{bg};color:{fg}'>{label}</b></div></div></div>", unsafe_allow_html=True)
        st.button("Showing on map" if selected else "Show on map", key=f"map_{r.trip_id}", on_click=_select,
                  args=(r.trip_id,), type="primary" if selected else "secondary", width="stretch")


def _map(m, trip):
    pings = m.gps[m.gps.trip_id == trip.trip_id].sort_values("ping_time")
    offline = st.toggle("Offline view (no street map)", key="gps_offline")
    if pings.empty:
        st.info("No GPS pings for this trip.")
    else:
        text = [f"{p.ping_time:%H:%M} · {p.speed_kmph:.0f} km/h" for p in pings.itertuples()]
        style = dict(mode="lines+markers", marker=dict(size=15, color=COLORS[0]), line=dict(width=4),
                     text=text, hoverinfo="text")
        if offline:
            fig = go.Figure(go.Scatter(x=pings.longitude, y=pings.latitude, **style))
            fig.update_layout(height=520, xaxis_title="Longitude", yaxis_title="Latitude", yaxis_scaleanchor="x")
        else:
            fig = go.Figure(go.Scattermap(lat=pings.latitude, lon=pings.longitude, **style))
            fig.update_layout(height=520, margin=dict(l=0, r=0, t=0, b=0), map=dict(
                style="carto-voyager", zoom=12,
                center=dict(lat=pings.latitude.mean(), lon=pings.longitude.mean())))
        chart(fig)
    detail = (f"{trip.bus_id}, {trip.route_name}: planned {trip.planned_distance_km:.0f} km, actual "
              f"{trip.actual_distance_km:.1f} km ({trip.distance_deviation_pct:.1f}% deviation), "
              f"idle {trip.idle_minutes:.0f} min.")
    if trip.route_alert:
        st.error(detail + " Ask the driver for the reason and check traffic or diversion records.")
    elif trip.idle_alert:
        st.warning(detail + " Review engine-off practice at stops.")
    else:
        st.success(detail)


def render(m):
    header("Track Vehicles", "Trip distance, idling and location pings. Demo coordinates are not real roads.")
    need(m.trips, "trips")
    t = m.trips
    flagged = t[t.trip_flag != "Normal"]
    kpis([("Trips", f"{len(t):,}", f"{t.actual_distance_km.sum():,.0f} km"),
          ("Route deviations", f"{t.route_alert.sum():,}", f"Over {m.settings.route_deviation_pct:.0f}% of plan", "#D12B50"),
          ("Idle alerts", f"{t.idle_alert.sum():,}", f"Over {m.settings.idle_minutes:.0f} minutes", "#B97400"),
          ("Extra km", f"{t.extra_km.sum():,.0f}", "Beyond planned distance", "var(--text)")])

    listing, map_side = st.columns([1, 2], gap="medium")
    with listing:
        mode = st.segmented_control("Trips", ["Flagged", "All trips"], default="Flagged" if len(flagged) else "All trips",
                                    key="gps_mode", label_visibility="collapsed") or "All trips"
        query = st.text_input("Search trips", key="gps_q", placeholder="Search bus, driver or route",
                              label_visibility="collapsed")
        pool = (flagged if mode == "Flagged" else t).sort_values(["distance_deviation_pct", "trip_id"],
                                                                  ascending=[False, True])
        if query:
            text = pool.bus_id + " " + pool.driver_name.astype(str) + " " + pool.route_name.astype(str)
            pool = pool[text.str.contains(query, case=False, regex=False)]
        need(pool, "trips")
        shown = pool.head(3)
        if st.session_state.get("gps_sel") not in set(pool.trip_id):
            st.session_state.gps_sel = shown.trip_id.iloc[0]
        for r in shown.itertuples():
            _trip_card(r)
        st.caption(f"Top {len(shown)} of {len(pool):,} by route deviation. Search to find others.")
    trip = pool[pool.trip_id == st.session_state.gps_sel].iloc[0]
    with map_side:
        _map(m, trip)

    left, right = st.columns(2)
    with left:
        route = t.groupby("route_name", as_index=False).agg(deviation=("distance_deviation_pct", "mean"))
        chart(px.bar(route, x="route_name", y="deviation", title="Average deviation by route",
                     labels={"route_name": "", "deviation": "%"}))
    with right:
        idle = t.groupby(["date", "shift"], as_index=False).idle_minutes.mean()
        chart(px.line(idle, x="date", y="idle_minutes", color="shift", title="Average idle minutes per trip",
                      labels={"date": "", "idle_minutes": "Minutes"}))
    st.subheader("Flagged trips")
    table(flagged.sort_values("distance_deviation_pct", ascending=False),
          ["trip_id", "trip_start", "shift", "bus_id", "driver_name", "route_name", "planned_distance_km",
           "actual_distance_km", "distance_deviation_pct", "idle_minutes", "trip_flag"], key="trips")
