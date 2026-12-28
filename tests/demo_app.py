"""Демонстраційний режим без ключа API: підмінні моделі й лексичні ембединги.

PYTHONPATH=. uv run streamlit run tests/demo_app.py
"""

import runpy
import tempfile
from pathlib import Path

import streamlit as st

from tests.fake_service import build_fake_service


@st.cache_resource
def demo_service():
    return build_fake_service(Path(tempfile.mkdtemp()))


st.session_state.setdefault("service", demo_service())
runpy.run_path(str(Path(__file__).resolve().parents[1] / "streamlit_app.py"))
st.sidebar.info(
    "Демонстраційний режим: моделі підмінні, тому контракт завжди однаковий."
)
