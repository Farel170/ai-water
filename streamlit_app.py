"""WaterGuard AI — Versi Streamlit lengkap (paritas fitur index.html + Isolation Forest asli)."""

from __future__ import annotations

import copy
import csv
import html
import io
import json
import math
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

# Pastikan folder backend masuk ke sys.path agar "from config import ..." di model.py terbaca
BACKEND_DIR = Path(__file__).resolve().parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import ORDER, PARAMETERS, THRESHOLDS
from model import WaterGuardEngine

st.set_page_config(
    page_title="WaterGuard AI — Screening Kualitas Air Multivariat (SDG 6)",
    page_icon="💧",
    layout="wide",
    initial_sidebar_state="collapsed",
)

POINTS = [
    "Tandon Utama A",
    "Tandon Distribusi B",
    "Pompa Intake 1",
    "Reservoir Timur",
]

SHIFTS = ["Pagi", "Sore", "Malam"]

OPERATOR_ACTIONS = [
    "Operasi dilanjutkan",
    "Backwash & pantau ulang 15–30 menit",
    "Katup ditahan — verifikasi lapangan",
    "Eskalasi supervisor & uji lab",
]

ACTION_DISPLAY = {
    "Operasi dilanjutkan": "Operasi dilanjutkan (Katup Terbuka)",
    "Backwash & pantau ulang 15–30 menit": "Backwash & pantau ulang 15–30 menit",
    "Katup ditahan — verifikasi lapangan": "Katup ditahan — verifikasi lapangan",
    "Eskalasi supervisor & uji lab": "Eskalasi supervisor & uji lab",
}

NORMAL_VALUES = {
    "ph": 7.25,
    "turbidity": 1.2,
    "conductivity": 320,
    "do": 7.4,
    "temperature": 26.5,
}

SCENARIOS = [
    {
        "id": "normal",
        "name": "Normal Ideal",
        "desc": "Lima parameter dalam rentang aman & korelasi fisik wajar.",
        "values": NORMAL_VALUES,
    },
    {
        "id": "subtle",
        "name": "Anomali Multivariat Halus",
        "desc": "Tiap angka masih lolos ambang tunggal, tetapi pola gabungannya janggal (menguji keunggulan AI).",
        "values": {
            "ph": 6.68,
            "turbidity": 3.9,
            "conductivity": 635,
            "do": 5.35,
            "temperature": 30.6,
        },
    },
    {
        "id": "critical_turb",
        "name": "Anomali Kritis (Keruh + DO Rendah)",
        "desc": "Kekeruhan melonjak tajam disertai oksigen terlarut anjlok.",
        "values": {
            "ph": 7.2,
            "turbidity": 12.5,
            "conductivity": 480,
            "do": 3.1,
            "temperature": 28.4,
        },
    },
    {
        "id": "critical_chem",
        "name": "Anomali Kimia (Asam + Salinitas)",
        "desc": "pH asam, zat terlarut tinggi, dan suhu meningkat.",
        "values": {
            "ph": 5.6,
            "turbidity": 6.8,
            "conductivity": 1180,
            "do": 4.2,
            "temperature": 34.5,
        },
    },
    {
        "id": "guardrail",
        "name": "Uji Guardrail (Input Mustahil)",
        "desc": "pH = 18.0 di luar batas fisik 0–14 untuk menguji blokir validasi.",
        "values": {
            "ph": 18.0,
            "turbidity": 1.2,
            "conductivity": 320,
            "do": 7.4,
            "temperature": 26.5,
        },
    },
    {
        "id": "stuck",
        "name": "Simulasi Sensor Stuck (3× Identik)",
        "desc": "Mengirim pembacaan identik 3× berturut-turut untuk memicu peringatan sensor datar.",
        "values": NORMAL_VALUES,
    },
]

SLIDER_META = {
    "ph": (0.0, 14.0, 0.01),
    "turbidity": (0.0, 30.0, 0.1),
    "conductivity": (0.0, 1600.0, 1.0),
    "do": (0.0, 16.0, 0.01),
    "temperature": (10.0, 45.0, 0.1),
}

PARAM_UI = {
    "ph": {"color": "#2596ff", "icon": "💧"},
    "turbidity": {"color": "#f59e0b", "icon": "🌊"},
    "conductivity": {"color": "#8b5cf6", "icon": "⚡"},
    "do": {"color": "#10b981", "icon": "🫧"},
    "temperature": {"color": "#f43f5e", "icon": "🌡️"},
}

VALVE_LABELS = {
    "open": "TERBUKA",
    "monitor": "PANTAU",
    "locked": "DITAHAN",
}

WIB = timezone(timedelta(hours=7))


def _fmt_num(val: float) -> str:
    if float(val).is_integer():
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _now_wib_str() -> str:
    return datetime.now(WIB).strftime("%d/%m %H:%M:%S")


def _now_iso_wib() -> str:
    return datetime.now(WIB).isoformat(timespec="seconds")


@st.cache_resource
def load_base_engine() -> WaterGuardEngine:
    return WaterGuardEngine()


def get_engine() -> WaterGuardEngine:
    if "engine" not in st.session_state:
        base = load_base_engine()
        eng = copy.copy(base)
        eng.history = {}
        st.session_state["engine"] = eng
    return st.session_state["engine"]


def init_state() -> None:
    st.session_state.setdefault("dark_mode", False)
    st.session_state.setdefault("audio_on", True)
    st.session_state.setdefault("active_view", "monitor")
    st.session_state.setdefault("active_subtab", "simulator")
    st.session_state.setdefault("operator_name", "Budi Santoso")
    st.session_state.setdefault("point", POINTS[0])
    st.session_state.setdefault("shift", SHIFTS[0])
    st.session_state.setdefault("engine_mode", "ai")
    st.session_state.setdefault("session_logs", [])
    st.session_state.setdefault("prev_score", 0.0)
    st.session_state.setdefault("prev_temp", 26.5)
    st.session_state.setdefault("operator_action", OPERATOR_ACTIONS[0])
    st.session_state.setdefault("operator_note", "")
    st.session_state.setdefault("last_status_for_action", None)
    st.session_state.setdefault("sim_preview", None)
    st.session_state.setdefault("csv_batch_result", None)
    st.session_state.setdefault("iot_last_response", None)
    st.session_state.setdefault("pending_toast", None)
    st.session_state.setdefault("pending_chime", None)

    for key, val in NORMAL_VALUES.items():
        st.session_state.setdefault(f"txt_{key}", _fmt_num(float(val)))
        st.session_state.setdefault(f"slider_{key}", float(val))


def set_view(view_name: str) -> None:
    st.session_state["active_view"] = view_name


def set_subtab(subtab_name: str) -> None:
    st.session_state["active_subtab"] = subtab_name


def toggle_theme() -> None:
    st.session_state["dark_mode"] = not st.session_state["dark_mode"]


def toggle_audio() -> None:
    st.session_state["audio_on"] = not st.session_state["audio_on"]


def toggle_engine_mode() -> None:
    st.session_state["engine_mode"] = (
        "rule_based" if st.session_state["engine_mode"] == "ai" else "ai"
    )


def on_slider_change(key: str) -> None:
    st.session_state[f"txt_{key}"] = _fmt_num(st.session_state[f"slider_{key}"])


def on_text_change(key: str) -> None:
    raw = str(st.session_state[f"txt_{key}"]).strip()
    try:
        num = float(raw)
        if math.isfinite(num):
            smin, smax, _ = SLIDER_META[key]
            if smin <= num <= smax:
                st.session_state[f"slider_{key}"] = float(num)
    except ValueError:
        pass


def apply_values(values: dict[str, float | int]) -> None:
    for key, val in values.items():
        fval = float(val)
        st.session_state[f"txt_{key}"] = _fmt_num(fval)
        smin, smax, _ = SLIDER_META[key]
        st.session_state[f"slider_{key}"] = _clamp(fval, smin, smax)


def reset_normal() -> None:
    apply_values(NORMAL_VALUES)
    st.session_state["pending_toast"] = ("Parameter dikembalikan ke nilai normal ideal.", "↺")


def run_explicit_check() -> None:
    eng = get_engine()
    payload = {key: st.session_state[f"txt_{key}"] for key in ORDER}
    point = st.session_state["point"]
    mode = st.session_state["engine_mode"]
    res = eng.screen(payload, point=point, mode=mode, record_history=True)
    if not res["ok"]:
        st.session_state["pending_toast"] = ("Input ditolak guardrail validasi fisik!", "🛑")
        st.session_state["pending_chime"] = "error"
    elif res["sensor_stuck"]:
        st.session_state["pending_toast"] = (
            f"Terdeteksi sensor stuck di {point}!",
            "⚠️",
        )
        st.session_state["pending_chime"] = "warn"
    elif res["status"] == "PERLU CEK (KRITIS)":
        st.session_state["pending_toast"] = ("Anomali KRITIS terdeteksi — ikuti SOP!", "🚨")
        st.session_state["pending_chime"] = "error"
    elif res["status"] == "PERLU CEK (SEDANG)":
        st.session_state["pending_toast"] = ("Anomali SEDANG terdeteksi — pantau ulang.", "⚠️")
        st.session_state["pending_chime"] = "warn"
    else:
        st.session_state["pending_toast"] = ("Screening selesai: kualitas air NORMAL.", "✅")
        st.session_state["pending_chime"] = "ok"


def save_operator_log(result: dict[str, Any]) -> None:
    if not result["ok"]:
        st.session_state["pending_toast"] = (
            "Tidak dapat menyimpan log: input ditolak guardrail.",
            "🛑",
        )
        return

    action = st.session_state["operator_action"]
    note = str(st.session_state["operator_note"]).strip()
    valve_held = (
        result["sop"]["valve_state"] == "locked"
        or "ditahan" in action.lower()
    )
    entry = {
        "timestamp": _now_wib_str(),
        "operator": st.session_state["operator_name"],
        "point": st.session_state["point"],
        "shift": st.session_state["shift"],
        "engine": "AI (IF)" if result["engine_mode"] == "ai" else "Rule-Based",
        "status": result["status"],
        "score": float(result["score"]),
        "sensor_stuck": bool(result["sensor_stuck"]),
        "triggers": result["trigger_summary"],
        "action": action,
        "note": note,
        "valve_held": valve_held,
        "readings": dict(result["readings"]),
    }
    st.session_state["session_logs"].insert(0, entry)
    st.session_state["session_logs"] = st.session_state["session_logs"][:200]
    st.session_state["operator_note"] = ""
    st.session_state["pending_toast"] = (
        f"Log operator tersimpan untuk {entry['point']}.",
        "✓",
    )
    st.session_state["pending_chime"] = "ok"


def clear_logs() -> None:
    st.session_state["session_logs"] = []
    st.session_state["pending_toast"] = ("Riwayat log sesi telah dibersihkan.", "🗑️")


def reset_stuck_buffer() -> None:
    eng = get_engine()
    pt = st.session_state["point"]
    eng.reset_history(pt)
    st.session_state["pending_toast"] = (f"Buffer riwayat sensor untuk {pt} direset.", "🔄")


