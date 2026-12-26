from html import escape

import streamlit as st

from core import anomaly_detection as AD
from core import assistant
from core import metrics as M
from ui.components import header, money, need, panel
from ui.theme import RISK_COLORS


def _highlight(report, k):
    flagged = int((report.risk_score >= AD.ALERT_SCORE).sum())
    value = money(k["excess_value"] + k["overcharge"])
    html = (f"<div class='promo'><small>Fleet check</small><div><b>This period,</b> {flagged} buses need a look, "
            f"with <b>{value}</b> in suspected fuel leakage.</div></div>")
    (st.session_state.get("promo_slot") or st).markdown(html, unsafe_allow_html=True)


def _activity(m):
    daily = {d: g.risk_score for d, g in m.fuel.groupby("date")}
    days = sorted(daily)[-7:]
    counts = [(int((daily[d] < 15).sum()), int(daily[d].between(15, AD.ALERT_SCORE - 1).sum()),
               int((daily[d] >= AD.ALERT_SCORE).sum())) for d in days]
    totals = [sum(c[i] for c in counts) for i in range(3)]
    biggest = max(sum(c) for c in counts)
    peak = max(range(len(days)), key=lambda i: counts[i][2])
    names, colours = ("Clear fills", "Watch", "Alerts"), ("#C9C0FF", "#FFC845", "#EF476F")
    columns = ""
    for i, (day, c) in enumerate(zip(days, counts)):
        heights = [max(8, round(130 * c[0] / biggest)), 16 if c[1] else 6, 16 + c[2] if c[2] else 6]
        segs = "".join(f"<div class='seg s{n}' style='height:{heights[n]}px'></div>" for n in (0, 1, 2))
        tip = "".join(f"<div><span><i style='background:{colours[n]}'></i>{names[n]}</span><b>{c[n]}</b></div>"
                      for n in (0, 1, 2))
        columns += (f"<div class='day{' on' if i == peak else ''}'><div class='n'>{day:%d %b}</div>{segs}"
                    f"<div class='tip'><span>{day:%d %b %Y}</span>{tip}</div></div>")
    rows = "".join(f"<div class='row'><span><i style='background:{colours[n]}'></i>{names[n]}</span>"
                   f"<b>{totals[n]:,}</b></div>" for n in (0, 1, 2))
    left, right = st.columns([1, 1.9], gap="medium")
    left.markdown(f"<div class='legendcard'><div class='t'>Fuel activity</div><div class='d'>Fills on the last "
                  f"{len(days)} fuelling days</div>{rows}</div>", unsafe_allow_html=True)
    right.markdown(f"<div class='days'>{columns}</div>", unsafe_allow_html=True)


def _metric(key, title, note, share, colour, labels, values, page):
    filled = round(share * 44)
    ticks = "".join(f"<i style='background:{colour}'></i>" if i < filled else "<i></i>" for i in range(44))
    with panel(key):
        st.markdown(
            f"<div class='metric'><div class='t'>{title}</div><div class='d'>{escape(note)}</div>"
            f"<div class='v'>{share:.2%}</div><div class='lr'><span>{labels[0]}</span><span>{labels[1]}</span></div>"
            f"<div class='ticks'>{ticks}</div><div class='lr'><span>{values[0]:,}</span><span>{values[1]:,}</span>"
            f"</div></div>", unsafe_allow_html=True)
        if "pages" in st.session_state:
            st.page_link(st.session_state.pages[page], label="Open details", icon=":material/arrow_outward:")


def _ask(question, m, report):
    st.session_state.chat += [("user", question), ("assistant", assistant.answer(question, m, report))]


def _assistant(m, report):
    with panel("assistant"):
        st.subheader("Fleet assistant")
        chat = st.session_state.setdefault("chat", [])
        box = st.container(height=330, border=False)
        with box.chat_message("assistant"):
            st.write("Ask me about a bus, losses or zones. I answer from your workbook.")
        for role, text in chat[-8:]:
            box.chat_message(role).markdown(text)
        with st.container(horizontal=True):
            for label in ("Top buses", "Losses", "Zones"):
                st.button(label, key=f"chip_{label}", on_click=_ask, args=(label, m, report))
        question = st.chat_input("Type a question, e.g. BUS044", key="ask")
        if question:
            _ask(question, m, report)
            st.rerun()
        st.caption("Rule-based answers, not a language model.")


def _fleet_board(report, buses):
    """Every bus as one tile, grouped by zone, worst first."""
    area = dict(zip(buses.bus_id, buses.area))
    counts = report.risk_level.value_counts()
    legend = "".join(f"<span><i style='background:{RISK_COLORS[k]}'></i>{k} {counts.get(k, 0)}</span>"
                     for k in AD.RISK_ORDER)
    rows = ""
    for zone, group in report.groupby(report.bus_id.map(area)):
        tiles = "".join(
            f"<span class='tile' style='background:{RISK_COLORS[r.risk_level]}' role='img' "
            f"aria-label='{escape(r.bus_id)} {r.risk_level}' title='{escape(r.bus_id)}: {r.risk_level}, score "
            f"{r.risk_score}&#10;{escape(r.anomaly_types or 'No suspicious evidence')}'></span>"
            for r in group.itertuples())
        rows += f"<div class='zone'><div class='name'>{escape(str(zone))}</div><div class='tiles'>{tiles}</div></div>"
    st.markdown(f"<div class='legend'>{legend}</div>{rows}", unsafe_allow_html=True)


def render(m):
    header("All Fleet Data", "Fuel, routes and risk across the school bus fleet.")
    need(m.fuel, "fuel records")
    k = M.kpis(m)
    report = AD.bus_risk_report(m.fuel, m.trips, m.buses, m.sensor_events, m.settings)
    _highlight(report, k)

    main, side = st.columns([2.35, 1], gap="medium")
    with main:
        with panel("activity"):
            _activity(m)
        a, b, c = st.columns(3, gap="medium")
        alerts = int((m.fuel.risk_score >= AD.ALERT_SCORE).sum())
        flagged = int((report.risk_score >= AD.ALERT_SCORE).sum())
        off = int(m.trips.route_alert.sum())
        with a:
            _metric("clean", "Fuel fills", f"{money(k['spend'])} spent", 1 - M.safe_div(alerts, len(m.fuel)),
                    "#3CCB7F", ("Cleared", "To review"), (len(m.fuel) - alerts, alerts), "theft")
        with b:
            _metric("flagged", "Buses flagged", "High or critical", M.safe_div(flagged, len(report)),
                    "#FF8A3D", ("Flagged", "Not flagged"), (flagged, len(report) - flagged), "vehicles")
        with c:
            _metric("routes", "Trips on route", f"{k['kmpl']:.2f} km/L fleet mileage",
                    1 - M.safe_div(off, len(m.trips)), "#3CCB7F", ("On route", "Deviated"),
                    (len(m.trips) - off, off), "gps")
    with side:
        _assistant(m, report)
    with panel("board"):
        st.subheader("Fleet risk board")
        _fleet_board(report, m.buses)
        st.caption("Hover a square to see the bus and its signals. A score is a lead to check, not a finding.")
