import streamlit as st

from core import ops
from ui.components import header
from views.auth import require
from views.transport import bus_editor


def render(m):
    header("Admin Panel", "Branches, transport manager logins and backup.")
    require(admin=True)
    branches, buses, logins, backup = st.tabs(["Branches", "Bus allotment", "Manager logins", "Backup"])
    with branches:
        with st.form("branch", clear_on_submit=True):
            name = st.text_input("Branch name").strip()
            address = st.text_input("Address")
            if st.form_submit_button("Add / update branch") and name:
                ops.upsert("branches", "name", {"name": name, "address": address})
        df = ops.query("SELECT * FROM branches")
        st.dataframe(df, hide_index=True)
        if len(df):
            old = st.selectbox("Remove branch", df.name, index=None)
            if old and st.button(f"Remove {old}"):
                ops.run("UPDATE bus_info SET branch=NULL WHERE branch=?", (old,))
                ops.run("DELETE FROM branches WHERE name=?", (old,))
                st.rerun()
    with buses:
        bus_editor(m, ["branch"])
    with logins:
        with st.form("manager", clear_on_submit=True):
            user = st.text_input("Manager username").strip()
            password = st.text_input("Password (8+ characters)", type="password")
            if st.form_submit_button("Create / reset login"):
                if user and user != "admin" and len(password) >= 8:
                    ops.save_manager(user, password)
                    st.success(f"Login saved for {user}.")
                else:
                    st.error("Use a username other than 'admin' and at least 8 characters.")
        names = ops.query("SELECT username FROM managers").username
        old = st.selectbox("Remove login", names, index=None)
        if old and st.button(f"Remove {old}"):
            ops.run("DELETE FROM managers WHERE username=?", (old,))
            st.rerun()
    with backup:
        st.warning("Streamlit Cloud erases saved records when the app restarts. Download a backup after data entry.")
        ops.query("SELECT 1")
        st.download_button("Download backup", ops.DB.read_bytes(), "taac_backup.db")
        up = st.file_uploader("Restore a backup", type="db")
        if up and st.button("Replace all records with this file"):
            if up.getvalue().startswith(b"SQLite format 3"):
                ops.DB.write_bytes(up.getvalue())
                st.success("Restored.")
            else:
                st.error("That is not a backup file.")
