"""Design tokens, global CSS and the Plotly template. Change colours here only."""
import base64
from functools import lru_cache
from pathlib import Path

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

INK = "#1F1836"
ACCENT = "#7B68EE"
COLORS = [ACCENT, "#54C3F1", "#FFC845", "#3CCB7F", "#FF8A3D", "#C9C0FF"]
RISK_COLORS = {"Critical": "#EF476F", "High": "#FF8A3D", "Watch": "#FFC845", "Clear": "#DDE3ED"}
FONTS = Path(__file__).parent / "assets" / "fonts"


@lru_cache(maxsize=1)
def _font_faces():
    faces = []
    for subset, urange in (("latin", "U+0000-00FF,U+2013-2014,U+2018-201D,U+2022,U+2026,U+2212"),
                           ("latin-ext", "U+0100-02AF,U+1E00-1EFF,U+20A0-20C0")):
        for weight in (400, 500, 600, 700):
            data = base64.b64encode((FONTS / f"inter-{subset}-{weight}-normal.woff2").read_bytes()).decode()
            faces.append(f"@font-face{{font-family:'InterT';font-weight:{weight};font-display:swap;"
                         f"src:url(data:font/woff2;base64,{data}) format('woff2');unicode-range:{urange};}}")
    return "".join(faces)


