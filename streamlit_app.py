"""Antarmuka Streamlit untuk WaterGuard AI (Isolation Forest + Rule-Based Fallback)."""

from __future__ import annotations

import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import streamlit as st

# Tambahkan folder backend ke sys.path agar "from config import ..." di model.py terbaca
BACKEND_DIR = Path(__file__).resolve().parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import ORDER, PARAMETERS, THRESHOLDS
from model import WaterGuardEngine

st.set_page_config(
    page_title="WaterGuard AI",
    page_icon="💧",
    layout="wide",
)

POINTS = ["Tandon Utama A", "Intake Sungai", "Distribusi Zona B"]

PRESETS = {
    "Normal": {
        "ph": 7.25,
        "turbidity": 1.2,
        "conductivity": 320,
        "do": 7.4,
        "temperature": 26.5,
    },
    "Anomali Halus (AI)": {
        "ph": 6.68,
        "turbidity": 3.9,
        "conductivity": 635,
        "do": 5.35,
        "temperature": 30.6,
    },
    "Kritis": {
        "ph": 7.2,
        "turbidity": 12.5,
        "conductivity": 480,
        "do": 3.1,
        "temperature": 28.4,
    },
    "Uji Guardrail": {
        "ph": 18.0,
        "turbidity": 1.2,
        "conductivity": 320,
        "do": 7.4,
        "temperature": 26.5,
    },
}

VALVE_LABELS = {
    "open": "TERBUKA",
    "monitor": "PANTAU",
    "locked": "DITAHAN",
}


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
    for key, val in PRESETS["Normal"].items():
        st.session_state.setdefault(f"input_{key}", str(val))
    st.session_state.setdefault("last_result", None)
    st.session_state.setdefault("session_logs", [])


def apply_preset(values: dict[str, float | int]) -> None:
    for key, val in values.items():
        st.session_state[f"input_{key}"] = str(val)


def clear_logs() -> None:
    st.session_state["session_logs"] = []


def now_wib() -> str:
    return datetime.now(timezone(timedelta(hours=7))).strftime("%H:%M:%S WIB")


engine = get_engine()
init_state()

# Header
st.title("💧 WaterGuard AI — Screening Kualitas Air Multivariat")
st.caption(
    "Deteksi anomali kualitas air berbasis Isolation Forest (scikit-learn) "
    "dengan Fallback Rule-Based (Min-Max), validasi fisik (guardrail), "
    "deteksi sensor stuck, serta rekomendasi SOP."
)

# Sidebar pengaturan
with st.sidebar:
    st.header("Pengaturan Screening")
    point = st.selectbox("Titik Pemantauan", POINTS)
    mode = st.radio(
        "Mode Engine",
        options=["ai", "rule_based"],
        format_func=lambda m: (
            "Isolation Forest (AI)"
            if m == "ai"
            else "Fallback Rule-Based (Min-Max)"
        ),
    )

    st.divider()
    st.markdown(
        f"**Ambang Skor Anomali**\n"
        f"- Normal: `< {THRESHOLDS['sedang']:.2f}`\n"
        f"- Perlu Cek (Sedang): `{THRESHOLDS['sedang']:.2f} – {THRESHOLDS['kritis'] - 0.01:.2f}`\n"
        f"- Perlu Cek (Kritis): `≥ {THRESHOLDS['kritis']:.2f}`"
    )

    st.divider()
    st.caption(
        "Mengirim pembacaan identik 3× berturut-turut pada titik yang sama "
        "akan memicu peringatan **sensor stuck** (minimal 2 parameter datar)."
    )
    if st.button("Reset Riwayat Sensor Titik Ini"):
        engine.reset_history(point)
        st.success(f"Riwayat sensor untuk {point} telah direset.")

# Tabs utama
tab_screen, tab_metrics, tab_logs = st.tabs(
    ["🔍 Screening", "📊 Evaluasi Model", "🗂️ Riwayat Sesi"]
)

