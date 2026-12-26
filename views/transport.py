import datetime as dt

import pandas as pd
import streamlit as st

from core import metrics as M
from core import ops
from core.model import apply_filters
from ui.components import header
from views.auth import require

IMAGES = ["jpg", "jpeg", "png"]
LABELS = {"branch": "Branch", "fc_due": "F.C. due", "oil_last": "Oil changed on", "oil_due": "Next oil change",
          "parking": "Parking after trip"}


def bus_editor(m, fields):
    info = ops.query("SELECT * FROM bus_info")
    df = m.buses[["bus_id", "registration_no"]].merge(info, on="bus_id", how="left")
    config = {f: st.column_config.DateColumn(LABELS[f], format="DD MMM YYYY") for f in fields}
    for f, source in (("branch", "branches"), ("parking", "parking")):
        if f in fields:
            config[f] = st.column_config.SelectboxColumn(LABELS[f], options=ops.query(f"SELECT name FROM {source}").name.tolist())
            df[f] = df[f].astype(object)
    for f in fields:
        if f not in ("branch", "parking"):
            df[f] = pd.to_datetime(df[f])
    with st.form(f"edit_{fields[0]}"):
        new = st.data_editor(df[["bus_id", "registration_no", *fields]], column_config=config, hide_index=True,
                             disabled=["bus_id", "registration_no"])
        if st.form_submit_button("Save changes", type="primary"):
            changed = 0
            for i, row in new.iterrows():
                before = df.loc[i, fields]
                values = {f: None if pd.isna(row[f]) else str(row[f])[:10] if f not in ("branch", "parking") else row[f]
                          for f in fields}
                if any(not (pd.isna(row[f]) and pd.isna(before[f])) and row[f] != before[f] for f in fields):
                    ops.upsert("bus_info", "bus_id", {"bus_id": row.bus_id, **values})
                    changed += 1
            st.success(f"Saved {changed} bus(es).")


def due_dates(m):
    info = ops.query("SELECT bus_id, fc_due, oil_due FROM bus_info")
    soon = str(dt.date.today() + dt.timedelta(days=30))
    for col, label in (("fc_due", "F.C."), ("oil_due", "Oil change")):
        due = info[info[col].fillna("9999") <= soon].sort_values(col)
        if len(due):
            st.warning(f"{label} overdue or due within 30 days: " + ", ".join(f"{r.bus_id} ({r[col]})" for _, r in due.iterrows()))
    bus_editor(m, ["fc_due", "oil_last", "oil_due"])


def repairs(m):
    with st.form("repair", clear_on_submit=True):
        bus = st.selectbox("Bus", m.buses.bus_id)
        item = st.selectbox("Part", ["Headlight", "Brake shoes", "Horn", "Tyre", "Wiper", "Battery", "Other"])
        note = st.text_input("What needs to be done")
        photo = st.file_uploader("Photo", type=IMAGES)
        if st.form_submit_button("Report", type="primary"):
            if photo:
                ops.run("INSERT INTO repairs(day,bus_id,item,note,photo) VALUES(?,?,?,?,?)",
                        (str(dt.date.today()), bus, item, note, photo.getvalue()))
                st.success("Reported.")
            else:
                st.error("Attach a photo.")
    for r in ops.query("SELECT * FROM repairs WHERE status='Open' ORDER BY id DESC").itertuples():
        with st.container(border=True):
            st.write(f"**{r.bus_id} · {r.item}** · {r.day} · {r.note}")
            st.image(r.photo, width=240)
            if st.button("Mark done", key=f"done{r.id}"):
                ops.run("UPDATE repairs SET status='Done' WHERE id=?", (r.id,))
                st.rerun()


def pick_dates(m):
    lo, hi = m.fuel.date.min().date(), m.fuel.date.max().date()
    dates = st.date_input("Select dates", (lo, max(hi, dt.date.today())), format="DD.MM.YYYY")
    if len(dates) != 2:
        st.stop()
    return dates


