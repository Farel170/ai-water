"""Server API Flask dan penyaji frontend untuk WaterGuard AI."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from config import AUDIT_LOG_FILE, BASE_DIR
from model import WaterGuardEngine

FRONTEND_DIR = BASE_DIR.parent / "frontend"

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
CORS(app)

engine = WaterGuardEngine()


def _json_body() -> dict[str, Any]:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _normalize_mode(raw: Any) -> str:
    mode = str(raw or "ai").strip().lower()
    return mode if mode in ("ai", "rule_based") else "ai"


def _load_logs() -> list[dict[str, Any]]:
    if not AUDIT_LOG_FILE.exists():
        return []
    try:
        data = json.loads(AUDIT_LOG_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save_logs(logs: list[dict[str, Any]]) -> None:
    AUDIT_LOG_FILE.write_text(
        json.dumps(logs, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


@app.get("/")
def serve_index() -> Any:
    """Sajikan index.html (mendukung struktur subfolder maupun sejajar di frontend/)."""
    nested_index = FRONTEND_DIR / "html" / "index.html"
    flat_index = FRONTEND_DIR / "index.html"
    if nested_index.exists():
        return send_from_directory(nested_index.parent, "index.html")
    if flat_index.exists():
        return send_from_directory(flat_index.parent, "index.html")
    return jsonify({"ok": False, "message": "File frontend index.html tidak ditemukan."}), 404


@app.get("/api/health")
def health_check() -> Any:
    return jsonify(
        {
            "ok": True,
            "service": "WaterGuard AI",
            "model": "Isolation Forest (scikit-learn)",
        }
    )


@app.post("/api/screen")
def screen_single() -> Any:
    data = _json_body()
    readings = data.get("readings") if "readings" in data else data
    point = str(data.get("point") or "Tandon Utama A")
    mode = _normalize_mode(data.get("mode"))
    record_history = bool(data.get("record_history", True))

    result = engine.screen(readings, point=point, mode=mode, record_history=record_history)
    status_code = 400 if result.get("guardrail_blocked") else 200
    return jsonify(result), status_code


@app.post("/api/screen/batch")
def screen_batch() -> Any:
    data = _json_body()
    rows = data.get("rows")
    if not isinstance(rows, list) or len(rows) == 0:
        return (
            jsonify(
                {
                    "ok": False,
                    "message": "Field 'rows' harus berupa list berisi pembacaan sensor.",
                }
            ),
            400,
        )

    default_point = str(data.get("point") or "Tandon Utama A")
    mode = _normalize_mode(data.get("mode"))

    results: list[dict[str, Any]] = []
    for i, row in enumerate(rows):
        if isinstance(row, dict):
            row_point = str(row.get("point") or default_point)
            label_time = str(row.get("timestamp") or row.get("waktu") or f"Baris #{i + 1}")
        else:
            row_point = default_point
            label_time = f"Baris #{i + 1}"

        res = engine.screen(row, point=row_point, mode=mode, record_history=True)
        res["row_index"] = i + 1
        res["label_time"] = label_time
        results.append(res)

    return jsonify({"ok": True, "count": len(results), "results": results})


@app.post("/api/iot/ingest")
def iot_ingest() -> Any:
    data = _json_body()
    device_id = str(data.get("device_id") or "ESP32-UNKNOWN")
    point = str(data.get("point") or "Tandon Utama A")
    readings = data.get("readings") if "readings" in data else data
    mode = _normalize_mode(data.get("mode"))

    result = engine.screen(readings, point=point, mode=mode, record_history=True)
    result["device_id"] = device_id
    result["ingested_at"] = datetime.now().isoformat(timespec="seconds")
    status_code = 400 if result.get("guardrail_blocked") else 200
    return jsonify(result), status_code


@app.get("/api/metrics")
def get_metrics() -> Any:
    return jsonify({"ok": True, "metrics": engine.get_metrics()})


@app.get("/api/logs")
def get_logs() -> Any:
    return jsonify({"ok": True, "logs": _load_logs()})


@app.post("/api/logs")
def save_log() -> Any:
    entry = _json_body()
    if not entry:
        return jsonify({"ok": False, "message": "Data log tidak boleh kosong."}), 400

    logs = _load_logs()
    if "id" not in entry:
        entry["id"] = f"srv-{int(datetime.now().timestamp() * 1000)}"
    logs.insert(0, entry)
    _save_logs(logs)
    return jsonify({"ok": True, "entry": entry}), 201


@app.post("/api/history/reset")
def reset_history() -> Any:
    data = _json_body()
    point = data.get("point")
    point_str = str(point).strip() if point else None
    engine.reset_history(point_str)
    return jsonify({"ok": True, "point": point_str or "ALL"})


if __name__ == "__main__":
    # Ganti host ke "0.0.0.0" jika ingin diakses perangkat ESP32 asli di jaringan Wi-Fi lokal
    app.run(host="127.0.0.1", port=5000, debug=True, use_reloader=False)