window.WG_API = (() => {
  const CFG = window.WG_CONFIG;
  const localHistory = {}; // point -> riwayat pembacaan terbaru untuk deteksi sensor stuck

  function clamp(v, lo = 0, hi = 1) {
    return Math.max(lo, Math.min(hi, v));
  }

  function sigmoid(x) {
    return 1 / (1 + Math.exp(-Math.max(-20, Math.min(20, x))));
  }

  // Tahap 1 (lokal): Validasi format, kosong/NaN, dan rentang fisik wajar
  function validateLocal(payload) {
    const errors = {};
    const cleaned = {};
    CFG.ORDER.forEach((key) => {
      const m = CFG.PARAMETERS[key];
      const raw = payload[key];
      if (raw === "" || raw === null || raw === undefined) {
        errors[key] = `${m.label} wajib diisi (data kosong diblokir guardrail).`;
        return;
      }
      const num = Number(raw);
      if (!Number.isFinite(num)) {
        errors[key] = `${m.label} harus berupa angka valid.`;
        return;
      }
      if (num < m.physicalMin || num > m.physicalMax) {
        errors[key] = `${m.label} (${num}) di luar rentang fisik wajar (${m.physicalMin}–${m.physicalMax} ${m.unit}).`.trim();
        return;
      }
      cleaned[key] = num;
    });
    return { cleaned, errors };
  }

  // Tahap 2 (lokal): Deteksi pembacaan datar identik 3x berturut-turut
  function checkStuckLocal(point, cleaned, record = true) {
    if (!localHistory[point]) localHistory[point] = [];
    const hist = localHistory[point];
    const stuckParams = [];
    if (hist.length >= 2) {
      const recent = [...hist.slice(-2), cleaned];
      CFG.ORDER.forEach((key) => {
        const uniq = new Set(recent.map((r) => r[key].toFixed(4)));
        if (uniq.size === 1) stuckParams.push(CFG.PARAMETERS[key].label);
      });
    }
    if (record) {
      hist.push({ ...cleaned });
      if (hist.length > 3) hist.shift();
    }
    return { isStuck: stuckParams.length >= 2, stuckParams };
  }

  // Baseline Fallback: Rule-Based Min-Max per parameter tunggal
  function scoreRuleBasedLocal(cleaned) {
    let maxViolation = 0;
    let violations = 0;
    CFG.ORDER.forEach((key) => {
      const val = cleaned[key];
      const m = CFG.PARAMETERS[key];
      const span = Math.max(1e-6, m.safeMax - m.safeMin);
      if (val < m.safeMin) {
        maxViolation = Math.max(maxViolation, (m.safeMin - val) / (span * 0.55));
        violations++;
      } else if (val > m.safeMax) {
        maxViolation = Math.max(maxViolation, (val - m.safeMax) / (span * 0.55));
        violations++;
      }
    });
    if (violations === 0) {
      let near = 0;
      CFG.ORDER.forEach((key) => {
        const m = CFG.PARAMETERS[key];
        const mid = (m.safeMin + m.safeMax) / 2;
        const half = (m.safeMax - m.safeMin) / 2;
        near = Math.max(near, Math.abs(cleaned[key] - mid) / Math.max(1e-6, half));
      });
      return Number(clamp(0.08 + 0.24 * near, 0.05, 0.36).toFixed(2));
    }
    return Number(
      clamp(0.46 + 0.22 * Math.min(1.6, maxViolation) + 0.07 * (violations - 1), 0.46, 0.96).toFixed(2)
    );
  }

  // Perkiraan skor multivariat untuk pembanding di mode offline
  function scoreMultivariateLocal(cleaned) {
    const zs = CFG.ORDER.map((key) => {
      const m = CFG.PARAMETERS[key];
      return Math.abs((cleaned[key] - m.mean) / m.std);
    });
    const rms = Math.sqrt(zs.reduce((s, z) => s + z * z, 0) / zs.length);
    const maxZ = Math.max(...zs);
    const s = sigmoid((0.55 * rms + 0.45 * maxZ - 2.35) / 1.15);
    return Number(clamp(s, 0.04, 0.97).toFixed(2));
  }

  function statusFromScore(score) {
    if (score >= CFG.THRESHOLDS.kritis) return "PERLU CEK (KRITIS)";
    if (score >= CFG.THRESHOLDS.sedang) return "PERLU CEK (SEDANG)";
    return "NORMAL";
  }

  // Tahap 4 (lokal): Hitung kontribusi tiap parameter pemicu
  function computeAttribution(cleaned) {
    let total = 0;
    const list = CFG.ORDER.map((key) => {
      const m = CFG.PARAMETERS[key];
      const val = cleaned[key];
      const z = (val - m.mean) / m.std;
      const outside = val < m.safeMin || val > m.safeMax;
      const raw = Math.abs(z) * (outside ? 1.35 : 1.0);
      total += raw;

      let direction = "ok";
      let arrow = "✓";
      let dirLabel = "normal";
      if (z > 0.85 || val > m.safeMax) {
        direction = "high";
        arrow = "▲";
        dirLabel = "tinggi";
      } else if (z < -0.85 || val < m.safeMin) {
        direction = "low";
        arrow = "▼";
        dirLabel = "rendah";
      }

      return {
        key,
        label: m.label,
        value: val,
        unit: m.unit,
        z_score: Number(z.toFixed(2)),
        outside_safe: outside,
        direction,
        arrow,
        direction_label: dirLabel,
        raw,
      };
    });

    const denom = total || 1;
    return list
      .map(({ raw, ...rest }) => ({
        ...rest,
        contribution_pct: Number(((100 * raw) / denom).toFixed(1)),
      }))
      .sort((a, b) => b.contribution_pct - a.contribution_pct);
  }

  function localScreen(payload, point = "Tandon Utama A", mode = "rule_based", recordHistory = true) {
    const { cleaned, errors } = validateLocal(payload);
    if (Object.keys(errors).length > 0) {
      return {
        ok: false,
        guardrail_blocked: true,
        errors,
        status: "INPUT DITOLAK (GUARDRAIL)",
        message: "Input ditolak guardrail validasi fisik.",
      };
    }

    const { isStuck, stuckParams } = checkStuckLocal(point, cleaned, recordHistory);
    const aiScore = scoreMultivariateLocal(cleaned);
    const rbScore = scoreRuleBasedLocal(cleaned);
    const aiStatus = statusFromScore(aiScore);
    const rbStatus = statusFromScore(rbScore);
    const useFallback = mode === "rule_based";
    const activeScore = useFallback ? rbScore : aiScore;
    const activeStatus = useFallback ? rbStatus : aiStatus;
    const attribution = computeAttribution(cleaned);

    let triggers = [];
    let triggerSummary = "Semua parameter dalam pola wajar.";
    if (activeStatus !== "NORMAL") {
      const abnormal = attribution.filter((a) => a.direction !== "ok");
      const top = abnormal.length ? abnormal.slice(0, 2) : attribution.slice(0, 2);
      triggers = top.map((t) => `${t.label} ${t.direction_label} (${t.arrow})`);
      triggerSummary = triggers.join(" & ");
    }

    const baseSop = CFG.SOP[activeStatus];
    const steps = isStuck
      ? [
          `Terindikasi sensor stuck pada ${stuckParams.join(", ")} (pembacaan datar berulang). Cek kabel & kalibrasi!`,
          ...baseSop.steps,
        ]
      : [...baseSop.steps];

    return {
      ok: true,
      guardrail_blocked: false,
      point,
      engine_mode: useFallback ? "rule_based" : "ai",
      engine_label: useFallback ? "Fallback Rule-Based (Min-Max)" : "Simulasi Lokal (Multivariat)",
      readings: cleaned,
      score: activeScore,
      status: activeStatus,
      sensor_stuck: isStuck,
      stuck_params: stuckParams,
      triggers,
      trigger_summary: triggerSummary,
      attribution,
      sop: {
        headline: baseSop.headline,
        steps,
        recommended_action: baseSop.recommendedAction,
        valve_state: baseSop.valveState,
      },
      comparison: {
        ai_score: aiScore,
        ai_status: aiStatus,
        rule_based_score: rbScore,
        rule_based_status: rbStatus,
        caught_only_by_ai: aiStatus !== "NORMAL" && rbStatus === "NORMAL",
      },
    };
  }

  async function checkHealth() {
    try {
      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), 1600);
      const res = await fetch(`${CFG.API_BASE}/api/health`, { signal: ctrl.signal });
      clearTimeout(t);
      return res.ok;
    } catch (_) {
      return false;
    }
  }

  async function screen(payload, point, forceFallback = false, recordHistory = true) {
    if (forceFallback) {
      return localScreen(payload, point, "rule_based", recordHistory);
    }
    try {
      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), 2500);
      const res = await fetch(`${CFG.API_BASE}/api/screen`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ readings: payload, point, mode: "ai", record_history: recordHistory }),
        signal: ctrl.signal,
      });
      clearTimeout(t);
      return await res.json();
    } catch (_) {
      return localScreen(payload, point, "rule_based", recordHistory);
    }
  }

  async function screenBatch(rows, defaultPoint, forceFallback = false) {
    if (!forceFallback) {
      try {
        const res = await fetch(`${CFG.API_BASE}/api/screen/batch`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ rows, point: defaultPoint, mode: "ai" }),
        });
        if (res.ok) return await res.json();
      } catch (_) {}
    }
    const results = rows.map((row, i) => ({
      ...localScreen(row, row.point || defaultPoint, "rule_based", true),
      row_index: i + 1,
      label_time: row.timestamp || row.waktu || `Baris #${i + 1}`,
    }));
    return { ok: true, results };
  }

  async function fetchMetrics(forceFallback = false) {
    if (!forceFallback) {
      try {
        const res = await fetch(`${CFG.API_BASE}/api/metrics`);
        if (res.ok) {
          const data = await res.json();
          if (data?.metrics) return data.metrics;
        }
      } catch (_) {}
    }
    return {
      dataset_note:
        "Nilai benchmark sintetis (offline). Jalankan backend Python (app.py) untuk metrik langsung scikit-learn.",
      isolation_forest: { pr_auc: 1.0, f1_score: 1.0, false_alarm_rate: 0.0 },
      rule_based: { pr_auc: 0.944, f1_score: 0.71, false_alarm_rate: 0.0 },
    };
  }

  async function saveLogRemote(entry) {
    try {
      await fetch(`${CFG.API_BASE}/api/logs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(entry),
      });
    } catch (_) {}
  }

  async function resetHistory(point) {
    if (point) delete localHistory[point];
    else Object.keys(localHistory).forEach((k) => delete localHistory[k]);
    try {
      await fetch(`${CFG.API_BASE}/api/history/reset`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ point }),
      });
    } catch (_) {}
  }

  return { checkHealth, screen, screenBatch, fetchMetrics, saveLogRemote, resetHistory, localScreen };
})();