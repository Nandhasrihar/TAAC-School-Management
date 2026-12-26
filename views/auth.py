import hmac
import time

import streamlit as st

from core import ops


def _admin_password():
    try:
        return str(st.secrets.get("admin_password", ""))
    except FileNotFoundError:
        return ""


def require(admin=False):
    """Show the login box and stop the page until the right role is signed in."""
    role = st.session_state.get("role")
    if role == "admin" or (role == "manager" and not admin):
        if st.button(f"Log out ({st.session_state.user})"):
            del st.session_state["role"]
            st.rerun()
        return
    with st.form("login"):
        st.subheader("Admin login" if admin else "Transport manager login")
        user = st.text_input("Username").strip()
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Log in", type="primary"):
            secret = _admin_password()
            if user == "admin" and secret and hmac.compare_digest(password.encode(), secret.encode()):
                role = "admin"
            elif not admin and ops.check_manager(user, password):
                role = "manager"
            else:
                time.sleep(1)
                st.error("Wrong username or password.")
                st.stop()
            st.session_state.update(role=role, user=user)
            st.rerun()
    if not _admin_password():
        st.info("Admin login is off until `admin_password` is added to the app's Secrets.")
    st.stop()
