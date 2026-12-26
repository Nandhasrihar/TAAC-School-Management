"""ASGI entry point for Vercel (and any ASGI server): uvicorn asgi:app"""
from pathlib import Path

import streamlit as st

app = st.App(Path(__file__).with_name("app.py"))