CSS = """
:root{--ink:#1F1836;--text:#1F1836;--muted:#7C8298;--line:#E8ECF3;--bg:#F2F5F9;--accent:#7B68EE;}
.stApp{background:var(--bg);color:var(--ink);}
.stApp [data-testid="stMarkdownContainer"] :is(div,p,b,small,h1,h3,li){font-family:'InterT',system-ui,sans-serif;}
.stApp .pill,.stApp .tripcard span,.stApp .vehicle span,.stApp .legendcard span,.stApp .metric span,.stApp .tip span{font-family:'InterT',system-ui,sans-serif;}
.brand,.tripcard,.vehicle,.metric,.legendcard,.days,.promo{margin-bottom:1rem;}
.stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp button, .stApp h1, .stApp h2, .stApp h3, .stApp h4
 {font-family:'InterT',system-ui,sans-serif;}
header[data-testid="stHeader"]{background:transparent;height:0;}
.block-container{padding:1.2rem 2rem 4rem;max-width:1480px;}
h1{font-size:3rem!important;font-weight:700!important;letter-spacing:-.035em;padding:0!important;line-height:1.1!important;}
h3{font-size:1.02rem!important;font-weight:600!important;padding:0 0 .4rem!important;}
.st-key-topbar{align-items:center;margin-bottom:6px;}
.brand{display:flex;align-items:center;gap:10px;line-height:1;font-size:1.35rem;font-weight:700;margin-right:22px;}
.brand img{width:28px;height:28px;}
.st-key-topbar a[data-testid="stPageLink-NavLink"]{border-radius:12px;padding:.5rem .85rem;margin:0;}
.st-key-topbar a p{font-size:.9rem;font-weight:500;color:var(--ink);white-space:nowrap;}
.pagehead .sub{color:var(--muted);margin-top:8px;max-width:58ch;}
.pagehead{margin:14px 0 6px;}
.st-key-toolbar{justify-content:flex-end;align-self:flex-end;margin-top:14px;}
.stButton button,.stDownloadButton button,[data-testid="stPopover"] button{border-radius:12px;border-color:var(--line);
 background:#fff;color:var(--ink);}
.stButton button[kind="primary"],.stDownloadButton button[kind="primary"]{background:var(--ink);color:#fff;border-color:var(--ink);}
.stButton button[kind="primary"] p{color:#fff;}
button:focus-visible,a:focus-visible{outline:2px solid var(--accent)!important;}
div[class*="st-key-panel"],div[class*="st-key-card"],.ledger{background:#fff;border:1px solid var(--line)!important;
 border-radius:20px;box-shadow:0 6px 24px rgba(72,84,128,.05);}
.promo{border-radius:22px;padding:20px 24px;margin-top:10px;min-height:128px;
 background:radial-gradient(120% 140% at 100% 0%,#AEE3FF 0%,#D5CDFF 38%,#FFFFFF 78%);border:1px solid var(--line);}
.promo small{font-weight:600;font-size:.85rem;display:block;margin-bottom:12px;}
.promo div{font-size:1.15rem;line-height:1.5;color:#454058;} .promo b{color:var(--ink);}
.ledger{display:flex;flex-wrap:wrap;overflow:hidden;margin:6px 0;}
.stat{flex:1 1 170px;padding:18px 22px;box-shadow:1px 0 0 var(--line),0 1px 0 var(--line);}
.stat .l{color:var(--muted);font-size:.83rem;}
.stat .v{font-size:1.8rem;font-weight:600;letter-spacing:-.025em;font-variant-numeric:tabular-nums;line-height:1.4;}
.stat .s{color:var(--muted);font-size:.78rem;}
.legendcard{border-radius:16px;padding:18px;min-height:236px;display:flex;flex-direction:column;
 background:radial-gradient(110% 90% at 100% 0%,#CFE9FF 0%,#EDE9FF 35%,#FFFFFF 75%);}
.legendcard .t{font-weight:600;} .legendcard .d{color:var(--muted);font-size:.82rem;margin:6px 0 auto;}
.legendcard .row{display:flex;justify-content:space-between;align-items:center;font-size:.85rem;margin-top:11px;}
.legendcard i,.tip i{display:inline-block;width:13px;height:13px;border-radius:4px;margin-right:9px;vertical-align:-2px;}
.days{display:flex;align-items:flex-end;gap:12px;height:236px;padding-top:4px;}
.day{flex:1;position:relative;display:flex;flex-direction:column;justify-content:flex-end;gap:4px;height:100%;}
.day .n{text-align:center;color:var(--muted);font-size:.78rem;margin-bottom:4px;}
.seg{border-radius:9px;background:#EEF1F7;transition:background .15s;}
.day.on .s0,.day:hover .s0{background:#C9C0FF;} .day.on .s1,.day:hover .s1{background:#FFC845;}
.day.on .s2,.day:hover .s2{background:#EF476F;}
.tip{display:none;position:absolute;top:0;left:55%;z-index:5;background:#fff;border-radius:12px;padding:10px 12px;
 width:168px;box-shadow:0 10px 30px rgba(31,24,54,.16);font-size:.76rem;}
.tip div{display:flex;justify-content:space-between;margin-top:6px;} .tip span{color:var(--muted);}
.day:nth-last-child(-n+3) .tip{left:auto;right:55%;}
.days:not(:hover) .day.on .tip,.day:hover .tip{display:block;}
.metric .t{font-weight:600;} .metric .d{color:var(--muted);font-size:.8rem;}
.metric .v{font-size:2.3rem;font-weight:600;letter-spacing:-.035em;margin:18px 0 14px;font-variant-numeric:tabular-nums;}
.metric .lr{display:flex;justify-content:space-between;color:var(--muted);font-size:.78rem;}
.ticks{display:flex;gap:3px;height:26px;margin:6px 0;} .ticks i{flex:1;border-radius:2px;background:#E3E7EF;}
.pill{display:inline-block;border-radius:99px;padding:2px 11px;font-size:.73rem;font-weight:600;}
.tripcard .h{display:flex;justify-content:space-between;font-weight:600;font-size:.88rem;border-bottom:1px solid var(--line);
 padding-bottom:9px;margin-bottom:10px;}
.tripcard .b{display:grid;grid-template-columns:46px 1fr 1fr;gap:12px;font-size:.84rem;}
.tripcard .b span{display:block;color:var(--muted);font-size:.74rem;}
.avatar{width:46px;height:46px;border-radius:12px;background:linear-gradient(135deg,#C9C0FF,#AEE3FF);display:grid;
 place-items:center;font-weight:700;}
.vehicle .h{display:flex;gap:10px;align-items:center;font-weight:600;font-size:.9rem;}
.vehicle img{width:100%;padding:14px 6px 8px;}
.vehicle .r{display:flex;justify-content:space-between;font-size:.82rem;padding:6px 0;}
.vehicle .r span{color:var(--muted);} .vehicle hr{border:0;border-top:1px dashed var(--line);margin:4px 0 6px;}
.zone{display:grid;grid-template-columns:104px 1fr;gap:12px;align-items:start;padding:9px 0;border-top:1px solid var(--line);}
.zone .name{font-size:.84rem;color:var(--muted);line-height:15px;}
.tiles{display:flex;flex-wrap:wrap;gap:4px;} .tile{width:15px;height:15px;border-radius:5px;}
.legend{display:flex;gap:18px;flex-wrap:wrap;color:var(--muted);font-size:.8rem;margin:2px 0 10px;}
.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;}
@media (max-width:640px){.block-container{padding:1rem .9rem 3rem;}h1{font-size:2.1rem!important;}
 .zone{grid-template-columns:1fr;gap:6px;}.days{gap:5px;}.tip{width:140px;}}
"""


def apply():
    template = go.layout.Template(pio.templates["plotly_white"])
    template.layout.update(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", colorway=COLORS,
        font=dict(family="InterT, system-ui, sans-serif", color="#7C8298", size=12),
        margin=dict(l=12, r=12, t=48, b=10),
        title=dict(font=dict(size=15, color=INK), x=0, xref="container", pad=dict(l=14)),
        legend=dict(orientation="h", y=-0.22, title_text=""),
        xaxis=dict(gridcolor="#EEF1F7", zerolinecolor="#E8ECF3"),
        yaxis=dict(gridcolor="#EEF1F7", zerolinecolor="#E8ECF3"))
    pio.templates["taac"] = template
    pio.templates.default = "taac"
    st.markdown(f"<style>{_font_faces()}{CSS}</style>", unsafe_allow_html=True)