def fuel(m):
    with st.form("fill", clear_on_submit=True):
        bus = st.selectbox("Bus", m.buses.bus_id)
        day = st.date_input("Filled on", format="DD.MM.YYYY")
        litres = st.number_input("Litres", 0.0, 500.0)
        km = st.number_input("Km run since last fill", 0.0, 5000.0)
        if st.form_submit_button("Add fill") and litres:
            ops.run("INSERT INTO fills(day,bus_id,litres,km) VALUES(?,?,?,?)", (str(day), bus, litres, km))
            st.success("Saved.")
    start, end = pick_dates(m)
    book = m.fuel[m.fuel.date.between(pd.Timestamp(start), pd.Timestamp(end))]
    mine = ops.query("SELECT bus_id, litres, km FROM fills WHERE day BETWEEN ? AND ?", (str(start), str(end)))
    every = pd.concat([book[["bus_id", "litres_filled"]].rename(columns={"litres_filled": "litres"}), mine[["bus_id", "litres"]]]).astype({"litres": float})
    st.metric("Total litres", f"{every.litres.sum():,.1f}")
    st.dataframe(every.groupby("bus_id", as_index=False).litres.sum(), hide_index=True)
    st.subheader("Fuel saving vs consuming more")
    measured = book.dropna(subset=["kmpl"])[["bus_id", "km_since_fill", "litres_filled"]]
    measured.columns = ["bus_id", "km", "litres"]
    use = pd.concat([measured, mine[mine.km > 0]]).astype({"km": float, "litres": float}).groupby("bus_id")[["km", "litres"]].sum()
    use = use.join(m.buses.set_index("bus_id").expected_mileage_kmpl)
    use["km_per_litre"] = use.km / use.litres
    use["vs_spec_%"] = (use.km_per_litre / use.expected_mileage_kmpl - 1) * 100
    use["result"] = pd.cut(use["vs_spec_%"], [-float("inf"), -5, 5, float("inf")], labels=["Consuming more", "Normal", "Saving"])
    st.dataframe(use.sort_values("vs_spec_%", ascending=False).round(2))


def parking(m):
    with st.form("park", clear_on_submit=True):
        name = st.text_input("Parking area name").strip()
        address = st.text_input("Location")
        rent = st.number_input("Rent per month (₹)", 0.0, step=500.0)
        if st.form_submit_button("Add / update area") and name:
            ops.upsert("parking", "name", {"name": name, "address": address, "monthly_rent": rent})
    areas = ops.query("SELECT p.*, COUNT(b.bus_id) AS buses FROM parking p LEFT JOIN bus_info b ON b.parking=p.name GROUP BY p.name")
    st.metric("Total parking rent per month", f"₹{areas.monthly_rent.sum():,.0f}")
    st.dataframe(areas, hide_index=True)
    bus_editor(m, ["parking"])


def star_driver(m):
    months = sorted(m.trips.date.dt.to_period("M").unique(), reverse=True)
    month = st.selectbox("Month", months, format_func=lambda p: p.strftime("%B %Y"))
    d = M.driver_scorecard(apply_filters(m, start=month.start_time, end=month.end_time.normalize()))
    crashed = ops.query("SELECT driver_id FROM accidents WHERE day LIKE ?", (f"{month}%",)).driver_id
    d = d[(d.trips >= d.trips.median() / 2) & ~d.driver_id.isin(crashed)].sort_values(["score", "km"], ascending=False)
    if d.empty:
        st.info("No eligible driver this month.")
        return
    best = d.iloc[0]
    st.success(f"⭐ {best.driver_name}: score {best.score:.1f}, {int(best.trips)} trips, {best.km:,.0f} km")
    saved = ops.query("SELECT photo FROM drivers WHERE driver_id=?", (best.driver_id,))
    if len(saved) and saved.photo.iloc[0]:
        st.image(saved.photo.iloc[0], width=180)
    st.dataframe(d.head(5)[["driver_name", "score", "trips", "km"]], hide_index=True)
    st.caption("Based on idling, route deviation and fuel alerts. Drivers with a recorded accident that month are left out.")