def run_scenario_callback(scenario: dict[str, Any]) -> None:
    eng = get_engine()
    point = st.session_state["point"]
    mode = st.session_state["engine_mode"]
    apply_values(scenario["values"])

    if scenario["id"] == "stuck":
        eng.reset_history(point)
        res = None
        for _ in range(3):
            res = eng.screen(scenario["values"], point=point, mode=mode, record_history=True)
    else:
        res = eng.screen(scenario["values"], point=point, mode=mode, record_history=False)

    st.session_state["sim_preview"] = {
        "scenario": scenario["name"],
        "note": scenario["desc"],
        "result": res,
    }
    st.session_state["pending_toast"] = (f"Skenario dimuat: {scenario['name']}", "🎮")


def param_badge(key: str, raw_str: str) -> tuple[str, str, str]:
    meta = PARAMETERS[key]
    s = str(raw_str).strip()
    if s == "":
        return "Kosong", "#fee2e2", "#b91c1c"
    try:
        num = float(s)
    except ValueError:
        return "Invalid", "#fee2e2", "#b91c1c"
    if not math.isfinite(num) or num < meta["physical_min"] or num > meta["physical_max"]:
        return "Ditolak", "#fee2e2", "#b91c1c"
    if num < meta["safe_min"]:
        return "Rendah", "#fef3c7", "#b45309"
    if num > meta["safe_max"]:
        return "Tinggi", "#fee2e2", "#b91c1c"
    return "Wajar", "#dcfce7", "#15803d"


