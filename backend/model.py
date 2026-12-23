"""Mesin screening anomali kualitas air multivariat (Isolation Forest + Rule-Based Fallback)."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, f1_score
from sklearn.preprocessing import StandardScaler

from config import ORDER, PARAMETERS, SOP, THRESHOLDS


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(value)))


def _status_from_score(score: float) -> str:
    if score >= THRESHOLDS["kritis"]:
        return "PERLU CEK (KRITIS)"
    if score >= THRESHOLDS["sedang"]:
        return "PERLU CEK (SEDANG)"
    return "NORMAL"


class WaterGuardEngine:
    """Pipeline validasi fisik, deteksi sensor stuck, Isolation Forest, dan fallback Rule-Based."""

    def __init__(self, random_state: int = 42) -> None:
        self.random_state = random_state
        self.history: dict[str, list[dict[str, float]]] = {}

        # 1. Buat data latih normal sintetis dengan korelasi fisik antarparameter
        x_train = self._generate_normal_samples(n_samples=1200, seed=random_state)

        # 2. Normalisasi skala & latih Isolation Forest
        self.scaler = StandardScaler()
        x_train_scaled = self.scaler.fit_transform(x_train)

        self.model = IsolationForest(
            n_estimators=200,
            max_samples=256,
            contamination=0.02,
            random_state=random_state,
        )
        self.model.fit(x_train_scaled)

        # 3. Titik jangkar distribusi normal untuk kalibrasi skor 0.00–1.00
        normal_raw = -self.model.score_samples(x_train_scaled)
        self.q50 = float(np.percentile(normal_raw, 50))
        self.q99 = float(np.percentile(normal_raw, 99))

        # 4. Evaluasi metrik langsung pada dataset uji sintetis terpisah
        self.metrics = self._evaluate_models(seed=random_state + 81)

    def _generate_normal_samples(self, n_samples: int, seed: int) -> np.ndarray:
        rng = np.random.default_rng(seed)
        means = np.array([PARAMETERS[k]["mean"] for k in ORDER], dtype=float)
        stds = np.array([PARAMETERS[k]["std"] for k in ORDER], dtype=float)

        # Korelasi ringan realistis (mis. suhu/kekeruhan naik -> DO cenderung turun)
        corr = np.array(
            [
                # ph    turb   cond    do    temp
                [1.00, -0.15, -0.15, 0.10, -0.05],
                [-0.15, 1.00, 0.35, -0.30, 0.15],
                [-0.15, 0.35, 1.00, -0.20, 0.20],
                [0.10, -0.30, -0.20, 1.00, -0.35],
                [-0.05, 0.15, 0.20, -0.35, 1.00],
            ],
            dtype=float,
        )
        cov = np.outer(stds, stds) * corr
        samples = rng.multivariate_normal(mean=means, cov=cov, size=n_samples)

        for idx, key in enumerate(ORDER):
            meta = PARAMETERS[key]
            lo = 0.05 if key == "turbidity" else meta["safe_min"]
            hi = meta["safe_max"]
            samples[:, idx] = np.clip(samples[:, idx], lo, hi)
        return samples

    def _row_to_dict(self, row: np.ndarray) -> dict[str, float]:
        return {key: float(row[i]) for i, key in enumerate(ORDER)}

    def validate_readings(self, payload: Any) -> tuple[dict[str, float], dict[str, str]]:
        """Tahap 1: Validasi format, nilai kosong/NaN/bool, dan rentang fisik wajar."""
        if not isinstance(payload, dict):
            return {}, {"_payload": "Data readings harus berupa objek JSON."}

        cleaned: dict[str, float] = {}
        errors: dict[str, str] = {}

        for key in ORDER:
            meta = PARAMETERS[key]
            raw = payload.get(key)

            if raw is None or (isinstance(raw, str) and raw.strip() == ""):
                errors[key] = f"{meta['label']} wajib diisi (data kosong diblokir guardrail)."
                continue

            if isinstance(raw, bool):
                errors[key] = f"{meta['label']} harus berupa angka valid."
                continue

            try:
                num = float(raw)
            except (TypeError, ValueError):
                errors[key] = f"{meta['label']} harus berupa angka valid."
                continue

            if not math.isfinite(num):
                errors[key] = f"{meta['label']} harus berupa angka valid."
                continue

            if num < meta["physical_min"] or num > meta["physical_max"]:
                unit = f" {meta['unit']}" if meta["unit"] else ""
                errors[key] = (
                    f"{meta['label']} ({num:g}) di luar rentang fisik wajar "
                    f"({meta['physical_min']:g}–{meta['physical_max']:g}{unit})."
                )
                continue

            cleaned[key] = num

        return cleaned, errors

    def _check_stuck(
        self, point: str, cleaned: dict[str, float], record_history: bool = True
    ) -> tuple[bool, list[str]]:
        """Tahap 2: Deteksi pembacaan datar identik 3x berturut-turut."""
        hist = self.history.setdefault(point, [])
        stuck_params: list[str] = []

        if len(hist) >= 2:
            recent = hist[-2:] + [cleaned]
            for key in ORDER:
                uniq = {f"{item[key]:.4f}" for item in recent}
                if len(uniq) == 1:
                    stuck_params.append(PARAMETERS[key]["label"])

        if record_history:
            hist.append(dict(cleaned))
            if len(hist) > 3:
                hist.pop(0)

        return len(stuck_params) >= 2, stuck_params

    def score_rule_based(self, cleaned: dict[str, float]) -> float:
        """Baseline Fallback: aturan ambang batas Min-Max per parameter tunggal."""
        max_violation = 0.0
        violations = 0

        for key in ORDER:
            val = cleaned[key]
            meta = PARAMETERS[key]
            span = max(1e-6, meta["safe_max"] - meta["safe_min"])

            if val < meta["safe_min"]:
                max_violation = max(max_violation, (meta["safe_min"] - val) / (span * 0.55))
                violations += 1
            elif val > meta["safe_max"]:
                max_violation = max(max_violation, (val - meta["safe_max"]) / (span * 0.55))
                violations += 1

        if violations == 0:
            near = 0.0
            for key in ORDER:
                meta = PARAMETERS[key]
                mid = (meta["safe_min"] + meta["safe_max"]) / 2.0
                half = max(1e-6, (meta["safe_max"] - meta["safe_min"]) / 2.0)
                near = max(near, abs(cleaned[key] - mid) / half)
            return round(_clamp(0.08 + 0.24 * near, 0.05, 0.36), 2)

        raw_score = 0.46 + 0.22 * min(1.6, max_violation) + 0.07 * (violations - 1)
        return round(_clamp(raw_score, 0.46, 0.96), 2)

    def score_isolation_forest(self, cleaned: dict[str, float]) -> float:
        """Tahap 3: Skor anomali multivariat Isolation Forest terkalibrasi (0.00–1.00)."""
        vec = np.array([[cleaned[k] for k in ORDER]], dtype=float)
        vec_scaled = self.scaler.transform(vec)

        raw_if = -float(self.model.score_samples(vec_scaled)[0])
        denom = max(self.q99 - self.q50, 0.06)
        if_norm = (raw_if - self.q50) / denom

        if if_norm <= 1.0:
            if_score = 0.12 + 0.28 * max(-0.4, if_norm)
        else:
            if_score = 0.40 + 0.32 * (1.0 - math.exp(-0.90 * (if_norm - 1.0)))

        # Koreksi keparahan ekstrem untuk nilai jauh di luar batas distribusi latih
        max_abs_z = max(
            abs((cleaned[k] - PARAMETERS[k]["mean"]) / PARAMETERS[k]["std"]) for k in ORDER
        )
        severity_boost = (
            0.25 * (1.0 - math.exp(-0.40 * (max_abs_z - 3.5))) if max_abs_z > 3.5 else 0.0
        )

        return round(_clamp(if_score + severity_boost, 0.02, 0.98), 2)

    def compute_attribution(self, cleaned: dict[str, float]) -> list[dict[str, Any]]:
        """Tahap 4: Hitung kontribusi dan arah penyimpangan tiap parameter."""
        items: list[dict[str, Any]] = []
        total_raw = 0.0

        for key in ORDER:
            meta = PARAMETERS[key]
            val = cleaned[key]
            z = (val - meta["mean"]) / meta["std"]
            outside = val < meta["safe_min"] or val > meta["safe_max"]
            raw = abs(z) * (1.35 if outside else 1.0)
            total_raw += raw

            if z > 0.85 or val > meta["safe_max"]:
                direction, arrow, dir_label = "high", "▲", "tinggi"
            elif z < -0.85 or val < meta["safe_min"]:
                direction, arrow, dir_label = "low", "▼", "rendah"
            else:
                direction, arrow, dir_label = "ok", "✓", "normal"

            items.append(
                {
                    "key": key,
                    "label": meta["label"],
                    "value": val,
                    "unit": meta["unit"],
                    "z_score": round(z, 2),
                    "outside_safe": outside,
                    "direction": direction,
                    "arrow": arrow,
                    "direction_label": dir_label,
                    "_raw": raw,
                }
            )

        denom = total_raw or 1.0
        result: list[dict[str, Any]] = []
        for item in items:
            raw = item.pop("_raw")
            item["contribution_pct"] = round((100.0 * raw) / denom, 1)
            result.append(item)

        result.sort(key=lambda x: x["contribution_pct"], reverse=True)
        return result

    def screen(
        self,
        payload: Any,
        point: str = "Tandon Utama A",
        mode: str = "ai",
        record_history: bool = True,
    ) -> dict[str, Any]:
        """Jalankan pipeline screening lengkap untuk satu pembacaan sensor."""
        cleaned, errors = self.validate_readings(payload)
        if errors:
            return {
                "ok": False,
                "guardrail_blocked": True,
                "errors": errors,
                "status": "INPUT DITOLAK (GUARDRAIL)",
                "message": "Input ditolak guardrail validasi fisik.",
            }

        is_stuck, stuck_params = self._check_stuck(point, cleaned, record_history)
        ai_score = self.score_isolation_forest(cleaned)
        rb_score = self.score_rule_based(cleaned)
        ai_status = _status_from_score(ai_score)
        rb_status = _status_from_score(rb_score)

        use_fallback = mode == "rule_based"
        active_score = rb_score if use_fallback else ai_score
        active_status = rb_status if use_fallback else ai_status
        attribution = self.compute_attribution(cleaned)

        triggers: list[str] = []
        trigger_summary = "Semua parameter dalam pola wajar."
        if active_status != "NORMAL":
            abnormal = [a for a in attribution if a["direction"] != "ok"]
            top = abnormal[:2] if abnormal else attribution[:2]
            triggers = [f"{t['label']} {t['direction_label']} ({t['arrow']})" for t in top]
            trigger_summary = " & ".join(triggers)

        base_sop = SOP[active_status]
        steps = list(base_sop["steps"])
        if is_stuck:
            steps.insert(
                0,
                f"Terindikasi sensor stuck pada {', '.join(stuck_params)} "
                "(pembacaan datar berulang). Cek kabel & kalibrasi!",
            )

        return {
            "ok": True,
            "guardrail_blocked": False,
            "point": point,
            "engine_mode": "rule_based" if use_fallback else "ai",
            "engine_label": (
                "Fallback Rule-Based (Min-Max)"
                if use_fallback
                else "Isolation Forest (scikit-learn)"
            ),
            "readings": cleaned,
            "score": active_score,
            "status": active_status,
            "sensor_stuck": is_stuck,
            "stuck_params": stuck_params,
            "triggers": triggers,
            "trigger_summary": trigger_summary,
            "attribution": attribution,
            "sop": {
                "headline": base_sop["headline"],
                "steps": steps,
                "recommended_action": base_sop["recommended_action"],
                "valve_state": base_sop["valve_state"],
            },
            "comparison": {
                "ai_score": ai_score,
                "ai_status": ai_status,
                "rule_based_score": rb_score,
                "rule_based_status": rb_status,
                "caught_only_by_ai": ai_status != "NORMAL" and rb_status == "NORMAL",
            },
        }

    def reset_history(self, point: str | None = None) -> None:
        if point:
            self.history.pop(point, None)
        else:
            self.history.clear()

    def _evaluate_models(self, seed: int) -> dict[str, Any]:
        """Bandingkan Isolation Forest vs Rule-Based pada data uji sintetis terpisah."""
        rng = np.random.default_rng(seed)

        normal_test = self._generate_normal_samples(n_samples=160, seed=seed)

        # 35 anomali multivariat halus (tiap angka masih di dalam rentang aman tunggal)
        subtle = np.column_stack(
            [
                rng.uniform(6.52, 6.80, size=35),
                rng.uniform(3.40, 4.75, size=35),
                rng.uniform(580.0, 775.0, size=35),
                rng.uniform(5.08, 5.78, size=35),
                rng.uniform(29.8, 31.8, size=35),
            ]
        )

        # 35 anomali kritis (kekeruhan tinggi + DO rendah, serta asam/salinitas/suhu tinggi)
        crit_turb = np.column_stack(
            [
                rng.normal(7.20, 0.30, size=18),
                rng.uniform(6.50, 22.0, size=18),
                rng.uniform(420.0, 950.0, size=18),
                rng.uniform(1.80, 4.40, size=18),
                rng.uniform(27.0, 34.5, size=18),
            ]
        )
        crit_chem = np.column_stack(
            [
                rng.uniform(4.80, 6.00, size=17),
                rng.uniform(3.50, 11.0, size=17),
                rng.uniform(880.0, 1550.0, size=17),
                rng.uniform(3.20, 5.20, size=17),
                rng.uniform(32.5, 39.0, size=17),
            ]
        )

        x_test = np.vstack([normal_test, subtle, crit_turb, crit_chem])
        y_true = np.array([0] * len(normal_test) + [1] * (len(subtle) + len(crit_turb) + len(crit_chem)))

        if_scores = np.array([self.score_isolation_forest(self._row_to_dict(r)) for r in x_test])
        rb_scores = np.array([self.score_rule_based(self._row_to_dict(r)) for r in x_test])

        thr = THRESHOLDS["sedang"]
        if_preds = (if_scores >= thr).astype(int)
        rb_preds = (rb_scores >= thr).astype(int)

        def _calc(scores: np.ndarray, preds: np.ndarray) -> dict[str, float]:
            fp = int(np.sum((preds == 1) & (y_true == 0)))
            tn = int(np.sum((preds == 0) & (y_true == 0)))
            far = fp / max(fp + tn, 1)
            return {
                "pr_auc": round(float(average_precision_score(y_true, scores)), 3),
                "f1_score": round(float(f1_score(y_true, preds)), 3),
                "false_alarm_rate": round(float(far), 3),
            }

        return {
            "dataset_note": (
                "Evaluasi langsung scikit-learn pada dataset uji sintetis terpisah "
                "(160 normal, 35 anomali multivariat halus, 35 anomali kritis)."
            ),
            "isolation_forest": _calc(if_scores, if_preds),
            "rule_based": _calc(rb_scores, rb_preds),
        }

    def get_metrics(self) -> dict[str, Any]:
        return self.metrics


if __name__ == "__main__":
    engine = WaterGuardEngine()
    print("Metrik Evaluasi:", engine.get_metrics())
    for name, sample in [
        ("normal", {"ph": 7.25, "turbidity": 1.2, "conductivity": 320, "do": 7.4, "temperature": 26.5}),
        ("subtle", {"ph": 6.68, "turbidity": 3.9, "conductivity": 635, "do": 5.35, "temperature": 30.6}),
        ("critical", {"ph": 7.2, "turbidity": 12.5, "conductivity": 480, "do": 3.1, "temperature": 28.4}),
    ]:
        res = engine.screen(sample, record_history=False)
        print(name, "->", res["score"], res["status"], "| pembanding:", res["comparison"])