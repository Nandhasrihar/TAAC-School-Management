import base64
from html import escape

import streamlit as st

from core import anomaly_detection as AD
from ui.components import header, need, panel

PAGE_SIZE = 12
PILLS = {"Critical": ("#FFE3E9", "#B4123A"), "High": ("#FFEBDD", "#A84A00"), "Watch": ("#FFF3D1", "#7A5600"),
         "Clear": ("#E0F7EB", "#13703F")}
_BUS = """<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 240 100'>
<ellipse cx='122' cy='90' rx='108' ry='5' fill='#1F1836' opacity='.10'/>
<path d='M14 26q0-12 12-12h150q14 0 22 10l12 20 14 6q6 3 6 10v16q0 4-4 4H18q-4 0-4-4z' fill='#FFC845'/>
<g fill='#2E3150'><rect x='24' y='24' width='27' height='22' rx='4'/><rect x='56' y='24' width='27' height='22' rx='4'/>
<rect x='88' y='24' width='27' height='22' rx='4'/><rect x='120' y='24' width='27' height='22' rx='4'/>
<path d='M153 24h24q8 0 13 7l9 15h-46z'/></g>
<rect x='14' y='54' width='190' height='5' fill='#1F1836'/><rect x='218' y='60' width='10' height='7' rx='2' fill='#FFF6D6'/>
<g fill='#1F1836'><circle cx='56' cy='80' r='13'/><circle cx='180' cy='80' r='13'/></g>
<g fill='#C9CEDB'><circle cx='56' cy='80' r='5'/><circle cx='180' cy='80' r='5'/></g></svg>"""
BUS_IMAGE = "data:image/svg+xml;base64," + base64.b64encode(_BUS.encode()).decode()


def _card(r, info):
    bg, fg = PILLS[r.risk_level]
    rows = "".join(f"<div class='r'><span>{a}</span><b>{escape(str(b))}</b></div>" for a, b in (
        ("Bus number", r.registration_no), ("Model", info.make_model), ("Zone", info.area),
        ("Tank capacity", f"{info.tank_capacity_litres:.0f} L"), ("Risk score", f"{r.risk_score} / 100")))
    with panel(f"v_{r.bus_id}"):
        st.markdown(
            f"<div class='vehicle'><div class='h'>{escape(r.bus_id)}<span class='pill' style='background:{bg};"
            f"color:{fg}'>{r.risk_level}</span></div><img src='{BUS_IMAGE}' alt='School bus'><hr>{rows}</div>",
            unsafe_allow_html=True)
        if st.button("Investigate", key=f"inv_{r.bus_id}", width="stretch") and "pages" in st.session_state:
            st.session_state.inv_bus = r.bus_id
            st.switch_page(st.session_state.pages["bus"])


def render(m):
    header("Vehicles", "Every bus with its current risk status.")
    need(m.buses, "buses")
    report = AD.bus_risk_report(m.fuel, m.trips, m.buses, m.sensor_events, m.settings)
    a, b = st.columns([1, 2])
    status = a.selectbox("Status", ["All status"] + AD.RISK_ORDER, key="veh_status")
    query = b.text_input("Search", key="veh_q", placeholder="Bus ID or registration number")
    view = report if status == "All status" else report[report.risk_level == status]
    if query:
        view = view[view.bus_id.str.contains(query, case=False, regex=False)
                    | view.registration_no.astype(str).str.contains(query, case=False, regex=False)]
    need(view, "buses")
    pages = (len(view) - 1) // PAGE_SIZE + 1
    if st.session_state.get("veh_page", 1) > pages:
        st.session_state.veh_page = 1
    page = st.number_input(f"Page (of {pages})", 1, pages, key="veh_page", width=160)
    info = m.buses.set_index("bus_id")
    chunk = list(view.iloc[(page - 1) * PAGE_SIZE: page * PAGE_SIZE].itertuples())
    for start in range(0, len(chunk), 4):
        for column, r in zip(st.columns(4, gap="medium"), chunk[start:start + 4]):
            with column:
                _card(r, info.loc[r.bus_id])