def build_logs_csv(logs: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Waktu",
            "Operator",
            "Titik",
            "Shift",
            "Mesin",
            "Status",
            "Skor",
            "Sensor_Stuck",
            "Pemicu_Utama",
            "Tindakan_Operator",
            "Catatan_Lapangan",
            "pH",
            "Turbidity",
            "Conductivity",
            "DO",
            "Temperature",
        ]
    )
    for item in logs:
        rd = item["readings"]
        writer.writerow(
            [
                item["timestamp"],
                item["operator"],
                item["point"],
                item["shift"],
                item["engine"],
                item["status"],
                f"{item['score']:.2f}",
                "Ya" if item["sensor_stuck"] else "Tidak",
                item["triggers"],
                item["action"],
                item["note"],
                rd.get("ph", ""),
                rd.get("turbidity", ""),
                rd.get("conductivity", ""),
                rd.get("do", ""),
                rd.get("temperature", ""),
            ]
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def build_sample_csv() -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["timestamp", "point", "ph", "turbidity", "conductivity", "do", "temperature"])
    writer.writerows(
        [
            ["08:00", "Tandon Utama A", "7.25", "1.2", "320", "7.4", "26.5"],
            ["08:15", "Tandon Utama A", "6.68", "3.9", "635", "5.35", "30.6"],
            ["08:30", "Pompa Intake 1", "7.20", "12.5", "480", "3.1", "28.4"],
            ["08:45", "Tandon Distribusi B", "5.60", "6.8", "1180", "4.2", "34.5"],
            ["09:00", "Reservoir Timur", "18.5", "1.5", "310", "7.1", "26.8"],
            ["09:15", "Tandon Utama A", "7.30", "", "340", "7.0", "27.0"],
        ]
    )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def build_batch_result_csv(rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Baris", "Timestamp", "Titik", "Status", "Skor", "Stuck", "Pemicu / Pesan"])
    for r in rows:
        writer.writerow(
            [
                r["Baris"],
                r["Timestamp"],
                r["Titik"],
                r["Status"],
                r["Skor"],
                r["Stuck"],
                r["Pemicu / Pesan"],
            ]
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def current_iot_payload() -> dict[str, Any]:
    readings: dict[str, Any] = {}
    for key in ORDER:
        raw = str(st.session_state[f"txt_{key}"]).strip()
        try:
            num = float(raw)
            readings[key] = round(num, 4) if math.isfinite(num) else raw
        except ValueError:
            readings[key] = raw
    return {
        "device_id": "ESP32-WG-01",
        "timestamp": _now_iso_wib(),
        "point": st.session_state["point"],
        "operator": st.session_state["operator_name"],
        "shift": st.session_state["shift"],
        "readings": readings,
    }


@st.dialog("Pengaturan Shift & Titik")
def open_shift_dialog() -> None:
    st.caption("Identitas ini dicatat otomatis pada setiap log verifikasi.")
    new_op = st.text_input(
        "Nama Operator",
        value=st.session_state["operator_name"],
        placeholder="Contoh: Budi Santoso",
    )
    cur_pt = st.session_state["point"]
    pt_idx = POINTS.index(cur_pt) if cur_pt in POINTS else 0
    new_pt = st.selectbox("Titik Pemantauan", POINTS, index=pt_idx)

    cur_shift = st.session_state["shift"]
    sh_idx = SHIFTS.index(cur_shift) if cur_shift in SHIFTS else 0
    new_shift = st.radio("Shift Kerja", SHIFTS, index=sh_idx, horizontal=True)

    if st.button("Simpan Perubahan", type="primary"):
        st.session_state["operator_name"] = new_op.strip() or "Budi Santoso"
        st.session_state["point"] = new_pt
        st.session_state["shift"] = new_shift
        st.session_state["pending_toast"] = ("Identitas shift & titik berhasil diperbarui.", "✅")
        st.rerun()


def inject_css(dark: bool) -> None:
    if dark:
        bg_page = "linear-gradient(135deg, #0b1120 0%, #0f172a 55%, #111827 100%)"
        card_bg = "#1e293b"
        soft_bg = "#0f172a"
        text_main = "#f1f5f9"
        text_muted = "#94a3b8"
        border_soft = "#334155"
        pill_bg = "#1e293b"
        input_bg = "#0f172a"
        shadow = "0 6px 20px rgba(0, 0, 0, 0.34)"
    else:
        bg_page = "linear-gradient(135deg, #eaf5ff 0%, #f4f8ff 50%, #eef2ff 100%)"
        card_bg = "#ffffff"
        soft_bg = "#f8fafc"
        text_main = "#0f172a"
        text_muted = "#64748b"
        border_soft = "#e2e8f0"
        pill_bg = "rgba(255, 255, 255, 0.92)"
        input_bg = "#ffffff"
        shadow = "0 6px 20px rgba(15, 23, 42, 0.06)"

    css = """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Nunito:wght@600;700;800;900&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

      html, body, .stApp {
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif !important;
      }
      .stApp {
        background: __BG_PAGE__ !important;
        color: __TEXT_MAIN__ !important;
      }
      header[data-testid="stHeader"] {
        background: transparent !important;
      }
      .block-container {
        padding-top: 0.9rem !important;
        padding-bottom: 2.2rem !important;
        max-width: 1300px !important;
      }
      .stApp p, .stApp label, .stApp h1, .stApp h2, .stApp h3, .stApp h4 {
        color: __TEXT_MAIN__;
      }
      .stApp h1, .stApp h2, .stApp h3, .stApp h4 {
        font-family: 'Nunito', 'Plus Jakarta Sans', sans-serif !important;
      }
      .stApp [data-testid="stCaptionContainer"] p {
        color: __TEXT_MUTED__ !important;
      }
      code, pre {
        font-family: 'JetBrains Mono', monospace !important;
      }

      /* Header WaterGuard */
      .wg-topbar {
        display: flex;
        align-items: center;
        gap: 11px;
        padding: 2px 0;
      }
      .wg-logo {
        width: 44px;
        height: 44px;
        border-radius: 13px;
        background: linear-gradient(135deg, #0ea5e9, #2563eb);
        display: flex;
        align-items: center;
        justify-content: center;
        color: #ffffff;
        font-size: 22px;
        box-shadow: 0 6px 16px rgba(14, 165, 233, 0.30);
        flex-shrink: 0;
      }
      .wg-brand-title {
        font-family: 'Nunito', sans-serif;
        font-size: 1.22rem;
        font-weight: 900;
        color: __TEXT_MAIN__;
        line-height: 1.1;
      }
      .wg-accent { color: #0284c7; }
      .wg-brand-sub {
        font-size: 0.76rem;
        color: __TEXT_MUTED__;
        font-weight: 600;
      }

      /* Navigasi tengah header & sub-tab alat */
      .st-key-nav_bar [data-testid="stHorizontalBlock"] {
        background: __PILL_BG__;
        border: 1px solid __BORDER_SOFT__;
        border-radius: 999px;
        padding: 5px 6px;
        box-shadow: __SHADOW__;
        gap: 6px !important;
      }
      .st-key-nav_bar button {
        border-radius: 999px !important;
        width: 100% !important;
        font-weight: 700 !important;
        font-size: 0.84rem !important;
        padding: 6px 10px !important;
        white-space: nowrap !important;
        border: none !important;
      }
      .st-key-nav_bar button[kind="secondary"] {
        background: transparent !important;
        color: __TEXT_MUTED__ !important;
        box-shadow: none !important;
      }
      .st-key-nav_bar button[kind="primary"] {
        background: linear-gradient(135deg, #e0f2fe, #dbeafe) !important;
        color: #0369a1 !important;
        box-shadow: 0 2px 6px rgba(14, 165, 233, 0.18) !important;
      }

      .st-key-subtab_bar [data-testid="stHorizontalBlock"] {
        background: __SOFT_BG__;
        border: 1px solid __BORDER_SOFT__;
        border-radius: 14px;
        padding: 5px;
        gap: 6px !important;
        margin-bottom: 14px;
      }
      .st-key-subtab_bar button {
        border-radius: 10px !important;
        width: 100% !important;
        font-weight: 700 !important;
        font-size: 0.84rem !important;
        border: none !important;
      }
      .st-key-subtab_bar button[kind="secondary"] {
        background: transparent !important;
        color: __TEXT_MUTED__ !important;
      }
      .st-key-subtab_bar button[kind="primary"] {
        background: linear-gradient(135deg, #0ea5e9, #2563eb) !important;
        color: #ffffff !important;
      }

      /* Indikator status API / Engine */
      .wg-status-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 6px 11px;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 800;
        white-space: nowrap;
        margin-top: 4px;
      }
      .wg-pill-ai {
        background: rgba(16, 185, 129, 0.13);
        color: #059669;
        border: 1px solid rgba(16, 185, 129, 0.3);
      }
      .wg-pill-rb {
        background: rgba(245, 158, 11, 0.14);
        color: #d97706;
        border: 1px solid rgba(245, 158, 11, 0.32);
      }
      .wg-dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        display: inline-block;
        animation: wgPulseDot 1.8s infinite;
      }
      @keyframes wgPulseDot {
        0% { transform: scale(0.95); opacity: 0.85; }
        50% { transform: scale(1.2); opacity: 1; }
        100% { transform: scale(0.95); opacity: 0.85; }
      }

      /* Context chip */
      .st-key-ctx_bar button {
        background: __PILL_BG__ !important;
        color: __TEXT_MAIN__ !important;
        border: 1px solid __BORDER_SOFT__ !important;
        border-radius: 999px !important;
        font-size: 0.80rem !important;
        font-weight: 600 !important;
        padding: 5px 16px !important;
        box-shadow: 0 2px 8px rgba(15, 23, 42, 0.05) !important;
      }
      .st-key-ctx_bar button:hover {
        border-color: #38bdf8 !important;
      }

      /* Kartu panel besar */
      [class*="st-key-panel_"] {
        background: __CARD_BG__ !important;
        border: 1px solid __BORDER_SOFT__ !important;
        border-radius: 20px !important;
        padding: 18px 20px !important;
        box-shadow: __SHADOW__ !important;
      }

      /* Kartu tiap parameter dengan aksen garis kiri */
      [class*="st-key-card_"] {
        background: __SOFT_BG__ !important;
        border: 1px solid __BORDER_SOFT__ !important;
        border-left: 5px solid #2596ff !important;
        border-radius: 14px !important;
        padding: 11px 14px 8px 14px !important;
        margin-bottom: 10px !important;
        transition: transform 0.16s ease, box-shadow 0.16s ease !important;
      }
      [class*="st-key-card_"]:hover {
        transform: translateY(-2px);
        box-shadow: 0 8px 18px rgba(15, 23, 42, 0.08) !important;
      }
      .st-key-card_ph { border-left-color: #2596ff !important; }
      .st-key-card_turbidity { border-left-color: #f59e0b !important; }
      .st-key-card_conductivity { border-left-color: #8b5cf6 !important; }
      .st-key-card_do { border-left-color: #10b981 !important; }
      .st-key-card_temperature { border-left-color: #f43f5e !important; }

      .st-key-card_ph div[data-baseweb="slider"] div[role="slider"] { background: #2596ff !important; }
      .st-key-card_turbidity div[data-baseweb="slider"] div[role="slider"] { background: #f59e0b !important; }
      .st-key-card_conductivity div[data-baseweb="slider"] div[role="slider"] { background: #8b5cf6 !important; }
      .st-key-card_do div[data-baseweb="slider"] div[role="slider"] { background: #10b981 !important; }
      .st-key-card_temperature div[data-baseweb="slider"] div[role="slider"] { background: #f43f5e !important; }

      .wg-card-head {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 4px;
      }
      .wg-card-title {
        font-size: 0.94rem;
        font-weight: 800;
        color: __TEXT_MAIN__;
      }
      .wg-card-desc {
        font-size: 0.79rem;
        color: __TEXT_MUTED__;
        font-weight: 500;
        margin-left: 5px;
      }
      .wg-badge {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.71rem;
        font-weight: 800;
      }
      .wg-range-row {
        display: flex;
        justify-content: space-between;
        font-size: 0.72rem;
        color: __TEXT_MUTED__;
        margin-top: -6px;
        font-family: 'JetBrains Mono', monospace;
      }

      /* Banner guardrail & status */
      .wg-guardrail {
        background: #fef2f2;
        border: 1px solid #fecaca;
        color: #991b1b;
        border-radius: 12px;
        padding: 10px 13px;
        font-size: 0.82rem;
        margin-bottom: 12px;
      }
      .wg-status-banner {
        display: flex;
        align-items: center;
        gap: 14px;
        padding: 14px 16px;
        border-radius: 14px;
        margin-bottom: 12px;
        border: 1px solid transparent;
      }
      .wg-banner-icon {
        width: 40px;
        height: 40px;
        border-radius: 12px;
        display: flex;
        align-items: center;
        justify-content: center;
        color: #fff;
        font-size: 20px;
        font-weight: 800;
        flex-shrink: 0;
      }
      .wg-banner-title {
        font-family: 'Nunito', sans-serif;
        font-size: 1.05rem;
        font-weight: 900;
        line-height: 1.2;
      }
      .wg-stuck-chip {
        display: inline-block;
        background: #f59e0b;
        color: #ffffff;
        font-size: 0.68rem;
        font-weight: 800;
        padding: 2px 8px;
        border-radius: 999px;
        margin-left: 6px;
        vertical-align: middle;
      }
      .wg-banner-desc {
        font-size: 0.83rem;
        opacity: 0.92;
        margin-top: 2px;
      }
      .wg-engine-pill {
        display: inline-block;
        padding: 4px 12px;
        border-radius: 999px;
        font-size: 0.73rem;
        font-weight: 700;
        background: __SOFT_BG__;
        color: __TEXT_MAIN__;
        border: 1px solid __BORDER_SOFT__;
      }

      /* Kotak SOP & Konfirmasi Operator */
      .wg-sop-box {
        background: __SOFT_BG__;
        border: 1px solid __BORDER_SOFT__;
        border-radius: 14px;
        padding: 13px 16px;
        margin: 6px 0 10px 0;
      }
      .wg-sop-title {
        font-family: 'Nunito', sans-serif;
        font-size: 0.95rem;
        font-weight: 800;
        color: __TEXT_MAIN__;
        margin-bottom: 5px;
      }
      .wg-sop-list {
        margin: 0;
        padding-left: 18px;
        font-size: 0.84rem;
        color: __TEXT_MAIN__;
        line-height: 1.55;
      }
      .st-key-hitl_box {
        background: __SOFT_BG__ !important;
        border: 1px solid __BORDER_SOFT__ !important;
        border-left: 4px solid #10b981 !important;
        border-radius: 14px !important;
        padding: 13px 15px !important;
        margin-top: 8px !important;
      }
      .wg-hitl-head {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 6px;
      }
      .wg-hitl-tag {
        background: rgba(16, 185, 129, 0.14);
        color: #059669;
        font-size: 0.70rem;
        font-weight: 800;
        padding: 2px 9px;
        border-radius: 999px;
      }
      .wg-disclaimer {
        font-size: 0.76rem;
        color: __TEXT_MUTED__;
        text-align: center;
        margin-top: 10px;
        padding: 6px 8px;
        border-radius: 10px;
        background: __SOFT_BG__;
      }

      /* Tombol aksi 3D */
      .st-key-wrap_check button {
        width: 100% !important;
        background: linear-gradient(135deg, #0ea5e9, #2563eb) !important;
        color: #ffffff !important;
        border: none !important;
        border-bottom: 4px solid #1d4ed8 !important;
        border-radius: 14px !important;
        font-weight: 800 !important;
        padding: 11px 16px !important;
      }
      .st-key-wrap_confirm button {
        width: 100% !important;
        background: linear-gradient(135deg, #10b981, #059669) !important;
        color: #ffffff !important;
        border: none !important;
        border-bottom: 4px solid #047857 !important;
        border-radius: 14px !important;
        font-weight: 800 !important;
        padding: 10px 16px !important;
      }

      /* KPI Cards */
      .wg-kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 12px;
        margin: 12px 0 14px 0;
      }
      .wg-kpi-card {
        background: __SOFT_BG__;
        border: 1px solid __BORDER_SOFT__;
        border-top: 4px solid #3b82f6;
        border-radius: 14px;
        padding: 12px 14px;
      }
      .wg-kpi-card span {
        font-size: 0.75rem;
        color: __TEXT_MUTED__;
        font-weight: 700;
        display: block;
      }
      .wg-kpi-card strong {
        font-family: 'JetBrains Mono', monospace;
        font-size: 1.55rem;
        color: __TEXT_MAIN__;
        font-weight: 800;
      }
      .kpi-green { border-top-color: #10b981; }
      .kpi-amber { border-top-color: #f59e0b; }
      .kpi-red { border-top-color: #ef4444; }

      /* Kartu Pipeline 4 Langkah */
      .wg-pipe-grid {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 12px;
        margin-bottom: 18px;
      }
      .wg-pipe-step {
        background: __SOFT_BG__;
        border: 1px solid __BORDER_SOFT__;
        border-top: 4px solid #0ea5e9;
        border-radius: 14px;
        padding: 14px;
      }
      .wg-pipe-step.s2 { border-top-color: #8b5cf6; }
      .wg-pipe-step.s3 { border-top-color: #10b981; }
      .wg-pipe-step.s4 { border-top-color: #f59e0b; }
      .wg-step-num {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.76rem;
        font-weight: 800;
        color: #0284c7;
      }
      .wg-pipe-step h4 {
        margin: 4px 0 6px 0;
        font-size: 0.92rem;
        font-weight: 800;
      }
      .wg-pipe-step p {
        margin: 0;
        font-size: 0.79rem;
        color: __TEXT_MUTED__;
        line-height: 1.45;
      }

      /* Simulator cards & IoT endpoint */
      .st-key-sim_preview_card {
        background: __SOFT_BG__ !important;
        border: 1px solid __BORDER_SOFT__ !important;
        border-radius: 16px !important;
        padding: 16px !important;
        margin-bottom: 12px !important;
      }
      .wg-ai-chip {
        display: inline-block;
        background: linear-gradient(135deg, #6366f1, #8b5cf6);
        color: #ffffff;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.71rem;
        font-weight: 800;
      }
      .wg-iot-box {
        display: flex;
        align-items: center;
        gap: 10px;
        background: __SOFT_BG__;
        border: 1px solid __BORDER_SOFT__;
        border-radius: 12px;
        padding: 10px 14px;
        margin-bottom: 10px;
        overflow-x: auto;
      }
      .wg-http-badge {
        background: #0284c7;
        color: #ffffff;
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.72rem;
        font-weight: 800;
        padding: 3px 9px;
        border-radius: 8px;
      }

      /* Inputs & buttons umum */
      .stTextInput input {
        background: __INPUT_BG__ !important;
        color: __TEXT_MAIN__ !important;
        border: 1px solid __BORDER_SOFT__ !important;
        border-radius: 10px !important;
        font-weight: 700 !important;
      }
      .stSelectbox div[data-baseweb="select"] > div {
        background: __INPUT_BG__ !important;
        color: __TEXT_MAIN__ !important;
        border-color: __BORDER_SOFT__ !important;
        border-radius: 10px !important;
      }
      .stDataFrame { width: 100% !important; }
      .stButton button, .stDownloadButton button {
        border-radius: 11px !important;
        font-weight: 700 !important;
      }

      @media (max-width: 900px) {
        .wg-kpi-grid { grid-template-columns: repeat(2, 1fr); }
        .wg-pipe-grid { grid-template-columns: repeat(2, 1fr); }
      }
    </style>
    """
    repl = {
        "__BG_PAGE__": bg_page,
        "__CARD_BG__": card_bg,
        "__SOFT_BG__": soft_bg,
        "__TEXT_MAIN__": text_main,
        "__TEXT_MUTED__": text_muted,
        "__BORDER_SOFT__": border_soft,
        "__PILL_BG__": pill_bg,
        "__INPUT_BG__": input_bg,
        "__SHADOW__": shadow,
    }
    for token, val in repl.items():
        css = css.replace(token, val)
    st.markdown(css, unsafe_allow_html=True)


def build_visual_html(
    result: dict[str, Any],
    prev_score: float,
    prev_temp: float,
    dark: bool,
    chime: str | None = None,
) -> str:
    score = float(result["score"])
    status = result["status"]
    cleaned = result["readings"]
    temp = float(cleaned["temperature"])
    turb = float(cleaned["turbidity"])
    valve_state = result["sop"]["valve_state"]
    point_label = html.escape(str(result["point"]))
    trigger_summary = html.escape(str(result["trigger_summary"]))

    if dark:
        card_bg = "#0f172a"
        border_col = "#334155"
        text_main = "#f1f5f9"
        text_muted = "#94a3b8"
        track_bg = "#334155"
        tank_stroke = "#94a3b8"
        lid_fill = "#334155"
        pipe_fill = "#475569"
    else:
        card_bg = "#f8fafc"
        border_col = "#e2e8f0"
        text_main = "#0f172a"
        text_muted = "#64748b"
        track_bg = "#e2e8f0"
        tank_stroke = "#334155"
        lid_fill = "#cbd5e1"
        pipe_fill = "#cbd5e1"

    if status == "NORMAL":
        score_color = "#10b981"
        risk_text = "Risiko Rendah"
        water_top = "#38bdf8"
        water_bot = "#0284c7"
        wave_back = "#7dd3fc"
    elif status == "PERLU CEK (SEDANG)":
        score_color = "#f59e0b"
        risk_text = "Risiko Sedang"
        water_top = "#fbbf24"
        water_bot = "#d97706"
        wave_back = "#fde68a"
    else:
        score_color = "#ef4444"
        risk_text = "Risiko Tinggi"
        water_top = "#f87171"
        water_bot = "#dc2626"
        wave_back = "#fca5a5"

    if valve_state == "open":
        valve_color = "#10b981"
        valve_angle = "0"
        flow_color = "#0ea5e9"
        flow_dur = "0.95s"
        flow_display = "inline"
        lock_bar = "none"
        valve_pulse = ""
    elif valve_state == "monitor":
        valve_color = "#f59e0b"
        valve_angle = "-45"
        flow_color = "#f59e0b"
        flow_dur = "2.2s"
        flow_display = "inline"
        lock_bar = "none"
        valve_pulse = "wgPulseValve"
    else:
        valve_color = "#ef4444"
        valve_angle = "-90"
        flow_color = "#ef4444"
        flow_dur = "0s"
        flow_display = "none"
        lock_bar = "inline"
        valve_pulse = "wgPulseValve"

    prev_angle = -90.0 + _clamp(prev_score, 0.0, 1.0) * 180.0
    target_angle = -90.0 + _clamp(score, 0.0, 1.0) * 180.0

    def _merc(t_val: float) -> tuple[float, float]:
        ratio = _clamp((t_val - 10.0) / 35.0, 0.0, 1.0)
        h = 14.0 + ratio * 64.0
        y = 104.0 - h
        return y, h

    prev_merc_y, prev_merc_h = _merc(prev_temp)
    merc_y, merc_h = _merc(temp)
    if temp > 32.0:
        merc_color = "#e11d48"
    elif temp < 20.0:
        merc_color = "#0ea5e9"
    else:
        merc_color = "#f43f5e"

    speck_count = min(14, max(0, int(round((turb - 1.5) * 1.4))))
    speck_parts = []
    for i in range(speck_count):
        cx = 76 + ((i * 19 + 7) % 74)
        cy = 68 + ((i * 13 + 5) % 44)
        r = 1.6 + (i % 3) * 0.7
        dur = 2.6 + (i % 4) * 0.7
        dx = 4 if i % 2 == 0 else -4
        speck_parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r:.1f}" fill="#78350f" opacity="0.48">'
            f'<animateTransform attributeName="transform" type="translate" '
            f'values="0,0; {dx},-4; 0,0" dur="{dur:.1f}s" repeatCount="indefinite"/>'
            f"</circle>"
        )
    specks_svg = "".join(speck_parts)

    rows = []
    for item in result["attribution"]:
        color = PARAM_UI[item["key"]]["color"]
        lbl = html.escape(item["label"])
        pct = _clamp(float(item["contribution_pct"]), 0.0, 100.0)
        arrow = html.escape(item["arrow"])
        rows.append(
            f'<div class="wg-bar-row">'
            f'  <span class="wg-bar-lbl">{lbl}</span>'
            f'  <div class="wg-bar-track">'
            f'    <div class="wg-bar-fill" data-pct="{pct:.1f}" style="width:0%; background:{color};"></div>'
            f'  </div>'
            f'  <span class="wg-bar-pct">{pct:.1f}% {arrow}</span>'
            f"</div>"
        )
    attr_rows = "".join(rows)
    valve_label = VALVE_LABELS.get(valve_state, valve_state.upper())
    chime_js = json.dumps(chime) if chime else "null"

    template = """
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        * { box-sizing: border-box; font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
        html, body { margin: 0; padding: 0; background: transparent; color: __TEXT_MAIN__; overflow: hidden; }
        .wg-grid { display: grid; grid-template-columns: 1fr 1.08fr; gap: 12px; }
        .wg-box {
          background: __CARD_BG__;
          border: 1px solid __BORDER__;
          border-radius: 14px;
          padding: 10px 12px;
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          min-height: 196px;
        }
        .wg-score-num {
          font-family: 'JetBrains Mono', ui-monospace, monospace;
          font-size: 1.55rem;
          font-weight: 800;
          color: __SCORE_COLOR__;
          line-height: 1;
          margin-top: -4px;
        }
        .wg-caption {
          font-size: 0.72rem;
          font-weight: 700;
          color: __TEXT_MUTED__;
          margin-top: 6px;
          text-align: center;
        }
        .wg-wave-front { animation: wgWave 2.8s linear infinite; }
        .wg-wave-back { animation: wgWave 4.2s linear infinite reverse; }
        @keyframes wgWave {
          from { transform: translateX(0px); }
          to { transform: translateX(-90px); }
        }
        .wg-bubble { animation: wgRise 3.2s ease-in infinite; }
        .wg-b2 { animation-delay: 1.0s; animation-duration: 2.7s; }
        .wg-b3 { animation-delay: 1.9s; animation-duration: 3.5s; }
        @keyframes wgRise {
          0% { transform: translateY(0px); opacity: 0.0; }
          20% { opacity: 0.75; }
          100% { transform: translateY(-46px); opacity: 0.0; }
        }
        .wg-flow { stroke-dasharray: 8 8; animation: wgFlow __FLOW_DUR__ linear infinite; }
        @keyframes wgFlow { from { stroke-dashoffset: 16; } to { stroke-dashoffset: 0; } }
        .wg-valve-ring { transform-origin: 206px 84px; animation: __VALVE_PULSE__ 1.4s ease-out infinite; }
        @keyframes wgPulseValve {
          0% { transform: scale(1); opacity: 0.65; }
          100% { transform: scale(1.65); opacity: 0; }
        }
        #wg-needle {
          transform-origin: 120px 108px;
          transform: rotate(__PREV_ANGLE__deg);
          transition: transform 0.85s cubic-bezier(0.34, 1.56, 0.64, 1);
        }
        .wg-attr-box {
          margin-top: 12px;
          background: __CARD_BG__;
          border: 1px solid __BORDER__;
          border-radius: 14px;
          padding: 12px 14px;
        }
        .wg-attr-head {
          display: flex;
          justify-content: space-between;
          align-items: center;
          gap: 8px;
          margin-bottom: 10px;
          font-size: 0.85rem;
          font-weight: 800;
        }
        .wg-attr-sub { font-size: 0.74rem; font-weight: 600; color: __TEXT_MUTED__; text-align: right; }
        .wg-bar-row {
          display: grid;
          grid-template-columns: 94px 1fr 64px;
          align-items: center;
          gap: 10px;
          margin-bottom: 8px;
        }
        .wg-bar-row:last-child { margin-bottom: 0; }
        .wg-bar-lbl { font-size: 0.79rem; font-weight: 700; color: __TEXT_MAIN__; }
        .wg-bar-track { height: 10px; background: __TRACK_BG__; border-radius: 999px; overflow: hidden; }
        .wg-bar-fill { height: 100%; border-radius: 999px; transition: width 0.75s cubic-bezier(0.22, 1, 0.36, 1); }
        .wg-bar-pct {
          font-family: 'JetBrains Mono', ui-monospace, monospace;
          font-size: 0.76rem;
          font-weight: 700;
          color: __TEXT_MAIN__;
          text-align: right;
        }
      </style>
    </head>
    <body>
      <div class="wg-grid">
        <div class="wg-box">
          <svg viewBox="0 0 240 128" style="width:100%; max-width:240px; height:auto;">
            <path d="M 44 108 A 76 76 0 0 1 196 108" fill="none" stroke="__TRACK_BG__" stroke-width="18" stroke-linecap="round"/>
            <path d="M 44 108 A 76 76 0 0 1 106.9 33.1" fill="none" stroke="#10b981" stroke-width="16" stroke-linecap="butt"/>
            <path d="M 109.3 32.8 A 76 76 0 0 1 163.7 45.8" fill="none" stroke="#f59e0b" stroke-width="16" stroke-linecap="butt"/>
            <path d="M 165.6 47.2 A 76 76 0 0 1 196 108" fill="none" stroke="#ef4444" stroke-width="16" stroke-linecap="butt"/>
            <g id="wg-needle">
              <line x1="120" y1="108" x2="120" y2="44" stroke="__TEXT_MAIN__" stroke-width="4.5" stroke-linecap="round"/>
              <circle cx="120" cy="108" r="8" fill="__TEXT_MAIN__"/>
              <circle cx="120" cy="108" r="3.5" fill="__CARD_BG__"/>
            </g>
          </svg>
          <div id="wg-score-num" class="wg-score-num">__SCORE_STR__</div>
          <div class="wg-caption">SKOR ANOMALI • __RISK_TEXT__</div>
        </div>

        <div class="wg-box">
          <svg viewBox="0 0 256 142" style="width:100%; max-width:268px; height:auto;">
            <defs>
              <linearGradient id="waterGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="__WATER_TOP__"/>
                <stop offset="100%" stop-color="__WATER_BOT__"/>
              </linearGradient>
              <clipPath id="tankClip">
                <rect x="69" y="37" width="90" height="82" rx="9"/>
              </clipPath>
            </defs>
            <rect x="22" y="18" width="12" height="88" rx="6" fill="__TRACK_BG__" stroke="__TANK_STROKE__" stroke-width="2"/>
            <line x1="36" y1="32" x2="41" y2="32" stroke="__TEXT_MUTED__" stroke-width="1.5"/>
            <line x1="36" y1="54" x2="41" y2="54" stroke="__TEXT_MUTED__" stroke-width="1.5"/>
            <line x1="36" y1="76" x2="41" y2="76" stroke="__TEXT_MUTED__" stroke-width="1.5"/>
            <rect id="wg-mercury" x="25" y="__PREV_MERC_Y__" width="6" height="__PREV_MERC_H__" rx="3" fill="__MERC_COLOR__"/>
            <circle cx="28" cy="110" r="10.5" fill="__MERC_COLOR__" stroke="__TANK_STROKE__" stroke-width="2"/>
            <text x="28" y="135" text-anchor="middle" font-size="10" font-weight="700" fill="__TEXT_MUTED__">__TEMP_STR__°C</text>

            <rect x="160" y="76" width="84" height="16" rx="4" fill="__PIPE_FILL__" stroke="__TANK_STROKE__" stroke-width="2"/>
            <line x1="164" y1="84" x2="240" y2="84" stroke="__FLOW_COLOR__" stroke-width="4" stroke-linecap="round" class="wg-flow" style="display:__FLOW_DISPLAY__;"/>
            <rect x="203" y="74" width="6" height="20" fill="#dc2626" rx="1" style="display:__LOCK_BAR__;"/>

            <g clip-path="url(#tankClip)">
              <rect x="69" y="37" width="90" height="82" fill="__TRACK_BG__" opacity="0.45"/>
              <path class="wg-wave-back" d="M 69 57 Q 91.5 50, 114 57 T 159 57 T 204 57 T 249 57 T 294 57 T 339 57 L 339 125 L 69 125 Z" fill="__WAVE_BACK__" opacity="0.72"/>
              <path class="wg-wave-front" d="M 69 61 Q 91.5 67, 114 61 T 159 61 T 204 61 T 249 61 T 294 61 T 339 61 L 339 125 L 69 125 Z" fill="url(#waterGrad)"/>
              <circle class="wg-bubble" cx="92" cy="112" r="2.8" fill="#ffffff"/>
              <circle class="wg-bubble wg-b2" cx="122" cy="114" r="3.4" fill="#ffffff"/>
              <circle class="wg-bubble wg-b3" cx="144" cy="110" r="2.2" fill="#ffffff"/>
              __SPECKS_SVG__
            </g>
            <rect x="66" y="34" width="96" height="88" rx="12" fill="none" stroke="__TANK_STROKE__" stroke-width="3"/>
            <rect x="60" y="25" width="108" height="12" rx="6" fill="__LID_FILL__" stroke="__TANK_STROKE__" stroke-width="2.5"/>

            <circle class="wg-valve-ring" cx="206" cy="84" r="15" fill="none" stroke="__VALVE_COLOR__" stroke-width="3"/>
            <circle cx="206" cy="84" r="14" fill="__VALVE_COLOR__" stroke="__TANK_STROKE__" stroke-width="2.5"/>
            <g style="transform-origin: 206px 84px; transform: rotate(__VALVE_ANGLE__deg); transition: transform 0.6s ease;">
              <rect x="192" y="81" width="28" height="6" rx="3" fill="#ffffff"/>
            </g>
            <line x1="206" y1="69" x2="206" y2="56" stroke="__TANK_STROKE__" stroke-width="3.5" stroke-linecap="round"/>
            <rect x="193" y="51" width="26" height="7" rx="3.5" fill="__VALVE_COLOR__" stroke="__TANK_STROKE__" stroke-width="2"/>
          </svg>
          <div class="wg-caption">Katup: <span style="color:__VALVE_COLOR__;">__VALVE_LABEL__</span> • __POINT_LABEL__</div>
        </div>
      </div>

      <div class="wg-attr-box">
        <div class="wg-attr-head">
          <span>Parameter Pemicu Utama</span>
          <span class="wg-attr-sub">__TRIGGER_SUMMARY__</span>
        </div>
        __ATTR_ROWS__
      </div>

      <script>
        (function () {
          const needle = document.getElementById("wg-needle");
          const merc = document.getElementById("wg-mercury");
          const scoreEl = document.getElementById("wg-score-num");
          const targetAngle = __TARGET_ANGLE__;
          const prevMercY = __PREV_MERC_Y__;
          const prevMercH = __PREV_MERC_H__;
          const targetMercY = __MERC_Y__;
          const targetMercH = __MERC_H__;
          const prevScore = __PREV_SCORE__;
          const targetScore = __TARGET_SCORE__;

          requestAnimationFrame(() => {
            setTimeout(() => {
              if (needle) needle.style.transform = "rotate(" + targetAngle + "deg)";
              document.querySelectorAll(".wg-bar-fill").forEach((el) => {
                el.style.width = el.dataset.pct + "%";
              });
            }, 40);
          });

          const start = performance.now();
          const dur = 680;
          function tick(now) {
            const t = Math.min(1, (now - start) / dur);
            const ease = 1 - Math.pow(1 - t, 3);
            if (merc) {
              merc.setAttribute("y", (prevMercY + (targetMercY - prevMercY) * ease).toFixed(1));
              merc.setAttribute("height", (prevMercH + (targetMercH - prevMercH) * ease).toFixed(1));
            }
            if (scoreEl) {
              scoreEl.textContent = (prevScore + (targetScore - prevScore) * ease).toFixed(2);
            }
            if (t < 1) requestAnimationFrame(tick);
          }
          requestAnimationFrame(tick);

          const chime = __CHIME_JS__;
          if (chime) {
            try {
              const Ctx = window.AudioContext || window.webkitAudioContext;
              if (Ctx) {
                const ctx = new Ctx();
                const osc = ctx.createOscillator();
                const gain = ctx.createGain();
                osc.connect(gain);
                gain.connect(ctx.destination);
                const freqs = { ok: 660, warn: 440, error: 260 };
                osc.frequency.value = freqs[chime] || 520;
                osc.type = chime === "error" ? "sawtooth" : "sine";
                gain.gain.setValueAtTime(0.06, ctx.currentTime);
                gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.18);
                osc.start();
                osc.stop(ctx.currentTime + 0.19);
              }
            } catch (e) {}
          }
        })();
      </script>
    </body>
    </html>
    """
    repl = {
        "__CARD_BG__": card_bg,
        "__BORDER__": border_col,
        "__TEXT_MAIN__": text_main,
        "__TEXT_MUTED__": text_muted,
        "__TRACK_BG__": track_bg,
        "__TANK_STROKE__": tank_stroke,
        "__LID_FILL__": lid_fill,
        "__PIPE_FILL__": pipe_fill,
        "__SCORE_COLOR__": score_color,
        "__SCORE_STR__": f"{prev_score:.2f}",
        "__RISK_TEXT__": risk_text,
        "__PREV_ANGLE__": f"{prev_angle:.2f}",
        "__TARGET_ANGLE__": f"{target_angle:.2f}",
        "__PREV_SCORE__": f"{prev_score:.4f}",
        "__TARGET_SCORE__": f"{score:.4f}",
        "__PREV_MERC_Y__": f"{prev_merc_y:.1f}",
        "__PREV_MERC_H__": f"{prev_merc_h:.1f}",
        "__MERC_Y__": f"{merc_y:.1f}",
        "__MERC_H__": f"{merc_h:.1f}",
        "__MERC_COLOR__": merc_color,
        "__TEMP_STR__": _fmt_num(temp),
        "__WATER_TOP__": water_top,
        "__WATER_BOT__": water_bot,
        "__WAVE_BACK__": wave_back,
        "__FLOW_COLOR__": flow_color,
        "__FLOW_DUR__": flow_dur,
        "__FLOW_DISPLAY__": flow_display,
        "__LOCK_BAR__": lock_bar,
        "__VALVE_COLOR__": valve_color,
        "__VALVE_ANGLE__": valve_angle,
        "__VALVE_PULSE__": valve_pulse,
        "__VALVE_LABEL__": valve_label,
        "__POINT_LABEL__": point_label,
        "__SPECKS_SVG__": specks_svg,
        "__TRIGGER_SUMMARY__": trigger_summary,
        "__ATTR_ROWS__": attr_rows,
        "__CHIME_JS__": chime_js,
    }
    for token, val in repl.items():
        template = template.replace(token, val)
    return template


