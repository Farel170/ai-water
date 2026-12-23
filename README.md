# WaterGuard AI — Screening Kualitas Air Multivariat (SDG 6)

Aplikasi web untuk *screening* dini kualitas air berbasis AI bagi operator utilitas skala kecil. Sistem memantau 5 parameter sekaligus menggunakan model **Isolation Forest** (`scikit-learn`) dengan **Rule-Based Min-Max** sebagai *fallback* otomatis saat server backend tidak aktif.

> **Catatan penting:** Hasil *screening* bersifat alat bantu deteksi dini dan **bukan pengganti uji laboratorium resmi** untuk klaim air layak minum. Model saat ini dilatih dan dievaluasi menggunakan data sintetis.

## Fitur Utama
* **5 Parameter Tervalidasi:** `pH`, `Turbidity`, `Conductivity`, `DO`, dan `Temperature`.
* **Deteksi Hibrida (AI + Fallback):** Menangkap anomali multivariat halus antarparameter dengan *Isolation Forest*, serta tetap bisa dipakai secara lokal lewat *Rule-Based* jika backend mati.
* **Guardrail Fisik & Sensor Stuck:** Memblokir nilai kosong, non-angka, atau di luar rentang fisik wajar, serta menandai pembacaan datar identik 3× berturut-turut.
* **Multi-Input:** Input manual, upload batch CSV, *Replay Simulator*, dan endpoint JSON siap pakai untuk ESP32.
* **SOP & Audit Trail (*Human-in-the-Loop*):** Menampilkan parameter pemicu utama, panduan tindakan, konfirmasi operator, penyimpanan lokal (`localStorage`) + sinkronisasi `backend/audit_logs.json`, dan export CSV.

## Rentang Parameter
| Parameter | Satuan | Rentang Aman | Rentang Fisik (Guardrail) |
| :--- | :---: | :---: | :---: |
| pH | - | 6.5 – 8.5 | 0 – 14 |
| Turbidity | NTU | 0 – 5 | 0 – 1000 |
| Conductivity | µS/cm | 50 – 800 | 0 – 5000 |
| DO | mg/L | 5 – 14 | 0 – 20 |
| Temperature | °C | 20 – 32 | 0 – 60 |

## Struktur Folder
```text
PRAKTIK AI/
├── backend/
│   ├── app.py              # Server API Flask & penyaji frontend
│   ├── config.py           # Konfigurasi parameter, ambang skor & SOP
│   ├── model.py            # Pipeline guardrail, stuck check, Isolation Forest & metrik
│   ├── requirements.txt    # Daftar library Python
│   └── test_api.py         # Pengujian otomatis endpoint API
├── data/
│   └── sample_readings.csv # Contoh file CSV untuk uji batch
├── frontend/               # HTML, CSS, dan JS dashboard (mendukung subfolder html/css/js maupun sejajar)
├── .gitignore
└── README.md
```

## Cara Menjalankan

### 1. Pasang Dependensi Python
Buka terminal di folder utama `PRAKTIK AI`:

**Windows (PowerShell):**
```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

### 2. Jalankan Server Flask
**Windows:**
```powershell
.venv\Scripts\python.exe backend/app.py
```

**macOS / Linux:**
```bash
python backend/app.py
```

Buka **`http://localhost:5000`** di browser. Indikator kanan atas akan berubah menjadi hijau (**API AI Online**).

*(Jika ingin menerima kiriman data dari ESP32 fisik di jaringan Wi-Fi yang sama, ubah `host="127.0.0.1"` di bagian bawah `backend/app.py` menjadi `host="0.0.0.0"`.)*

### 3. Jalankan Pengujian Otomatis
Tidak perlu menyalakan server secara terpisah:

```powershell
# Windows
.venv\Scripts\python.exe backend/test_api.py

# macOS / Linux
python backend/test_api.py
```

## Endpoint API
| Method | Endpoint | Fungsi |
| :---: | :--- | :--- |
| `GET` | `/` | Menyajikan halaman dashboard |
| `GET` | `/api/health` | Cek status server & model |
| `POST` | `/api/screen` | *Screening* satu pembacaan parameter |
| `POST` | `/api/screen/batch` | *Screening* banyak baris (upload CSV) |
| `POST` | `/api/iot/ingest` | Menerima payload JSON dari perangkat ESP32 |
| `GET` | `/api/metrics` | Metrik evaluasi `PR-AUC`, `F1-Score`, `False Alarm Rate` |
| `GET` / `POST` | `/api/logs` | Ambil & simpan log verifikasi operator |
| `POST` | `/api/history/reset` | Reset buffer deteksi *sensor stuck* |

### Contoh Payload ESP32 (`POST /api/iot/ingest`)
```json
{
  "device_id": "ESP32-TANDON-A-01",
  "point": "Tandon Utama A",
  "readings": {
    "ph": 7.25,
    "turbidity": 1.2,
    "conductivity": 320,
    "do": 7.4,
    "temperature": 26.5
  }
}
