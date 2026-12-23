"""Konfigurasi parameter, batas fisik, dan SOP backend WaterGuard AI."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
AUDIT_LOG_FILE = BASE_DIR / "audit_logs.json"

ORDER = ["ph", "turbidity", "conductivity", "do", "temperature"]

PARAMETERS = {
    "ph": {
        "label": "pH",
        "desc": "Keasaman air",
        "unit": "",
        "physical_min": 0.0,
        "physical_max": 14.0,
        "safe_min": 6.5,
        "safe_max": 8.5,
        "mean": 7.25,
        "std": 0.30,
    },
    "turbidity": {
        "label": "Turbidity",
        "desc": "Kekeruhan",
        "unit": "NTU",
        "physical_min": 0.0,
        "physical_max": 1000.0,
        "safe_min": 0.0,
        "safe_max": 5.0,
        "mean": 1.60,
        "std": 0.85,
    },
    "conductivity": {
        "label": "Conductivity",
        "desc": "Zat terlarut",
        "unit": "µS/cm",
        "physical_min": 0.0,
        "physical_max": 5000.0,
        "safe_min": 50.0,
        "safe_max": 800.0,
        "mean": 340.0,
        "std": 95.0,
    },
    "do": {
        "label": "DO",
        "desc": "Oksigen terlarut",
        "unit": "mg/L",
        "physical_min": 0.0,
        "physical_max": 20.0,
        "safe_min": 5.0,
        "safe_max": 14.0,
        "mean": 7.20,
        "std": 0.72,
    },
    "temperature": {
        "label": "Temperature",
        "desc": "Suhu air",
        "unit": "°C",
        "physical_min": 0.0,
        "physical_max": 60.0,
        "safe_min": 20.0,
        "safe_max": 32.0,
        "mean": 26.80,
        "std": 1.55,
    },
}

THRESHOLDS = {
    "sedang": 0.45,
    "kritis": 0.70,
}

SOP = {
    "NORMAL": {
        "headline": "Operasi Normal — Lanjutkan Distribusi",
        "steps": [
            "Lanjutkan pompa dan distribusi air seperti biasa.",
            "Lakukan verifikasi operator dan simpan log rutin.",
            "Tetap pantau pembacaan pada jadwal shift berikutnya.",
        ],
        "recommended_action": "Operasi dilanjutkan",
        "valve_state": "open",
    },
    "PERLU CEK (SEDANG)": {
        "headline": "Anomali Ringan — Inspeksi & Pantau Ulang",
        "steps": [
            "Periksa sensor dan kalibrasi alat ukur pada titik terdampak.",
            "Lakukan backwash filter atau pengecekan awal tandon/intake.",
            "Pantau ulang kualitas air dalam 15–30 menit dan catat hasilnya.",
        ],
        "recommended_action": "Backwash & pantau ulang 15–30 menit",
        "valve_state": "monitor",
    },
    "PERLU CEK (KRITIS)": {
        "headline": "Anomali Berat — Tahan Katup & Eskalasi",
        "steps": [
            "Tahan katup distribusi zona terdampak segera setelah konfirmasi operator.",
            "Cek fisik filter, pompa, dan sensor pada parameter pemicu utama.",
            "Eskalasi temuan ke supervisor dan ambil sampel uji laboratorium resmi.",
        ],
        "recommended_action": "Katup ditahan — verifikasi lapangan",
        "valve_state": "locked",
    },
}