def build_sparkline_html(logs: list[dict[str, Any]], dark: bool) -> str:
    card_bg = "#0f172a" if dark else "#f8fafc"
    border = "#334155" if dark else "#e2e8f0"
    txt = "#f1f5f9" if dark else "#0f172a"
    muted = "#94a3b8" if dark else "#64748b"
    recent = list(reversed(logs[:20]))

    if not recent:
        return (
            f'<div style="background:{card_bg}; border:1px solid {border}; border-radius:14px;'
            f'padding:20px; text-align:center; color:{muted}; font-family:Plus Jakarta Sans, sans-serif;'
            f'font-size:0.84rem;">Belum ada data skor tersimpan untuk grafik tren.</div>'
        )

    w, h = 680, 118
    pl, pr, pt, pb = 38, 18, 14, 24
    inner_w = w - pl - pr
    inner_h = h - pt - pb

    def y_of(val: float) -> float:
        return pt + (1.0 - _clamp(val, 0.0, 1.0)) * inner_h

    coords: list[tuple[float, float, float, str, str]] = []
    for i, item in enumerate(recent):
        x = pl + inner_w / 2 if len(recent) == 1 else pl + (i / (len(recent) - 1)) * inner_w
        sc = float(item["score"])
        y = y_of(sc)
        col = "#ef4444" if sc >= THRESHOLDS["kritis"] else ("#f59e0b" if sc >= THRESHOLDS["sedang"] else "#10b981")
        tip = html.escape(f"{item['timestamp']} • {item['point']} • Skor {sc:.2f} ({item['status']})")
        coords.append((x, y, sc, col, tip))

    poly_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _, _ in coords)
    y_sed = y_of(THRESHOLDS["sedang"])
    y_kri = y_of(THRESHOLDS["kritis"])

    dots = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.8" fill="{col}" stroke="{card_bg}" stroke-width="2">'
        f"<title>{tip}</title></circle>"
        for x, y, _, col, tip in coords
    )
    polyline_svg = (
        f'<polyline points="{poly_pts}" fill="none" stroke="#0284c7" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>'
        if len(coords) > 1
        else ""
    )

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <style>
        html, body {{ margin:0; padding:0; background:transparent; font-family:'Plus Jakarta Sans', sans-serif; color:{txt}; }}
        .wrap {{
          background:{card_bg};
          border:1px solid {border};
          border-radius:14px;
          padding:10px 14px 6px 14px;
        }}
        .head {{
          display:flex; justify-content:space-between; align-items:center;
          font-size:0.80rem; font-weight:700; margin-bottom:4px; flex-wrap:wrap; gap:6px;
        }}
        .leg {{ font-size:0.72rem; color:{muted}; font-weight:600; display:flex; gap:10px; }}
        .dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:3px; vertical-align:middle; }}
      </style>
    </head>
    <body>
      <div class="wrap">
        <div class="head">
          <span>Tren Skor Anomali Terbaru ({len(recent)} log)</span>
          <span class="leg">
            <span><i class="dot" style="background:#10b981;"></i>Aman (&lt;0.45)</span>
            <span><i class="dot" style="background:#f59e0b;"></i>Sedang (≥0.45)</span>
            <span><i class="dot" style="background:#ef4444;"></i>Kritis (≥0.70)</span>
          </span>
        </div>
        <svg viewBox="0 0 {w} {h}" style="width:100%; height:108px;">
          <line x1="{pl}" y1="{y_kri:.1f}" x2="{w - pr}" y2="{y_kri:.1f}" stroke="#ef4444" stroke-width="1" stroke-dasharray="5 4" opacity="0.7"/>
          <text x="{pl - 6}" y="{y_kri + 3:.1f}" text-anchor="end" font-size="9.5" fill="#ef4444" font-weight="700">0.70</text>
          <line x1="{pl}" y1="{y_sed:.1f}" x2="{w - pr}" y2="{y_sed:.1f}" stroke="#f59e0b" stroke-width="1" stroke-dasharray="5 4" opacity="0.7"/>
          <text x="{pl - 6}" y="{y_sed + 3:.1f}" text-anchor="end" font-size="9.5" fill="#f59e0b" font-weight="700">0.45</text>
          <line x1="{pl}" y1="{h - pb}" x2="{w - pr}" y2="{h - pb}" stroke="{border}" stroke-width="1.2"/>
          <text x="{pl - 6}" y="{h - pb + 3}" text-anchor="end" font-size="9.5" fill="{muted}">0.00</text>
          <text x="{pl - 6}" y="{pt + 4}" text-anchor="end" font-size="9.5" fill="{muted}">1.00</text>
          {polyline_svg}
          {dots}
        </svg>
      </div>
    </body>
    </html>
    """


# ======================== INISIALISASI ========================
engine = get_engine()
init_state()
dark = st.session_state["dark_mode"]
audio_on = st.session_state["audio_on"]
active_view = st.session_state["active_view"]
active_subtab = st.session_state["active_subtab"]
mode = st.session_state["engine_mode"]
point = st.session_state["point"]
logs = st.session_state["session_logs"]

inject_css(dark)

# Tampilkan notifikasi toast tertunda (dari callback)
pending_toast = st.session_state.pop("pending_toast", None)
if pending_toast:
    msg_txt, msg_icon = pending_toast
    st.toast(msg_txt, icon=msg_icon)

chime_to_play = st.session_state.pop("pending_chime", None)
if not audio_on:
    chime_to_play = None

# ======================== HEADER RAMPING ========================
h_brand, h_nav, h_act = st.columns([2.0, 2.7, 1.9], vertical_alignment="center")
with h_brand:
    st.markdown(
        '<div class="wg-topbar">'
        '  <div class="wg-logo">💧</div>'
        '  <div>'
        '    <div class="wg-brand-title">WaterGuard <span class="wg-accent">AI</span></div>'
        '    <div class="wg-brand-sub">SDG 6 • Screening Air</div>'
        '  </div>'
        '</div>',
        unsafe_allow_html=True,
    )

with h_nav:
    with st.container(key="nav_bar"):
        nc1, nc2, nc3 = st.columns(3)
        with nc1:
            st.button(
                "📊 Monitor",
                key="nav_monitor",
                type="primary" if active_view == "monitor" else "secondary",
                on_click=set_view,
                args=("monitor",),
            )
        with nc2:
            st.button(
                f"🗂️ Riwayat ({len(logs)})",
                key="nav_logs",
                type="primary" if active_view == "logs" else "secondary",
                on_click=set_view,
                args=("logs",),
            )
        with nc3:
            st.button(
                "🧰 Alat & Info",
                key="nav_tools",
                type="primary" if active_view == "tools" else "secondary",
                on_click=set_view,
                args=("tools",),
            )

with h_act:
    ac1, ac2, ac3 = st.columns([2.1, 0.75, 0.75], vertical_alignment="center")
    with ac1:
        if mode == "ai":
            pill_cls, dot_col, pill_lbl = "wg-pill-ai", "#10b981", "Online • AI"
        else:
            pill_cls, dot_col, pill_lbl = "wg-pill-rb", "#f59e0b", "Rule-Based"
        st.markdown(
            f'<div style="text-align:right;">'
            f'  <span class="wg-status-pill {pill_cls}">'
            f'    <span class="wg-dot" style="background:{dot_col};"></span>{pill_lbl}'
            f'  </span>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with ac2:
        st.button(
            "🔊" if audio_on else "🔇",
            key="btn_audio_toggle",
            on_click=toggle_audio,
            help="Suara notifikasi (tergantung izin audio browser)",
        )
    with ac3:
        st.button(
            "☀️" if dark else "🌙",
            key="btn_theme_toggle",
            on_click=toggle_theme,
            help="Ganti Tema Siang/Malam",
        )

# ======================== CONTEXT BAR TIPIS ========================
with st.container(key="ctx_bar"):
    ctx_label = (
        f"👤 {st.session_state['operator_name']}   •   "
        f"📍 {point}   •   "
        f"Shift {st.session_state['shift']}   ✎ Ubah"
    )
    if st.button(ctx_label, key="btn_change_shift"):
        open_shift_dialog()

# ====================================================================
# TAB 1: MONITOR
# ====================================================================
if active_view == "monitor":
    payload = {key: st.session_state[f"txt_{key}"] for key in ORDER}
    result = engine.screen(payload, point=point, mode=mode, record_history=False)

    col_left, col_right = st.columns([1.0, 1.15], gap="large")

    # ---------- PANEL KIRI: INPUT 5 PARAMETER ----------
    with col_left:
        with st.container(key="panel_input"):
            in_h1, in_h2 = st.columns([2.2, 1.0], vertical_alignment="center")
            with in_h1:
                st.markdown(
                    "<h3 style='margin:0;'>Input 5 Parameter</h3>",
                    unsafe_allow_html=True,
                )
                st.caption("Sesuaikan slider atau ketik angka pembacaan.")
            with in_h2:
                st.button("↺ Normal", key="btn_reset_normal", on_click=reset_normal)

            # Banner guardrail di panel input
            if not result["ok"]:
                err_lines = "".join(
                    f"<div>• <strong>{html.escape(k)}:</strong> {html.escape(v)}</div>"
                    for k, v in result["errors"].items()
                )
                st.markdown(
                    f'<div class="wg-guardrail"><strong>🛑 Input ditolak guardrail fisik:</strong>{err_lines}</div>',
                    unsafe_allow_html=True,
                )

            for key in ORDER:
                meta = PARAMETERS[key]
                ui = PARAM_UI[key]
                smin, smax, sstep = SLIDER_META[key]
                badge_txt, badge_bg, badge_fg = param_badge(key, st.session_state[f"txt_{key}"])
                unit_str = f" {meta['unit']}" if meta["unit"] else ""

                with st.container(key=f"card_{key}"):
                    st.markdown(
                        f'<div class="wg-card-head">'
                        f'  <div>'
                        f'    <span class="wg-card-title">{ui["icon"]} {meta["label"]}</span>'
                        f'    <span class="wg-card-desc">{meta["desc"]}</span>'
                        f'  </div>'
                        f'  <span class="wg-badge" style="background:{badge_bg}; color:{badge_fg};">{badge_txt}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

                    sc1, sc2 = st.columns([2.2, 1.0], vertical_alignment="center")
                    with sc1:
                        st.slider(
                            meta["label"],
                            min_value=float(smin),
                            max_value=float(smax),
                            step=float(sstep),
                            key=f"slider_{key}",
                            on_change=on_slider_change,
                            args=(key,),
                            label_visibility="collapsed",
                        )
                    with sc2:
                        st.text_input(
                            f"Nilai {meta['label']}",
                            key=f"txt_{key}",
                            on_change=on_text_change,
                            args=(key,),
                            label_visibility="collapsed",
                        )

                    st.markdown(
                        f'<div class="wg-range-row">'
                        f'  <span>Aman: {meta["safe_min"]:g}–{meta["safe_max"]:g}{unit_str}</span>'
                        f'  <span>Fisik: {meta["physical_min"]:g}–{meta["physical_max"]:g}{unit_str}</span>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

            with st.container(key="wrap_check"):
                st.button(
                    "🔍 Cek Kualitas Air",
                    key="btn_submit_screen",
                    on_click=run_explicit_check,
                )

    # ---------- PANEL KANAN: HASIL SCREENING, SOP & KONFIRMASI OPERATOR ----------
    with col_right:
        with st.container(key="panel_result"):
            rh1, rh2 = st.columns([1.3, 1.2], vertical_alignment="center")
            with rh1:
                st.markdown("<h3 style='margin:0 0 6px 0;'>Hasil Screening &amp; SOP</h3>", unsafe_allow_html=True)
            with rh2:
                pill_text = (
                    "Isolation Forest (scikit-learn)"
                    if mode == "ai"
                    else "Fallback Rule-Based (Min-Max)"
                )
                st.markdown(
                    f'<div style="text-align:right; margin-bottom:6px;">'
                    f'  <span class="wg-engine-pill">{pill_text}</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            if not result["ok"]:
                st.markdown(
                    '<div class="wg-status-banner" style="background:#fef2f2; border-color:#fecaca; color:#991b1b;">'
                    '  <div class="wg-banner-icon" style="background:#dc2626;">✕</div>'
                    '  <div>'
                    '    <div class="wg-banner-title">INPUT DITOLAK (GUARDRAIL)</div>'
                    f'    <div class="wg-banner-desc">{html.escape(result["message"])}</div>'
                    '  </div>'
                    '</div>',
                    unsafe_allow_html=True,
                )
                st.info("Perbaiki nilai parameter yang ditandai merah di sebelah kiri agar screening & konfirmasi operator bisa dijalankan.")
            else:
                status = result["status"]
                if status == "NORMAL":
                    b_bg, b_bd, b_fg, icon_bg, icon_sym = (
                        ("#ecfdf5", "#a7f3d0", "#065f46", "#10b981", "✓")
                        if not dark
                        else ("rgba(16,185,129,0.16)", "rgba(16,185,129,0.45)", "#6ee7b7", "#10b981", "✓")
                    )
                    b_desc = "Lima parameter berada dalam pola wajar. Siap dijalankan."
                elif status == "PERLU CEK (SEDANG)":
                    b_bg, b_bd, b_fg, icon_bg, icon_sym = (
                        ("#fffbeb", "#fde68a", "#92400e", "#f59e0b", "!")
                        if not dark
                        else ("rgba(245,158,11,0.16)", "rgba(245,158,11,0.45)", "#fcd34d", "#f59e0b", "!")
                    )
                    b_desc = f"Penyimpangan ringan terdeteksi: {result['trigger_summary']}"
                else:
                    b_bg, b_bd, b_fg, icon_bg, icon_sym = (
                        ("#fef2f2", "#fecaca", "#991b1b", "#ef4444", "!")
                        if not dark
                        else ("rgba(239,68,68,0.16)", "rgba(239,68,68,0.45)", "#fca5a5", "#ef4444", "!")
                    )
                    b_desc = f"Anomali berat terdeteksi: {result['trigger_summary']}"

                stuck_chip = (
                    '<span class="wg-stuck-chip">⚠ Sensor Stuck</span>'
                    if result["sensor_stuck"]
                    else ""
                )
                st.markdown(
                    f'<div class="wg-status-banner" style="background:{b_bg}; border-color:{b_bd}; color:{b_fg};">'
                    f'  <div class="wg-banner-icon" style="background:{icon_bg};">{icon_sym}</div>'
                    f'  <div>'
                    f'    <div class="wg-banner-title">{html.escape(status)}{stuck_chip}</div>'
                    f'    <div class="wg-banner-desc">{html.escape(b_desc)}</div>'
                    f'  </div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                comp = result["comparison"]
                if comp["caught_only_by_ai"]:
                    st.info(
                        "💡 **Anomali Multivariat Halus:** Rule-Based masih menilai **NORMAL**, "
                        "tetapi **Isolation Forest** mendeteksinya!"
                    )

                # Animasi SVG Gauge + Mini Stasiun + Batang Kontribusi
                visual_html = build_visual_html(
                    result=result,
                    prev_score=float(st.session_state["prev_score"]),
                    prev_temp=float(st.session_state["prev_temp"]),
                    dark=dark,
                    chime=chime_to_play,
                )
                components.html(visual_html, height=420, scrolling=False)

                st.session_state["prev_score"] = float(result["score"])
                st.session_state["prev_temp"] = float(result["readings"]["temperature"])

                # Kotak SOP
                sop = result["sop"]
                steps_html = "".join(f"<li>{html.escape(s)}</li>" for s in sop["steps"])
                st.markdown(
                    f'<div class="wg-sop-box">'
                    f'  <div class="wg-sop-title">{html.escape(sop["headline"])}</div>'
                    f'  <ol class="wg-sop-list">{steps_html}</ol>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                # Perbandingan cepat AI vs Rule-Based
                with st.expander("Perbandingan Skor AI vs Fallback Rule-Based", expanded=False):
                    cc1, cc2 = st.columns(2)
                    with cc1:
                        st.metric("Isolation Forest (AI)", f"{comp['ai_score']:.2f}", comp["ai_status"], delta_color="off")
                    with cc2:
                        st.metric("Rule-Based (Min-Max)", f"{comp['rule_based_score']:.2f}", comp["rule_based_status"], delta_color="off")

                # Konfirmasi Operator (Wajib Log)
                rec_action = sop["recommended_action"]
                if st.session_state["last_status_for_action"] != status:
                    if rec_action in OPERATOR_ACTIONS:
                        st.session_state["operator_action"] = rec_action
                    st.session_state["last_status_for_action"] = status

                with st.container(key="hitl_box"):
                    st.markdown(
                        '<div class="wg-hitl-head">'
                        '  <strong style="font-size:0.93rem;">Konfirmasi Operator</strong>'
                        '  <span class="wg-hitl-tag">Wajib Log</span>'
                        '</div>',
                        unsafe_allow_html=True,
                    )
                    hg1, hg2 = st.columns(2)
                    with hg1:
                        st.selectbox(
                            "Tindakan / Keputusan",
                            options=OPERATOR_ACTIONS,
                            format_func=lambda x: ACTION_DISPLAY.get(x, x),
                            key="operator_action",
                        )
                    with hg2:
                        st.text_input(
                            "Catatan Lapangan",
                            placeholder="Contoh: Filter keruh, katup ditahan...",
                            key="operator_note",
                        )
                    with st.container(key="wrap_confirm"):
                        st.button(
                            "✓ Sudah Dicek Operator (Simpan Log)",
                            key="btn_confirm_log",
                            on_click=save_operator_log,
                            args=(result,),
                        )

            st.markdown(
                '<div class="wg-disclaimer">'
                'ⓘ Alat bantu deteksi dini — <strong>bukan pengganti uji laboratorium resmi</strong> untuk klaim air layak minum.'
                '</div>',
                unsafe_allow_html=True,
            )

# ====================================================================
# TAB 2: RIWAYAT LOG & AUDIT TRAIL
# ====================================================================
elif active_view == "logs":
    with st.container(key="panel_logs"):
        lh1, lh2, lh3 = st.columns([2.6, 0.9, 0.8], vertical_alignment="center")
        with lh1:
            st.markdown("<h3 style='margin:0;'>Riwayat Log &amp; Audit Trail</h3>", unsafe_allow_html=True)
            st.caption("Tersimpan selama sesi browser aktif — gunakan Export CSV agar catatan tidak hilang saat halaman dimuat ulang.")
        with lh2:
            st.download_button(
                "⬇ Export CSV",
                data=build_logs_csv(logs),
                file_name="waterguard_audit_log.csv",
                mime="text/csv",
                disabled=len(logs) == 0,
            )
        with lh3:
            st.button("🗑 Reset Log", key="btn_clear_logs", on_click=clear_logs, disabled=len(logs) == 0)

        # 4 Kartu KPI
        total_cnt = len(logs)
        normal_cnt = sum(1 for x in logs if x["status"] == "NORMAL")
        alert_cnt = sum(1 for x in logs if x["status"] != "NORMAL")
        held_cnt = sum(1 for x in logs if x["valve_held"])

        st.markdown(
            f'<div class="wg-kpi-grid">'
            f'  <div class="wg-kpi-card"><span>Total Cek</span><strong>{total_cnt}</strong></div>'
            f'  <div class="wg-kpi-card kpi-green"><span>Normal</span><strong>{normal_cnt}</strong></div>'
            f'  <div class="wg-kpi-card kpi-amber"><span>Perlu Cek</span><strong>{alert_cnt}</strong></div>'
            f'  <div class="wg-kpi-card kpi-red"><span>Katup Ditahan</span><strong>{held_cnt}</strong></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Grafik Sparkline Tren Skor
        components.html(build_sparkline_html(logs, dark=dark), height=148, scrolling=False)

        # Filter Bar
        fc1, fc2, fc3 = st.columns([1.0, 1.0, 1.5])
        with fc1:
            f_status = st.selectbox(
                "Filter Status",
                ["ALL", "NORMAL", "PERLU CEK (SEDANG)", "PERLU CEK (KRITIS)"],
                format_func=lambda s: "Semua Status" if s == "ALL" else s,
                label_visibility="collapsed",
            )
        with fc2:
            f_point = st.selectbox(
                "Filter Titik",
                ["ALL"] + POINTS,
                format_func=lambda p: "Semua Titik" if p == "ALL" else p,
                label_visibility="collapsed",
            )
        with fc3:
            f_query = st.text_input(
                "Cari Log",
                placeholder="Cari pemicu, operator, catatan...",
                label_visibility="collapsed",
            ).strip().lower()

        filtered = []
        for item in logs:
            if f_status != "ALL" and item["status"] != f_status:
                continue
            if f_point != "ALL" and item["point"] != f_point:
                continue
            if f_query:
                haystack = f"{item['triggers']} {item['operator']} {item['note']} {item['action']} {item['shift']}".lower()
                if f_query not in haystack:
                    continue
            filtered.append(item)

        if filtered:
            table_rows = []
            for item in filtered:
                stuck_tag = " [STUCK]" if item["sensor_stuck"] else ""
                note_part = f" — {item['note']}" if item["note"] else ""
                table_rows.append(
                    {
                        "Waktu": item["timestamp"],
                        "Titik / Shift": f"{item['point']} ({item['shift']})",
                        "Mesin": item["engine"],
                        "Status": item["status"] + stuck_tag,
                        "Skor": f"{item['score']:.2f}",
                        "Pemicu Utama": item["triggers"],
                        "Tindakan Operator": f"{item['action']} • {item['operator']}{note_part}",
                    }
                )
            st.dataframe(table_rows, hide_index=True)
        else:
            st.info("Tidak ada log yang cocok dengan filter (atau belum ada konfirmasi operator yang disimpan di tab Monitor).")

# ====================================================================
# TAB 3: ALAT & INFO
# ====================================================================
else:
    with st.container(key="panel_tools"):
        st.markdown("<h3 style='margin:0;'>Alat Uji &amp; Info Teknis</h3>", unsafe_allow_html=True)
        st.caption("Fitur simulasi skenario, batch CSV, pratinjau ESP32 IoT, dan metrik evaluasi model AI.")

        with st.container(key="subtab_bar"):
            sb1, sb2, sb3, sb4 = st.columns(4)
            with sb1:
                st.button(
                    "🎮 Simulator",
                    key="sub_sim",
                    type="primary" if active_subtab == "simulator" else "secondary",
                    on_click=set_subtab,
                    args=("simulator",),
                )
            with sb2:
                st.button(
                    "📂 Upload CSV",
                    key="sub_csv",
                    type="primary" if active_subtab == "csv" else "secondary",
                    on_click=set_subtab,
                    args=("csv",),
                )
            with sb3:
                st.button(
                    "📡 ESP32 IoT",
                    key="sub_iot",
                    type="primary" if active_subtab == "iot" else "secondary",
                    on_click=set_subtab,
                    args=("iot",),
                )
            with sb4:
                st.button(
                    "🧠 Info Model",
                    key="sub_model",
                    type="primary" if active_subtab == "model" else "secondary",
                    on_click=set_subtab,
                    args=("model",),
                )

        # ---------------- SUB-TAB: SIMULATOR ----------------
        if active_subtab == "simulator":
            sim_l, sim_r = st.columns([1.15, 1.0], gap="large")
            with sim_l:
                st.caption(
                    "Putar skenario uji siap pakai untuk demo normal, anomali multivariat halus, guardrail input mustahil, dan sensor stuck."
                )
                for sc in SCENARIOS:
                    sc_c1, sc_c2 = st.columns([2.2, 1.0], vertical_alignment="center")
                    with sc_c1:
                        st.markdown(f"**{sc['name']}**  \n<small style='opacity:0.78;'>{sc['desc']}</small>", unsafe_allow_html=True)
                    with sc_c2:
                        st.button(
                            "Jalankan",
                            key=f"sc_btn_{sc['id']}",
                            on_click=run_scenario_callback,
                            args=(sc,),
                        )

                st.write("")
                bt1, bt2 = st.columns([1.5, 1.0])
                with bt1:
                    if st.button("▶ Putar Skenario Otomatis", key="btn_auto_replay", type="primary"):
                        order_ids = ["normal", "critical_turb", "critical_chem", "guardrail", "subtle"]
                        sc_map = {s["id"]: s for s in SCENARIOS}
                        prog = st.progress(0.0, text="Memulai simulasi otomatis...")
                        slot = st.empty()
                        for i, sid in enumerate(order_ids, start=1):
                            sc = sc_map[sid]
                            res_sc = engine.screen(sc["values"], point=point, mode=mode, record_history=False)
                            st.session_state["sim_preview"] = {
                                "scenario": sc["name"],
                                "note": sc["desc"],
                                "result": res_sc,
                            }
                            apply_values(sc["values"])
                            extra = (
                                f" (AI `{res_sc['comparison']['ai_score']:.2f}` vs RB `{res_sc['comparison']['rule_based_score']:.2f}`)"
                                if res_sc["ok"]
                                else ""
                            )
                            slot.info(f"**[{i}/{len(order_ids)}] {sc['name']}** → **{res_sc['status']}**{extra}")
                            prog.progress(i / len(order_ids), text=f"Memutar: {sc['name']}...")
                            time.sleep(1.3)
                        st.session_state["pending_toast"] = (
                            "Simulasi otomatis selesai! Hasil terakhir dimuat ke Monitor.",
                            "🎬",
                        )
                        st.rerun()
                with bt2:
                    st.button(
                        "Reset Buffer Stuck",
                        key="btn_reset_stuck",
                        on_click=reset_stuck_buffer,
                    )

            with sim_r:
                with st.container(key="sim_preview_card"):
                    sim_prev = st.session_state["sim_preview"]
                    st.markdown("<h4 style='margin:0 0 8px 0;'>Pratinjau Perbandingan Mesin</h4>", unsafe_allow_html=True)
                    if sim_prev is None:
                        st.caption("Pilih salah satu skenario di kiri untuk melihat perbandingan Isolation Forest vs Rule-Based.")
                        mc1, mc2 = st.columns(2)
                        with mc1:
                            st.metric("Isolation Forest (AI)", "-")
                        with mc2:
                            st.metric("Rule-Based (Fallback)", "-")
                    else:
                        r_sp = sim_prev["result"]
                        if r_sp["ok"] and r_sp["comparison"]["caught_only_by_ai"]:
                            st.markdown('<span class="wg-ai-chip">✨ Tertangkap Khusus AI</span>', unsafe_allow_html=True)
                        st.markdown(f"**{sim_prev['scenario']}** — `{r_sp['status']}`")
                        if r_sp["ok"]:
                            cmp_sp = r_sp["comparison"]
                            mc1, mc2 = st.columns(2)
                            with mc1:
                                st.metric("Isolation Forest (AI)", f"{cmp_sp['ai_score']:.2f}", cmp_sp["ai_status"], delta_color="off")
                            with mc2:
                                st.metric("Rule-Based (Fallback)", f"{cmp_sp['rule_based_score']:.2f}", cmp_sp["rule_based_status"], delta_color="off")
                            if r_sp["sensor_stuck"]:
                                st.warning(f"Sensor stuck terdeteksi pada: {', '.join(r_sp['stuck_params'])}")
                        else:
                            st.error(r_sp["message"])
                        st.caption(sim_prev["note"])

                    st.button(
                        "Lihat Hasil Lengkap di Monitor →",
                        key="btn_open_monitor",
                        type="primary",
                        on_click=set_view,
                        args=("monitor",),
                    )

                with st.container(key="card_engine_mode"):
                    st.markdown("**Mode Mesin Screening**")
                    st.caption(
                        "Aktif saat ini: **Isolation Forest (scikit-learn)**"
                        if mode == "ai"
                        else "Aktif saat ini: **Fallback Rule-Based (Min-Max)**"
                    )
                    em1, em2 = st.columns(2)
                    with em1:
                        st.button(
                            "Pakai Rule-Based" if mode == "ai" else "Pakai Model AI",
                            key="btn_swap_mode",
                            on_click=toggle_engine_mode,
                        )
                    with em2:
                        if st.button("Cek Ulang Engine", key="btn_check_engine"):
                            _ = load_base_engine()
                            st.toast("Model scikit-learn aktif & siap digunakan!", icon="✅")

        # ---------------- SUB-TAB: UPLOAD CSV ----------------
        elif active_subtab == "csv":
            st.caption(
                "Unggah file CSV dengan kolom wajib: `ph, turbidity, conductivity, do, temperature` "
                "(opsional: `timestamp, point`)."
            )
            cu1, cu2 = st.columns([2.2, 1.0], vertical_alignment="center")
            with cu1:
                uploaded = st.file_uploader("Pilih File CSV", type=["csv"], label_visibility="collapsed")
            with cu2:
                st.download_button(
                    "⬇ Contoh CSV",
                    data=build_sample_csv(),
                    file_name="contoh_waterguard.csv",
                    mime="text/csv",
                )

            if uploaded is not None:
                try:
                    raw_text = uploaded.getvalue().decode("utf-8-sig", errors="replace")
                    reader = csv.DictReader(io.StringIO(raw_text))
                    headers = [h.strip() for h in (reader.fieldnames or [])]
                    header_map = {h.lower(): h for h in headers}
                    required = ORDER
                    missing = [c for c in required if c not in header_map]
                    if missing:
                        st.error(f"Kolom wajib belum ada di CSV: `{', '.join(missing)}`")
                    else:
                        parsed_rows = list(reader)
                        st.success(f"**{len(parsed_rows)} baris** siap diuji.")
                        st.dataframe(parsed_rows[:20], hide_index=True)

                        if st.button("▶ Screen Semua Baris", key="btn_screen_csv", type="primary"):
                            batch_eng = copy.copy(load_base_engine())
                            batch_eng.history = {}
                            results_tbl: list[dict[str, Any]] = []
                            for idx, row in enumerate(parsed_rows, start=1):
                                row_norm = {k.strip().lower(): v for k, v in row.items() if k is not None}
                                row_payload = {k: row_norm.get(k, "") for k in ORDER}
                                row_pt = (row_norm.get("point") or point).strip() or point
                                row_ts = (row_norm.get("timestamp") or "-").strip() or "-"
                                r_b = batch_eng.screen(row_payload, point=row_pt, mode=mode, record_history=True)
                                results_tbl.append(
                                    {
                                        "Baris": idx,
                                        "Timestamp": row_ts,
                                        "Titik": row_pt,
                                        "Status": r_b["status"],
                                        "Skor": f"{r_b['score']:.2f}" if r_b["ok"] else "-",
                                        "Stuck": "Ya" if r_b.get("sensor_stuck") else "Tidak",
                                        "Pemicu / Pesan": (
                                            r_b["trigger_summary"]
                                            if r_b["ok"]
                                            else "; ".join(r_b["errors"].values())
                                        ),
                                    }
                                )
                            st.session_state["csv_batch_result"] = results_tbl
                except Exception as exc:
                    st.error(f"Gagal membaca file CSV: {exc}")

            batch_res = st.session_state["csv_batch_result"]
            if batch_res:
                b_norm = sum(1 for r in batch_res if r["Status"] == "NORMAL")
                b_sed = sum(1 for r in batch_res if r["Status"] == "PERLU CEK (SEDANG)")
                b_kri = sum(1 for r in batch_res if r["Status"] == "PERLU CEK (KRITIS)")
                b_blk = sum(1 for r in batch_res if r["Status"] == "INPUT DITOLAK (GUARDRAIL)")
                st.markdown(
                    f'<div class="wg-kpi-grid">'
                    f'  <div class="wg-kpi-card kpi-green"><span>Normal</span><strong>{b_norm}</strong></div>'
                    f'  <div class="wg-kpi-card kpi-amber"><span>Sedang</span><strong>{b_sed}</strong></div>'
                    f'  <div class="wg-kpi-card kpi-red"><span>Kritis</span><strong>{b_kri}</strong></div>'
                    f'  <div class="wg-kpi-card"><span>Ditolak Guardrail</span><strong>{b_blk}</strong></div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                st.dataframe(batch_res, hide_index=True)
                st.download_button(
                    "⬇ Unduh Hasil Screening CSV",
                    data=build_batch_result_csv(batch_res),
                    file_name="hasil_screening_waterguard.csv",
                    mime="text/csv",
                )

        # ---------------- SUB-TAB: ESP32 IOT ----------------
        elif active_subtab == "iot":
            st.markdown(
                '<div class="wg-iot-box">'
                '  <span class="wg-http-badge">POST</span>'
                '  <code>http://localhost:5000/api/iot/ingest</code>'
                '</div>',
                unsafe_allow_html=True,
            )
            st.info(
                "Catatan hosting: Streamlit Community Cloud tidak membuka endpoint HTTP POST kustom "
                "untuk perangkat ESP32 fisik. Di sini kamu bisa melihat pratinjau payload JSON otomatis "
                "(mengikuti 5 parameter di tab Monitor) dan menjalankan **simulasi ingest** langsung ke model."
            )
            iot_payload = current_iot_payload()
            st.code(json.dumps(iot_payload, indent=2), language="json")
            st.caption("Arahkan kursor ke pojok kanan atas kotak JSON untuk menekan ikon salin.")

            ib1, ib2 = st.columns([1.4, 1.0])
            with ib1:
                if st.button("📡 Simulasi Kirim Payload ESP32", key="btn_sim_iot", type="primary"):
                    iot_resp = engine.screen(
                        iot_payload["readings"],
                        point=iot_payload["point"],
                        mode=mode,
                        record_history=True,
                    )
                    st.session_state["iot_last_response"] = iot_resp
                    st.toast(f"Payload ESP32 diterima: {iot_resp['status']}", icon="📡")
            with ib2:
                st.button(
                    "Buka Monitor →",
                    key="btn_iot_to_mon",
                    on_click=set_view,
                    args=("monitor",),
                )

            if st.session_state["iot_last_response"] is not None:
                st.markdown("**Respons Mesin WaterGuard AI:**")
                st.code(
                    json.dumps(st.session_state["iot_last_response"], indent=2, ensure_ascii=False),
                    language="json",
                )

        # ---------------- SUB-TAB: INFO MODEL ----------------
        else:
            st.markdown(
                '<div class="wg-pipe-grid">'
                '  <div class="wg-pipe-step">'
                '    <span class="wg-step-num">01</span>'
                '    <h4>Ingest &amp; Validasi Fisik</h4>'
                '    <p>Terima 5 parameter, cek format angka, satuan, dan blokir nilai kosong atau mustahil.</p>'
                '  </div>'
                '  <div class="wg-pipe-step s2">'
                '    <span class="wg-step-num">02</span>'
                '    <h4>Preprocessing &amp; Stuck</h4>'
                '    <p>Normalisasi skala (StandardScaler) dan tandai pembacaan datar identik 3× berturut-turut.</p>'
                '  </div>'
                '  <div class="wg-pipe-step s3">'
                '    <span class="wg-step-num">03</span>'
                '    <h4>Anomaly Detection</h4>'
                '    <p>Isolation Forest menghitung skor multivariat; fallback Rule-Based tersedia untuk perbandingan.</p>'
                '  </div>'
                '  <div class="wg-pipe-step s4">'
                '    <span class="wg-step-num">04</span>'
                '    <h4>Atribusi &amp; SOP</h4>'
                '    <p>Hitung kontribusi tiap parameter, berikan panduan SOP, dan wajib konfirmasi manusia.</p>'
                '  </div>'
                '</div>',
                unsafe_allow_html=True,
            )

            metrics = engine.get_metrics()
            if_m = metrics["isolation_forest"]
            rb_m = metrics["rule_based"]
            st.dataframe(
                [
                    {
                        "Model / Pendekatan": "Isolation Forest (scikit-learn)",
                        "PR-AUC": if_m["pr_auc"],
                        "F1-Score": if_m["f1_score"],
                        "False Alarm Rate": if_m["false_alarm_rate"],
                        "Keterangan": "Utama — mendeteksi pola anomali multivariat halus",
                    },
                    {
                        "Model / Pendekatan": "Rule-Based (Min-Max)",
                        "PR-AUC": rb_m["pr_auc"],
                        "F1-Score": rb_m["f1_score"],
                        "False Alarm Rate": rb_m["false_alarm_rate"],
                        "Keterangan": "Fallback — ambang batas tunggal per parameter",
                    },
                ],
                hide_index=True,
            )
            st.caption(metrics["dataset_note"])

            st.markdown("#### Konfigurasi Batas Parameter")
            param_rows = []
            for key in ORDER:
                meta = PARAMETERS[key]
                unit_str = f" {meta['unit']}" if meta["unit"] else ""
                param_rows.append(
                    {
                        "Parameter": meta["label"],
                        "Deskripsi": meta["desc"],
                        "Rentang Aman": f"{meta['safe_min']:g}–{meta['safe_max']:g}{unit_str}",
                        "Rentang Fisik": f"{meta['physical_min']:g}–{meta['physical_max']:g}{unit_str}",
                        "Mean Latih": meta["mean"],
                        "Std Latih": meta["std"],
                    }
                )
            st.dataframe(param_rows, hide_index=True)
            st.caption(
                f"Ambang skor — Normal: < {THRESHOLDS['sedang']:.2f} | "
                f"Sedang: {THRESHOLDS['sedang']:.2f}–{THRESHOLDS['kritis'] - 0.01:.2f} | "
                f"Kritis: ≥ {THRESHOLDS['kritis']:.2f}"
            )