with tab_screen:
    st.subheader("1. Input Pembacaan Sensor")
    st.caption("Pilih skenario cepat untuk menguji model, atau ketik angka sendiri (gunakan titik `.` untuk desimal).")

    preset_cols = st.columns(len(PRESETS))
    for col, (preset_name, preset_vals) in zip(preset_cols, PRESETS.items()):
        with col:
            st.button(
                preset_name,
                key=f"preset_{preset_name}",
                on_click=apply_preset,
                args=(preset_vals,),
            )

    row1 = st.columns(3)
    row2 = st.columns(2)
    input_cols = row1 + row2

    for col, key in zip(input_cols, ORDER):
        meta = PARAMETERS[key]
        unit_suffix = f" ({meta['unit']})" if meta["unit"] else ""
        help_text = (
            f"{meta['desc']} | Rentang aman: {meta['safe_min']:g}–{meta['safe_max']:g}"
            f" | Rentang fisik: {meta['physical_min']:g}–{meta['physical_max']:g}"
            f"{' ' + meta['unit'] if meta['unit'] else ''}"
        )
        with col:
            st.text_input(
                f"{meta['label']}{unit_suffix}",
                key=f"input_{key}",
                help=help_text,
            )

    run_clicked = st.button("Jalankan Screening", type="primary")

    if run_clicked:
        payload = {key: st.session_state[f"input_{key}"] for key in ORDER}
        res = engine.screen(payload, point=point, mode=mode, record_history=True)
        st.session_state["last_result"] = res

        log_entry = {
            "Waktu": now_wib(),
            "Titik": point,
            "Mode": "AI (IF)" if mode == "ai" else "Rule-Based",
            "Skor": f"{res['score']:.2f}" if res["ok"] else "-",
            "Status": res["status"],
            "Catatan": res["trigger_summary"] if res["ok"] else res["message"],
        }
        st.session_state["session_logs"].insert(0, log_entry)
        st.session_state["session_logs"] = st.session_state["session_logs"][:50]

    st.divider()
    st.subheader("2. Hasil Screening")

    result = st.session_state["last_result"]
    if result is None:
        st.info("Pilih skenario atau isi kelima parameter di atas, lalu klik **Jalankan Screening**.")
    elif not result["ok"]:
        st.error(f"**{result['status']}** — {result['message']}")
        for err_key, err_msg in result["errors"].items():
            st.write(f"- **{err_key}:** {err_msg}")
    else:
        status = result["status"]
        if status == "NORMAL":
            st.success(f"**Status: {status}** — {result['trigger_summary']}")
        elif status == "PERLU CEK (SEDANG)":
            st.warning(f"**Status: {status}** — {result['trigger_summary']}")
        else:
            st.error(f"**Status: {status}** — {result['trigger_summary']}")

        if result["sensor_stuck"]:
            st.warning(
                f"⚠️ **Indikasi Sensor Stuck:** Parameter **{', '.join(result['stuck_params'])}** "
                "terbaca identik 3× berturut-turut."
            )

        comp = result["comparison"]
        if comp["caught_only_by_ai"]:
            st.info(
                "💡 **Anomali Multivariat Halus:** Pola gabungan ini masih dianggap **NORMAL** "
                "oleh Rule-Based Min-Max, tetapi berhasil terdeteksi oleh **Isolation Forest**."
            )

        m1, m2, m3 = st.columns(3)
        with m1:
            st.metric("Skor Anomali (0.00–1.00)", f"{result['score']:.2f}")
        with m2:
            valve_code = result["sop"]["valve_state"]
            st.metric("Status Katup", VALVE_LABELS.get(valve_code, valve_code.upper()))
        with m3:
            st.metric("Titik Pemantauan", result["point"])

        st.caption(f"Engine aktif: **{result['engine_label']}**")

        left_col, right_col = st.columns([1.15, 1.0])

        with left_col:
            st.markdown("#### Kontribusi & Arah Penyimpangan")
            for item in result["attribution"]:
                unit_str = f" {item['unit']}" if item["unit"] else ""
                flag = " *(di luar batas aman)*" if item["outside_safe"] else ""
                pct = float(item["contribution_pct"])
                st.write(
                    f"**{item['label']}** `{item['value']:g}{unit_str}` — "
                    f"{item['arrow']} {item['direction_label']} "
                    f"(z={item['z_score']:+.2f}, kontribusi **{pct:.1f}%**){flag}"
                )
                st.progress(min(max(pct / 100.0, 0.0), 1.0))

        with right_col:
            sop = result["sop"]
            st.markdown("#### Rekomendasi SOP")
            st.markdown(f"**{sop['headline']}**")
            st.caption(f"Tindakan utama: {sop['recommended_action']}")
            for idx, step in enumerate(sop["steps"], start=1):
                st.write(f"{idx}. {step}")

        with st.expander("Perbandingan Isolation Forest vs Fallback Rule-Based", expanded=True):
            c1, c2 = st.columns(2)
            with c1:
                st.metric(
                    "Isolation Forest (AI)",
                    f"{comp['ai_score']:.2f}",
                    comp["ai_status"],
                    delta_color="off",
                )
            with c2:
                st.metric(
                    "Fallback Rule-Based (Min-Max)",
                    f"{comp['rule_based_score']:.2f}",
                    comp["rule_based_status"],
                    delta_color="off",
                )

with tab_metrics:
    metrics = engine.get_metrics()
    st.subheader("Evaluasi Model pada Data Uji Sintetis")
    st.caption(metrics["dataset_note"])

    if_m = metrics["isolation_forest"]
    rb_m = metrics["rule_based"]

    st.dataframe(
        [
            {
                "Metrik": "PR-AUC (lebih tinggi lebih baik)",
                "Isolation Forest (AI)": if_m["pr_auc"],
                "Rule-Based (Min-Max)": rb_m["pr_auc"],
            },
            {
                "Metrik": "F1-Score (lebih tinggi lebih baik)",
                "Isolation Forest (AI)": if_m["f1_score"],
                "Rule-Based (Min-Max)": rb_m["f1_score"],
            },
            {
                "Metrik": "False Alarm Rate (lebih rendah lebih baik)",
                "Isolation Forest (AI)": if_m["false_alarm_rate"],
                "Rule-Based (Min-Max)": rb_m["false_alarm_rate"],
            },
        ],
        hide_index=True,
    )

    st.subheader("Konfigurasi Batas Parameter")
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

with tab_logs:
    st.subheader("Riwayat Screening Sesi Ini")
    st.caption(
        "Riwayat disimpan sementara di sesi browser aktif (`st.session_state`), "
        "bukan ditulis ke file disk `backend/audit_logs.json`."
    )
    if st.session_state["session_logs"]:
        st.button("Bersihkan Log Sesi", on_click=clear_logs)
        st.dataframe(st.session_state["session_logs"], hide_index=True)
    else:
        st.info("Belum ada riwayat screening pada sesi ini.")
