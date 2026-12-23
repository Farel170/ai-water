"""Pengujian otomatis endpoint API, guardrail fisik, dan deteksi sensor stuck WaterGuard AI."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app as app_module  # noqa: E402

SAMPLE_NORMAL = {
    "ph": 7.25,
    "turbidity": 1.2,
    "conductivity": 320,
    "do": 7.4,
    "temperature": 26.5,
}

SAMPLE_SUBTLE = {
    "ph": 6.68,
    "turbidity": 3.9,
    "conductivity": 635,
    "do": 5.35,
    "temperature": 30.6,
}

SAMPLE_CRITICAL = {
    "ph": 7.2,
    "turbidity": 12.5,
    "conductivity": 480,
    "do": 3.1,
    "temperature": 28.4,
}


class TestWaterGuardAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.client = app_module.app.test_client()
        app_module.engine.reset_history()

    def tearDown(self) -> None:
        app_module.engine.reset_history()

    def test_01_serve_frontend(self) -> None:
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"WaterGuard", res.data)

    def test_02_health(self) -> None:
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["service"], "WaterGuard AI")

    def test_03_screen_normal(self) -> None:
        res = self.client.post(
            "/api/screen",
            json={"readings": SAMPLE_NORMAL, "point": "Tandon Uji", "record_history": False},
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["engine_mode"], "ai")
        self.assertEqual(data["status"], "NORMAL")
        self.assertEqual(data["sop"]["valve_state"], "open")
        print(f"\n  [Normal]   skor={data['score']} status={data['status']}")

    def test_04_screen_subtle_caught_only_by_ai(self) -> None:
        res = self.client.post(
            "/api/screen",
            json={"readings": SAMPLE_SUBTLE, "point": "Tandon Uji", "record_history": False},
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        cmp_data = data["comparison"]
        self.assertNotEqual(data["status"], "NORMAL")
        self.assertEqual(cmp_data["rule_based_status"], "NORMAL")
        self.assertTrue(cmp_data["caught_only_by_ai"])
        print(
            f"\n  [Subtle]   AI={cmp_data['ai_score']} ({cmp_data['ai_status']}) | "
            f"Rule-Based={cmp_data['rule_based_score']} ({cmp_data['rule_based_status']})"
        )

    def test_05_screen_critical(self) -> None:
        res = self.client.post(
            "/api/screen",
            json={"readings": SAMPLE_CRITICAL, "point": "Tandon Uji", "record_history": False},
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "PERLU CEK (KRITIS)")
        self.assertEqual(data["sop"]["valve_state"], "locked")
        print(f"\n  [Kritis]   skor={data['score']} pemicu={data['trigger_summary']}")

    def test_06_screen_rule_based_mode(self) -> None:
        res = self.client.post(
            "/api/screen",
            json={
                "readings": SAMPLE_NORMAL,
                "point": "Tandon Uji",
                "mode": "rule_based",
                "record_history": False,
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["engine_mode"], "rule_based")

    def test_07_guardrail_rejects_impossible_and_invalid_values(self) -> None:
        # Nilai di luar rentang fisik wajar
        res_range = self.client.post(
            "/api/screen",
            json={
                "readings": {
                    "ph": 18.5,
                    "turbidity": 1.2,
                    "conductivity": 320,
                    "do": 7.4,
                    "temperature": -12,
                }
            },
        )
        self.assertEqual(res_range.status_code, 400)
        data_range = res_range.get_json()
        self.assertTrue(data_range["guardrail_blocked"])
        self.assertIn("ph", data_range["errors"])
        self.assertIn("temperature", data_range["errors"])

        # Kosong, None, string non-angka, dan boolean
        res_type = self.client.post(
            "/api/screen",
            json={
                "readings": {
                    "ph": "",
                    "turbidity": None,
                    "conductivity": "abc",
                    "do": True,
                    "temperature": 26.5,
                }
            },
        )
        self.assertEqual(res_type.status_code, 400)
        errs = res_type.get_json()["errors"]
        for field in ("ph", "turbidity", "conductivity", "do"):
            self.assertIn(field, errs)

    def test_08_sensor_stuck_and_reset(self) -> None:
        stuck_reading = {
            "ph": 7.15,
            "turbidity": 2.0,
            "conductivity": 390,
            "do": 6.7,
            "temperature": 27.4,
        }
        point = "Test-Stuck-Point"

        for attempt in (1, 2, 3):
            res = self.client.post(
                "/api/screen",
                json={"readings": stuck_reading, "point": point, "record_history": True},
            )
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            if attempt < 3:
                self.assertFalse(data["sensor_stuck"])
            else:
                self.assertTrue(data["sensor_stuck"])
                self.assertGreaterEqual(len(data["stuck_params"]), 2)
                self.assertIn("stuck", data["sop"]["steps"][0].lower())

        # Pastikan reset membersihkan buffer sensor stuck
        reset_res = self.client.post("/api/history/reset", json={"point": point})
        self.assertEqual(reset_res.status_code, 200)

        after_reset = self.client.post(
            "/api/screen",
            json={"readings": stuck_reading, "point": point, "record_history": True},
        )
        self.assertFalse(after_reset.get_json()["sensor_stuck"])

    def test_09_batch_screen(self) -> None:
        empty_res = self.client.post("/api/screen/batch", json={"rows": []})
        self.assertEqual(empty_res.status_code, 400)

        res = self.client.post(
            "/api/screen/batch",
            json={
                "point": "Tandon Batch",
                "rows": [
                    {"timestamp": "08:00", **SAMPLE_NORMAL},
                    {"timestamp": "08:30", "ph": 99, "turbidity": 1.0, "conductivity": 300, "do": 7.0, "temperature": 26},
                ],
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["count"], 2)
        self.assertTrue(data["results"][0]["ok"])
        self.assertEqual(data["results"][0]["label_time"], "08:00")
        self.assertTrue(data["results"][1]["guardrail_blocked"])

    def test_10_iot_ingest(self) -> None:
        res = self.client.post(
            "/api/iot/ingest",
            json={
                "device_id": "ESP32-TEST-01",
                "point": "Tandon IoT",
                "readings": SAMPLE_NORMAL,
            },
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["device_id"], "ESP32-TEST-01")
        self.assertEqual(data["point"], "Tandon IoT")
        self.assertIn("ingested_at", data)

    def test_11_metrics(self) -> None:
        res = self.client.get("/api/metrics")
        self.assertEqual(res.status_code, 200)
        metrics = res.get_json()["metrics"]
        for key in ("isolation_forest", "rule_based"):
            for metric_name in ("pr_auc", "f1_score", "false_alarm_rate"):
                val = metrics[key][metric_name]
                self.assertGreaterEqual(val, 0.0)
                self.assertLessEqual(val, 1.0)
        print(
            f"\n  [Metrics]  IF={metrics['isolation_forest']} | RB={metrics['rule_based']}"
        )

    def test_12_logs_isolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_log = Path(tmpdir) / "audit_logs.json"
            with patch.object(app_module, "AUDIT_LOG_FILE", temp_log):
                bad_res = self.client.post("/api/logs", json={})
                self.assertEqual(bad_res.status_code, 400)

                entry = {
                    "time": "10:00",
                    "point": "Tandon Uji",
                    "operator": "Operator Tes",
                    "status": "NORMAL",
                    "score": 0.12,
                    "action": "Operasi dilanjutkan",
                }
                create_res = self.client.post("/api/logs", json=entry)
                self.assertEqual(create_res.status_code, 201)
                self.assertIn("id", create_res.get_json()["entry"])

                list_res = self.client.get("/api/logs")
                self.assertEqual(list_res.status_code, 200)
                logs = list_res.get_json()["logs"]
                self.assertEqual(len(logs), 1)
                self.assertEqual(logs[0]["operator"], "Operator Tes")


if __name__ == "__main__":
    unittest.main(verbosity=2)