def accidents(m):
    names = dict(zip(m.drivers.driver_id, m.drivers.driver_name))
    with st.form("accident", clear_on_submit=True):
        day = st.date_input("Date of accident", format="DD.MM.YYYY")
        bus = st.selectbox("Bus", m.buses.bus_id)
        driver = st.selectbox("Driver", list(names), format_func=names.get)
        damage = st.text_area("Damage to the vehicle")
        cost = st.number_input("Estimated cost (₹)", 0.0, step=500.0)
        photo = st.file_uploader("Photo of damage", type=IMAGES)
        if st.form_submit_button("Save accident", type="primary"):
            if photo and damage:
                ops.run("INSERT INTO accidents(day,bus_id,driver_id,damage,cost,photo) VALUES(?,?,?,?,?,?)",
                        (str(day), bus, driver, damage, cost, photo.getvalue()))
                st.success("Saved.")
            else:
                st.error("Add the damage details and a photo.")
    for r in ops.query("SELECT * FROM accidents ORDER BY day DESC").itertuples():
        with st.container(border=True):
            st.write(f"**{r.bus_id}** · {r.day} · {names.get(r.driver_id, r.driver_id)} · ₹{r.cost:,.0f}")
            st.write(r.damage)
            st.image(r.photo, width=240)


def profiles(m):
    names = dict(zip(m.drivers.driver_id, m.drivers.driver_name))
    names.update(ops.query("SELECT driver_id, name FROM drivers").values)
    new_id = f"NEW{len(names) + 1:03d}"
    who = st.selectbox("Driver", [*names, new_id], format_func=lambda i: f"{i} · {names.get(i, 'Add new driver')}")
    found = ops.query("SELECT * FROM drivers WHERE driver_id=?", (who,))
    old = found.iloc[0].to_dict() if len(found) else {}
    with st.form(f"profile_{who}"):
        values = {"driver_id": who, "name": st.text_input("Name", old.get("name") or names.get(who, ""))}
        for key, label in (("phone", "Phone"), ("licence_no", "Driving licence number")):
            values[key] = st.text_input(label, old.get(key) or "")
        saved = old.get("licence_expiry")
        expiry = st.date_input("Licence valid until", dt.date.fromisoformat(saved) if saved else None,
                               max_value=dt.date(2070, 1, 1), format="DD.MM.YYYY")
        values["licence_expiry"] = str(expiry) if expiry else None
        for key, label in (("aadhaar_no", "Aadhaar number"), ("holder", "Account holder"), ("bank", "Bank name"),
                           ("account_no", "Account number"), ("ifsc", "IFSC code")):
            values[key] = st.text_input(label, old.get(key) or "")
        files = {"photo": st.file_uploader("Driver photo", type=IMAGES),
                 "licence_file": st.file_uploader("Licence copy", type=IMAGES),
                 "aadhaar_file": st.file_uploader("Aadhaar copy", type=IMAGES)}
        if st.form_submit_button("Save profile", type="primary") and values["name"]:
            values.update({k: f.getvalue() for k, f in files.items() if f})
            ops.upsert("drivers", "driver_id", values)
            old.update(values)
            st.success("Saved.")
    for key, label in (("photo", "Photo"), ("licence_file", "Licence"), ("aadhaar_file", "Aadhaar")):
        if old.get(key):
            st.image(old[key], caption=label, width=240)


def render(m):
    header("Transport Manager", "Bus upkeep, fuel, parking, accidents and drivers.")
    require()
    pages = {"F.C. & oil": due_dates, "Repairs": repairs, "Fuel": fuel, "Parking": parking,
             "Star driver": star_driver, "Accidents": accidents, "Driver profiles": profiles}
    choice = st.radio("Section", list(pages), horizontal=True, label_visibility="collapsed")
    pages[choice](st.session_state.full_model)
