"""TAAC — run with: streamlit run app.py"""
import base64
import io
import logging
from pathlib import Path

import streamlit as st

from core.config import DEFAULT_DATASET
from core.loader import DataError, load_workbook
from core.model import apply_filters, build_model
from ui import theme
from ui.filters import filter_panel, settings_panel
from views import admin, anomaly, bus, data, drivers, executive, financial, fuel, gps, theft, transport, vehicles

LOGO = Path(__file__).parent / "ui" / "assets" / "logo.png"
st.set_page_config(page_title="TAAC", page_icon=str(LOGO.with_name("icon.png")), layout="wide")

PAGES = [  # nav label, module, url
    ("Dashboard", executive, "executive"), ("Tracking", gps, "gps"), ("Vehicles", vehicles, "vehicles"),
    ("Theft", theft, "theft"), ("Fuel", fuel, "fuel"), ("Bus case", bus, "bus"), ("Anomalies", anomaly, "anomaly"),
    ("Drivers", drivers, "drivers"), ("Losses", financial, "financial"), ("Data", data, "data"),
    ("Transport", transport, "transport"), ("Admin", admin, "admin")]


@st.cache_data(show_spinner="Loading workbook…")
def cached_load(source):
    return load_workbook(io.BytesIO(source))


@st.cache_data(show_spinner="Analysing fleet data…", max_entries=8)
def cached_model(source, settings):
    tables, issues = cached_load(source)
    return build_model(tables, settings), tables, issues


def top_bar(registry, current):
    mark = base64.b64encode(LOGO.read_bytes()).decode()
    with st.container(key="topbar", horizontal=True, gap="small"):
        st.markdown(f"<div class='brand'><img src='data:image/png;base64,{mark}' alt='TAAC'></div>",
                    unsafe_allow_html=True, width="content")
        for label, _, path in PAGES:
            with st.container(key=f"nav_{path}", width="content"):
                st.page_link(registry[path], label=label, width="content")
    active = next(path for label, _, path in PAGES if label == current)
    st.markdown(f"<style>.st-key-nav_{active} a{{background:#1F1836!important;}}"
                f".st-key-nav_{active} a p{{color:#fff!important;}}"
                f".brand img{{height:46px;width:auto;border-radius:6px;}}</style>", unsafe_allow_html=True)
    return active


def main():
    theme.apply()
    st.session_state["_charts"] = 0
    registry = {path: st.Page((lambda mod: lambda: mod.render(st.session_state.model))(mod), title=label,
                              url_path=path, default=path == "executive")
                for label, mod, path in PAGES}
    st.session_state.pages = registry
    nav = st.navigation(list(registry.values()), position="hidden")
    active = top_bar(registry, nav.title)

    # Title on the left, filters on the right. The dashboard also gets a highlight card between them.
    if active == "executive":
        title_col, promo_col, tool_col = st.columns([1.05, 1, 1.25], vertical_alignment="bottom")
        st.session_state.promo_slot = promo_col.empty()
    else:
        title_col, tool_col = st.columns([1.5, 1], vertical_alignment="bottom")
        st.session_state.pop("promo_slot", None)
    st.session_state.title_slot = title_col.empty()
    toolbar = tool_col.container(key="toolbar", horizontal=True, horizontal_alignment="right")

    upload = st.session_state.get("upload_bytes")
    try:
        source = upload or DEFAULT_DATASET.read_bytes()
        settings = settings_panel(toolbar)
        full, tables, issues = cached_model(source, settings)
    except (DataError, FileNotFoundError) as exc:
        logging.exception("Dataset load failed")
        st.error(f"Could not load the dataset. {exc}")
        if upload and st.button("Go back to the bundled dataset"):
            del st.session_state["upload_bytes"]
            st.rerun()
        new = st.file_uploader("Upload a TAAC workbook (.xlsx)", type="xlsx")
        if new:
            st.session_state.upload_bytes = new.getvalue()
            st.rerun()
        st.stop()

    st.session_state.full_model = full
    st.session_state.tables = tables
    st.session_state.issues = issues
    st.session_state.model = full if active in ("transport", "admin") else apply_filters(full, **filter_panel(full, toolbar))
    try:
        nav.run()
    except Exception as exc:  # keep the shell usable if one module fails
        logging.exception("Module failed")
        st.error(f"This module could not be displayed: {exc}")


main()
