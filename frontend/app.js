(() => {
  const CFG = window.WG_CONFIG;
  const AUDIO = window.WG_AUDIO;
  const VISUALS = window.WG_VISUALS;
  const API = window.WG_API;

  const STORAGE_LOGS = "wg_logs_v1";
  const STORAGE_THEME = "wg_theme_v1";
  const STORAGE_CTX = "wg_ctx_v1";

  const state = {
    operator: "Budi Santoso",
    point: "Tandon Utama A",
    shift: "Pagi",
    theme: "light",
    activeView: "monitor",
    apiOnline: false,
    forceFallback: false,
    values: {},
    lastResult: null,
    logs: [],
    csvRows: [],
    autoReplayTimer: null,
    toastTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function nowHHMM() {
    const d = new Date();
    return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }

  function useFallback() {
    return state.forceFallback || !state.apiOnline;
  }

  function showToast(msg, ms = 3000) {
    const el = $("toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => el.classList.add("hidden"), ms);
  }

  /* ================= TEMA ================= */
  function applyTheme(theme) {
    state.theme = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", state.theme);
    try {
      localStorage.setItem(STORAGE_THEME, state.theme);
    } catch (_) {}

    const btn = $("btn-theme-toggle");
    if (btn) {
      btn.querySelector(".theme-icon").textContent = state.theme === "dark" ? "☀️" : "🌙";
    }
  }

  function toggleTheme() {
    applyTheme(state.theme === "dark" ? "light" : "dark");
  }

  /* ================= NAVIGASI TAB UTAMA & SUB-TAB ================= */
  function switchView(view) {
    state.activeView = view;
    document.querySelectorAll(".view-pane").forEach((pane) => {
      pane.classList.toggle("active", pane.id === `view-${view}`);
    });
    document.querySelectorAll(".main-nav-btn, .mob-nav-btn").forEach((btn) => {
      const active = btn.dataset.view === view;
      btn.classList.toggle("active", active);
      if (active) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    });
    if (view === "logs") renderLogs();
    if (view === "tools") updateIotPreview();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function switchSubtab(subtab) {
    document.querySelectorAll(".subtab-btn").forEach((btn) => {
      const active = btn.dataset.subtab === subtab;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", String(active));
    });
    document.querySelectorAll(".subtab-pane").forEach((pane) => {
      pane.classList.toggle("active", pane.id === `subtab-${subtab}`);
    });
    if (subtab === "iot") updateIotPreview();
  }

  /* ================= KONTEKS OPERATOR / TITIK / SHIFT ================= */
  function loadContext() {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_CTX) || "null");
      if (saved && typeof saved === "object") {
        if (saved.operator) state.operator = String(saved.operator);
        if (saved.point) state.point = String(saved.point);
        if (saved.shift) state.shift = String(saved.shift);
      }
    } catch (_) {}
  }

  function saveContext() {
    try {
      localStorage.setItem(
        STORAGE_CTX,
        JSON.stringify({ operator: state.operator, point: state.point, shift: state.shift })
      );
    } catch (_) {}
  }

  function updateContextChip() {
    $("ctx-operator").textContent = state.operator;
    $("ctx-point").textContent = state.point;
    $("ctx-shift").textContent = `Shift ${state.shift}`;
    $("station-point-label").textContent = state.point;
    updateIotPreview();
  }

  function openShiftModal() {
    $("checkin-operator").value = state.operator;
    $("checkin-point").value = state.point;
    document.querySelectorAll(".shift-pill").forEach((p) => {
      p.classList.toggle("active", p.dataset.shift === state.shift);
    });
    $("shift-modal").classList.remove("hidden");
    document.body.classList.add("modal-open");
  }

  function closeShiftModal() {
    $("shift-modal").classList.add("hidden");
    document.body.classList.remove("modal-open");
  }

  /* ================= STATUS API & MODE MESIN ================= */
  function updateApiStatusUI() {
    const pill = $("api-status-pill");
    const label = $("api-pill-label");
    const simStatus = $("fallback-sim-status");
    const simBtn = $("btn-fallback-sim");

    pill.classList.remove("online", "fallback");
    if (state.apiOnline && !state.forceFallback) {
      pill.classList.add("online");
      label.textContent = "AI Online";
      if (simStatus) simStatus.textContent = "Terhubung ke Isolation Forest (Flask).";
      if (simBtn) simBtn.textContent = "Uji Mode Fallback";
    } else if (state.apiOnline && state.forceFallback) {
      pill.classList.add("fallback");
      label.textContent = "Fallback";
      if (simStatus) simStatus.textContent = "Simulasi fallback aktif (Rule-Based lokal).";
      if (simBtn) simBtn.textContent = "Kembali ke AI Online";
    } else {
      pill.classList.add("fallback");
      label.textContent = "Offline";
      if (simStatus) simStatus.textContent = "Backend belum aktif — memakai Rule-Based lokal.";
      if (simBtn) simBtn.textContent = "Cek Ulang API";
    }
  }

  async function refreshApiStatus() {
    state.apiOnline = await API.checkHealth();
    updateApiStatusUI();
    await loadMetrics();
    if (state.apiOnline && !state.forceFallback) {
      await runScreening(true, null, false);
    }
  }

  /* ================= INPUT PARAMETER ================= */
  function initDefaultValues() {
    CFG.ORDER.forEach((key) => {
      state.values[key] = CFG.PARAMETERS[key].defaultVal;
    });
  }

  function buildParamInputs() {
    const grid = $("param-inputs-grid");
    grid.innerHTML = CFG.ORDER.map((key) => {
      const m = CFG.PARAMETERS[key];
      const val = state.values[key];
      return `
        <div class="param-card p-${key}" id="card-${key}">
          <div class="param-top">
            <div class="param-title">
              <span>${m.icon}</span>
              <span>${m.label}</span>
              <small>${m.desc}</small>
            </div>
            <span class="param-flag ok" id="flag-${key}">Wajar</span>
          </div>
          <div class="param-controls">
            <input
              type="range"
              id="range-${key}"
              min="${m.sliderMin}"
              max="${m.sliderMax}"
              step="${m.step}"
              value="${val}"
              aria-label="${m.label} slider"
            />
            <div class="num-wrap">
              <input
                type="number"
                id="num-${key}"
                step="any"
                value="${val}"
                aria-label="${m.label} nilai"
              />
              ${m.unit ? `<span class="unit-tag">${m.unit}</span>` : ""}
            </div>
          </div>
          <div class="param-help">
            <span>Aman: ${m.safeMin}–${m.safeMax} ${m.unit}</span>
            <span>Fisik: ${m.physicalMin}–${m.physicalMax}</span>
          </div>
          <div class="param-err-msg hidden" id="err-${key}"></div>
        </div>
      `;
    }).join("");

    CFG.ORDER.forEach((key) => {
      const numEl = $(`num-${key}`);
      const rangeEl = $(`range-${key}`);

      rangeEl.addEventListener("input", () => {
        const v = Number(rangeEl.value);
        state.values[key] = v;
        numEl.value = v;
        clearFieldError(key);
        updateParamFlag(key);
        updateIotPreview();
      });

      numEl.addEventListener("input", () => {
        const raw = numEl.value;
        state.values[key] = raw === "" ? "" : raw;
        const parsed = Number(raw);
        if (raw !== "" && Number.isFinite(parsed)) {
          const m = CFG.PARAMETERS[key];
          rangeEl.value = Math.max(m.sliderMin, Math.min(m.sliderMax, parsed));
        }
        clearFieldError(key);
        updateParamFlag(key);
        updateIotPreview();
      });

      updateParamFlag(key);
    });
  }

  function applyValuesToInputs(vals) {
    CFG.ORDER.forEach((key) => {
      if (!(key in vals)) return;
      const m = CFG.PARAMETERS[key];
      const v = vals[key];
      state.values[key] = v;
      $(`num-${key}`).value = v;
      const parsed = Number(v);
      if (v !== "" && Number.isFinite(parsed)) {
        $(`range-${key}`).value = Math.max(m.sliderMin, Math.min(m.sliderMax, parsed));
      }
      clearFieldError(key);
      updateParamFlag(key);
    });
    clearGuardrailBanner();
    updateIotPreview();
  }

  function updateParamFlag(key) {
    const m = CFG.PARAMETERS[key];
    const flag = $(`flag-${key}`);
    const raw = state.values[key];
    flag.classList.remove("ok", "warn", "bad");

    if (raw === "" || raw === null || raw === undefined) {
      flag.classList.add("bad");
      flag.textContent = "Kosong";
      return;
    }
    const num = Number(raw);
    if (!Number.isFinite(num) || num < m.physicalMin || num > m.physicalMax) {
      flag.classList.add("bad");
      flag.textContent = "Mustahil";
      return;
    }
    if (num < m.safeMin) {
      flag.classList.add("warn");
      flag.textContent = "Rendah ▼";
      return;
    }
    if (num > m.safeMax) {
      flag.classList.add("warn");
      flag.textContent = "Tinggi ▲";
      return;
    }
    flag.classList.add("ok");
    flag.textContent = "Wajar";
  }

  function clearFieldError(key) {
    $(`card-${key}`)?.classList.remove("has-error");
    const errEl = $(`err-${key}`);
    if (errEl) {
      errEl.textContent = "";
      errEl.classList.add("hidden");
    }
  }

  function clearGuardrailBanner() {
    $("guardrail-banner").classList.add("hidden");
    $("guardrail-banner").textContent = "";
    CFG.ORDER.forEach(clearFieldError);
  }

  function showGuardrailErrors(res) {
    const errors = res.errors || {};
    const msgs = Object.values(errors);
    const banner = $("guardrail-banner");
    banner.textContent = `⛔ Guardrail aktif: ${msgs.length ? msgs.join(" ") : res.message}`;
    banner.classList.remove("hidden");

    CFG.ORDER.forEach((key) => {
      if (errors[key]) {
        $(`card-${key}`).classList.add("has-error");
        const errEl = $(`err-${key}`);
        errEl.textContent = errors[key];
        errEl.classList.remove("hidden");
      }
    });

    state.lastResult = null;
    $("engine-badge").textContent = "Diblokir Guardrail";
    $("status-banner").className = "status-banner status-blocked";
    $("status-icon").textContent = "⛔";
    $("status-title").textContent = "INPUT DITOLAK (GUARDRAIL)";
    $("status-subtitle").textContent = res.message || "Perbaiki angka yang tidak valid sebelum screening.";
    $("stuck-chip").classList.add("hidden");
    $("gauge-container").innerHTML = VISUALS.renderGauge(0, "INPUT DITOLAK (GUARDRAIL)");
    $("mini-station-container").innerHTML = VISUALS.renderMiniStation(null, "NORMAL", "monitor", false);
    $("valve-state-label").textContent = "MENUNGGU VALIDASI";
    $("trigger-summary-text").textContent = "Data tidak diproses.";
    $("attribution-bars").innerHTML = "";
    $("sop-headline").textContent = "Perbaiki Pembacaan Input";
    $("sop-steps").innerHTML = `<li>Periksa parameter bertanda merah lalu masukkan angka dalam rentang fisik wajar.</li>`;
    $("btn-confirm-log").disabled = true;

    AUDIO.play("error");
    showToast("⛔ Input ditolak oleh validasi guardrail.");
  }

  /* ================= SCREENING & RENDER ================= */
  function readCurrentPayload() {
    const payload = {};
    CFG.ORDER.forEach((key) => {
      const val = $(`num-${key}`).value;
      payload[key] = val === "" ? "" : val;
    });
    return payload;
  }

  function scrollToResultOnCompact() {
    if (window.innerWidth <= 1024 && state.activeView === "monitor") {
      $("panel-result")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  async function runScreening(silent = false, payloadOverride = null, recordHistory = true) {
    const payload = payloadOverride || readCurrentPayload();
    const res = await API.screen(payload, state.point, useFallback(), recordHistory);

    if (!res || !res.ok || res.guardrail_blocked) {
      showGuardrailErrors(res || { message: "Gagal memproses input.", errors: {} });
      return res;
    }

    clearGuardrailBanner();
    renderResult(res, silent);
    return res;
  }

  function renderResult(res, silent = false) {
    state.lastResult = res;
    $("btn-confirm-log").disabled = false;
    $("engine-badge").textContent = res.engine_label || "Mesin Screening";

    const banner = $("status-banner");
    banner.classList.remove("status-normal", "status-warn", "status-crit", "status-blocked");

    if (res.status === "PERLU CEK (KRITIS)") {
      banner.classList.add("status-crit");
      $("status-icon").textContent = "🚨";
      $("status-subtitle").textContent = "Ditemukan deviasi berat. Tahan katup setelah verifikasi operator.";
      if (!silent) AUDIO.play("crit");
    } else if (res.status === "PERLU CEK (SEDANG)") {
      banner.classList.add("status-warn");
      $("status-icon").textContent = "⚠️";
      $("status-subtitle").textContent = "Ada indikasi penyimpangan ringan. Inspeksi dan pantau ulang.";
      if (!silent) AUDIO.play("warn");
    } else {
      banner.classList.add("status-normal");
      $("status-icon").textContent = "✅";
      $("status-subtitle").textContent = "Lima parameter berada dalam pola wajar. Siap dijalankan.";
      if (!silent) AUDIO.play("normal");
    }

    $("status-title").textContent = res.status;
    $("stuck-chip").classList.toggle("hidden", !res.sensor_stuck);

    $("gauge-container").innerHTML = VISUALS.renderGauge(res.score, res.status);

    const valveState = res.sop?.valve_state || "open";
    $("mini-station-container").innerHTML = VISUALS.renderMiniStation(
      res.readings,
      res.status,
      valveState,
      !!res.sensor_stuck
    );
    $("valve-state-label").textContent =
      valveState === "locked" ? "DITAHAN" : valveState === "monitor" ? "DIPANTAU" : "TERBUKA";

    $("trigger-summary-text").textContent = res.trigger_summary || "Semua parameter wajar.";
    $("attribution-bars").innerHTML = (res.attribution || [])
      .map((item) => {
        const color = CFG.PARAMETERS[item.key]?.color || "#0EA5E9";
        const pct = Math.max(0, Math.min(100, Number(item.contribution_pct) || 0));
        return `
          <div class="attr-row">
            <span>${escapeHtml(item.label)}</span>
            <div class="attr-track">
              <div class="attr-fill" style="width:${pct}%; background:${color};"></div>
            </div>
            <span class="attr-val">${pct.toFixed(1)}% ${escapeHtml(item.arrow || "")}</span>
          </div>
        `;
      })
      .join("");

    $("sop-headline").textContent = res.sop?.headline || "Panduan SOP";
    $("sop-steps").innerHTML = (res.sop?.steps || [])
      .map((s) => `<li>${escapeHtml(s)}</li>`)
      .join("");

    const actionSelect = $("operator-action-select");
    if (res.sop?.recommended_action) {
      const match = [...actionSelect.options].find((o) => o.value === res.sop.recommended_action);
      if (match) actionSelect.value = match.value;
    }
  }

  /* ================= PRATINJAU PEMBANDING DI TAB SIMULATOR ================= */
  function updateSimResultCard(res, label) {
    const statusEl = $("sim-res-status");
    const aiEl = $("sim-res-ai");
    const rbEl = $("sim-res-rb");
    const badgeEl = $("sim-res-badge");
    const noteEl = $("sim-res-note");

    statusEl.className = "sim-res-status";
    badgeEl.classList.add("hidden");

    if (!res || !res.ok || res.guardrail_blocked) {
      statusEl.textContent = `⛔ ${label}: INPUT DITOLAK GUARDRAIL`;
      aiEl.textContent = "Diblokir";
      rbEl.textContent = "Diblokir";
      noteEl.textContent = res?.message || "Angka tidak valid ditolak sebelum diproses model.";
      return;
    }

    const cls =
      res.status === "PERLU CEK (KRITIS)"
        ? "crit"
        : res.status === "PERLU CEK (SEDANG)"
        ? "warn"
        : "ok";
    statusEl.classList.add(cls);
    statusEl.textContent = `${res.status}${res.sensor_stuck ? " • Sensor Stuck" : ""}`;

    const cmp = res.comparison;
    aiEl.textContent = cmp ? `${Number(cmp.ai_score).toFixed(2)} (${cmp.ai_status === "NORMAL" ? "Normal" : "Cek"})` : "-";
    rbEl.textContent = cmp ? `${Number(cmp.rule_based_score).toFixed(2)} (${cmp.rule_based_status === "NORMAL" ? "Normal" : "Cek"})` : "-";

    if (cmp?.caught_only_by_ai) {
      badgeEl.classList.remove("hidden");
      noteEl.textContent = "Tiap parameter lolos batas tunggal Rule-Based, tetapi kombinasi multivariatnya terdeteksi AI.";
    } else {
      noteEl.textContent = res.trigger_summary || "Semua parameter dalam pola wajar.";
    }
  }

  /* ================= RIWAYAT LOG & AUDIT TRAIL ================= */
  function loadLogs() {
    try {
      const raw = localStorage.getItem(STORAGE_LOGS);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) {
          state.logs = parsed;
          return;
        }
      }
    } catch (_) {}
    state.logs = CFG.SEED_LOGS.map((l) => ({ ...l }));
  }

  function saveLogs() {
    try {
      localStorage.setItem(STORAGE_LOGS, JSON.stringify(state.logs));
    } catch (_) {}
  }

  function confirmOperatorLog() {
    if (!state.lastResult || !state.lastResult.ok) {
      showToast("Lakukan screening valid terlebih dahulu.");
      return;
    }
    const r = state.lastResult;
    const entry = {
      id: `log-${Date.now()}`,
      time: nowHHMM(),
      point: state.point,
      shift: state.shift,
      operator: state.operator,
      engine: r.engine_mode === "ai" ? "AI" : "Rule-Based",
      status: r.status,
      score: Number(r.score),
      triggers: r.sensor_stuck
        ? `${r.trigger_summary} [Stuck]`
        : r.trigger_summary || "Semua parameter wajar",
      action: $("operator-action-select").value,
      note: $("operator-note").value.trim() || "-",
    };

    state.logs.unshift(entry);
    saveLogs();
    API.saveLogRemote(entry);

    $("operator-note").value = "";
    renderLogs();
    AUDIO.play("save");
    showToast("✓ Log verifikasi tersimpan di tab Riwayat.");
  }

  function getFilteredLogs() {
    const fStatus = $("filter-status").value;
    const fPoint = $("filter-point").value;
    const q = $("filter-search").value.trim().toLowerCase();

    return state.logs.filter((l) => {
      if (fStatus !== "ALL" && l.status !== fStatus) return false;
      if (fPoint !== "ALL" && l.point !== fPoint) return false;
      if (q) {
        const hay = `${l.point} ${l.operator} ${l.triggers} ${l.action} ${l.note} ${l.status}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderLogs() {
    const total = state.logs.length;
    const normal = state.logs.filter((l) => l.status === "NORMAL").length;
    const alert = total - normal;
    const held = state.logs.filter((l) => (l.action || "").toLowerCase().includes("ditahan")).length;

    $("kpi-total").textContent = total;
    $("kpi-normal").textContent = normal;
    $("kpi-alert").textContent = alert;
    $("kpi-held").textContent = held;
    $("nav-log-count").textContent = total;
    $("mob-log-count").textContent = total;

    $("sparkline-container").innerHTML = VISUALS.renderSparkline(state.logs);

    const rows = getFilteredLogs();
    const tbody = $("audit-tbody");
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-cell muted-text">Belum ada log yang cocok dengan filter.</td></tr>`;
      return;
    }

    tbody.innerHTML = rows
      .map((l) => {
        const spClass =
          l.status === "PERLU CEK (KRITIS)"
            ? "sp-kritis"
            : l.status === "PERLU CEK (SEDANG)"
            ? "sp-sedang"
            : "sp-normal";
        return `
          <tr>
            <td data-label="Waktu" class="mono-cell">${escapeHtml(l.time)}</td>
            <td data-label="Titik / Shift"><div><strong>${escapeHtml(l.point)}</strong><br><small class="muted-text">${escapeHtml(l.operator)} • ${escapeHtml(l.shift)}</small></div></td>
            <td data-label="Mesin">${escapeHtml(l.engine)}</td>
            <td data-label="Status"><span class="status-pill ${spClass}">${escapeHtml(l.status)}</span></td>
            <td data-label="Skor" class="mono-cell">${Number(l.score).toFixed(2)}</td>
            <td data-label="Pemicu">${escapeHtml(l.triggers)}</td>
            <td data-label="Tindakan"><div>${escapeHtml(l.action)}${l.note && l.note !== "-" ? `<br><small class="muted-text">“${escapeHtml(l.note)}”</small>` : ""}</div></td>
          </tr>
        `;
      })
      .join("");
  }

  function exportLogsCsv() {
    if (!state.logs.length) {
      showToast("Tidak ada log untuk diekspor.");
      return;
    }
    const headers = ["time", "point", "shift", "operator", "engine", "status", "score", "triggers", "action", "note"];
    const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [
      headers.join(","),
      ...state.logs.map((l) => headers.map((h) => esc(l[h])).join(",")),
    ];
    downloadText("waterguard-audit-logs.csv", lines.join("\n"), "text/csv;charset=utf-8");
    showToast("⬇ Log diekspor ke CSV.");
  }

  function downloadText(filename, content, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  /* ================= CSV BATCH UPLOAD ================= */
  function parseCsv(text) {
    const clean = text.replace(/^\uFEFF/, "").trim();
    const lines = clean.split(/\r?\n/).filter((ln) => ln.trim());
    if (lines.length < 2) return [];

    const delim = lines[0].includes(";") && !lines[0].includes(",") ? ";" : ",";
    const headers = lines[0].split(delim).map((h) => h.trim().toLowerCase());

    return lines.slice(1).map((line) => {
      const cols = line.split(delim).map((c) => c.trim().replace(/^"|"$/g, ""));
      const obj = {};
      headers.forEach((h, i) => {
        obj[h] = cols[i] ?? "";
      });
      return obj;
    });
  }

  function handleCsvFile(file) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const rows = parseCsv(String(reader.result || ""));
      state.csvRows = rows;
      if (!rows.length) {
        showToast("File CSV kosong atau header tidak valid.");
        return;
      }
      renderCsvPreview(rows);
    };
    reader.readAsText(file);
  }

  function renderCsvPreview(rows) {
    $("csv-preview-wrap").classList.remove("hidden");
    $("csv-row-count").textContent = `${rows.length} baris siap diuji`;
    const cols = ["timestamp", "point", ...CFG.ORDER].filter((c) => rows.some((r) => c in r));
    $("csv-preview-table").querySelector("thead").innerHTML = `<tr>${cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr>`;
    $("csv-preview-table").querySelector("tbody").innerHTML = rows
      .slice(0, 20)
      .map((r) => `<tr>${cols.map((c) => `<td class="mono-cell">${escapeHtml(r[c] ?? "")}</td>`).join("")}</tr>`)
      .join("");
  }

  async function screenCsvRows() {
    if (!state.csvRows.length) return;
    const batch = await API.screenBatch(state.csvRows, state.point, useFallback());
    const results = batch?.results || [];
    let okCount = 0;
    let blockedCount = 0;
    let lastValid = null;

    results.forEach((r) => {
      if (!r || !r.ok || r.guardrail_blocked) {
        blockedCount++;
        return;
      }
      okCount++;
      lastValid = r;
      state.logs.unshift({
        id: `csv-${Date.now()}-${okCount}`,
        time: r.label_time || nowHHMM(),
        point: r.point || state.point,
        shift: state.shift,
        operator: state.operator,
        engine: r.engine_mode === "ai" ? "AI" : "Rule-Based",
        status: r.status,
        score: Number(r.score),
        triggers: r.trigger_summary || "Semua parameter wajar",
        action: `Batch CSV — ${r.sop?.recommended_action || "Menunggu review"}`,
        note: "Impor file CSV",
      });
    });

    if (lastValid) {
      applyValuesToInputs(lastValid.readings);
      renderResult(lastValid, false);
    }
    saveLogs();
    renderLogs();
    showToast(`CSV selesai: ${okCount} valid, ${blockedCount} ditolak guardrail.`);
  }

  function downloadSampleCsv() {
    const sample = [
      "timestamp,point,ph,turbidity,conductivity,do,temperature",
      "08:00,Tandon Utama A,7.25,1.2,320,7.4,26.5",
      "08:30,Tandon Utama A,6.68,3.9,635,5.35,30.6",
      "09:15,Tandon Utama A,7.2,12.5,480,3.1,28.4",
      "09:45,Tandon Distribusi B,7.15,2.0,390,6.7,27.4",
    ].join("\n");
    downloadText("sample_readings.csv", sample, "text/csv;charset=utf-8");
  }

  /* ================= SIMULATOR ================= */
  function buildScenarios() {
    const wrap = $("scenario-list");
    wrap.innerHTML = CFG.SCENARIOS.map(
      (sc) => `
        <button type="button" class="scenario-btn" data-scenario="${sc.id}">
          <div>
            <strong>${escapeHtml(sc.title)}</strong>
            <small>${escapeHtml(sc.desc)}</small>
          </div>
          <span class="scenario-tag" style="background:${sc.tagBg}; color:${sc.tagColor};">
            ${escapeHtml(sc.tag)}
          </span>
        </button>
      `
    ).join("");

    wrap.querySelectorAll(".scenario-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sc = CFG.SCENARIOS.find((s) => s.id === btn.dataset.scenario);
        if (sc) runScenario(sc);
      });
    });
  }

  async function runScenario(sc) {
    applyValuesToInputs(sc.values);
    let res = null;
    const count = sc.repeatCount && sc.repeatCount > 1 ? sc.repeatCount : 1;
    for (let i = 0; i < count; i++) {
      res = await runScreening(i < count - 1, sc.values, true);
    }
    updateSimResultCard(res, sc.title);
    showToast(count > 1 ? `"${sc.title}" dikirim ${count}×.` : `Skenario dijalankan: ${sc.title}`);
    return res;
  }

  function toggleAutoReplay() {
    const btn = $("btn-auto-replay");
    if (state.autoReplayTimer) {
      clearInterval(state.autoReplayTimer);
      state.autoReplayTimer = null;
      btn.textContent = "▶ Putar Skenario Otomatis";
      showToast("Auto replay dihentikan.");
      return;
    }

    let idx = 0;
    btn.textContent = "⏹ Hentikan Auto Replay";
    runScenario(CFG.SCENARIOS[idx++ % CFG.SCENARIOS.length]);
    state.autoReplayTimer = setInterval(() => {
      runScenario(CFG.SCENARIOS[idx++ % CFG.SCENARIOS.length]);
    }, 2800);
  }

  /* ================= IOT ESP32 ================= */
  function buildIotPayload() {
    const readings = {};
    CFG.ORDER.forEach((k) => {
      const num = Number(state.values[k]);
      readings[k] = state.values[k] === "" || !Number.isFinite(num) ? null : num;
    });
    return {
      device_id: "ESP32-TANDON-A-01",
      point: state.point,
      readings,
    };
  }

  function updateIotPreview() {
    const urlEl = $("iot-endpoint-url");
    const jsonEl = $("iot-json-preview");
    if (urlEl) urlEl.textContent = `${CFG.API_BASE}/api/iot/ingest`;
    if (jsonEl) jsonEl.textContent = JSON.stringify(buildIotPayload(), null, 2);
  }

  /* ================= INFO MODEL / METRIK ================= */
  async function loadMetrics() {
    const m = await API.fetchMetrics(useFallback());
    const tbody = $("metrics-tbody");
    const note = $("metrics-note");
    if (!tbody || !m) return;

    const fmt = (v) => (Number.isFinite(Number(v)) ? Number(v).toFixed(3) : "-");
    const fmtPct = (v) => (Number.isFinite(Number(v)) ? `${(Number(v) * 100).toFixed(1)}%` : "-");

    tbody.innerHTML = `
      <tr>
        <td><strong>Isolation Forest (AI)</strong></td>
        <td class="mono-cell">${fmt(m.isolation_forest?.pr_auc)}</td>
        <td class="mono-cell">${fmt(m.isolation_forest?.f1_score)}</td>
        <td class="mono-cell">${fmtPct(m.isolation_forest?.false_alarm_rate)}</td>
        <td>Menangkap anomali multivariat halus antarparameter.</td>
      </tr>
      <tr>
        <td>Rule-Based Min-Max (Baseline)</td>
        <td class="mono-cell">${fmt(m.rule_based?.pr_auc)}</td>
        <td class="mono-cell">${fmt(m.rule_based?.f1_score)}</td>
        <td class="mono-cell">${fmtPct(m.rule_based?.false_alarm_rate)}</td>
        <td>Hanya memeriksa ambang batas tiap parameter secara tunggal.</td>
      </tr>
    `;
    if (note) note.textContent = m.dataset_note || "";
  }

  /* ================= EVENTS & INIT ================= */
  function bindEvents() {
    // Tema & suara
    $("btn-theme-toggle").addEventListener("click", toggleTheme);
    $("btn-audio-toggle").addEventListener("click", () => {
      const muted = AUDIO.toggleMute();
      $("btn-audio-toggle").textContent = muted ? "🔇" : "🔊";
      showToast(muted ? "Suara notifikasi dimatikan." : "Suara notifikasi aktif.");
    });

    // Navigasi utama (desktop/tablet + bottom bar HP)
    document.querySelectorAll(".main-nav-btn, .mob-nav-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });

    // Sub-tab Alat & Info
    document.querySelectorAll(".subtab-btn").forEach((btn) => {
      btn.addEventListener("click", () => switchSubtab(btn.dataset.subtab));
    });

    // Modal shift / operator
    $("btn-change-shift").addEventListener("click", openShiftModal);
    $("btn-close-shift-modal").addEventListener("click", closeShiftModal);
    $("shift-modal").addEventListener("click", (e) => {
      if (e.target.id === "shift-modal") closeShiftModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !$("shift-modal").classList.contains("hidden")) {
        closeShiftModal();
      }
    });
    document.querySelectorAll(".shift-pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        document.querySelectorAll(".shift-pill").forEach((p) => p.classList.remove("active"));
        pill.classList.add("active");
      });
    });
    $("checkin-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.operator = $("checkin-operator").value.trim() || "Operator";
      state.point = $("checkin-point").value;
      const activeShift = document.querySelector(".shift-pill.active");
      if (activeShift) state.shift = activeShift.dataset.shift;
      saveContext();
      updateContextChip();
      closeShiftModal();
      showToast(`Aktif: ${state.point} • Shift ${state.shift}`);
    });

    // Input manual
    $("manual-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await runScreening(false);
      scrollToResultOnCompact();
    });
    $("btn-reset-normal").addEventListener("click", () => {
      const defaults = {};
      CFG.ORDER.forEach((k) => (defaults[k] = CFG.PARAMETERS[k].defaultVal));
      applyValuesToInputs(defaults);
      runScreening(false, defaults);
    });

    // HITL & Riwayat log
    $("btn-confirm-log").addEventListener("click", confirmOperatorLog);
    $("btn-export-csv").addEventListener("click", exportLogsCsv);
    $("btn-clear-logs").addEventListener("click", () => {
      if (!confirm("Hapus seluruh riwayat log di browser?")) return;
      state.logs = [];
      saveLogs();
      renderLogs();
      showToast("Riwayat log dikosongkan.");
    });
    $("filter-status").addEventListener("change", renderLogs);
    $("filter-point").addEventListener("change", renderLogs);
    $("filter-search").addEventListener("input", renderLogs);

    // Simulator & toggle uji fallback
    $("btn-auto-replay").addEventListener("click", toggleAutoReplay);
    $("btn-reset-stuck").addEventListener("click", async () => {
      await API.resetHistory(state.point);
      showToast(`Buffer sensor stuck untuk ${state.point} direset.`);
    });
    $("btn-open-monitor").addEventListener("click", () => switchView("monitor"));
    $("btn-fallback-sim").addEventListener("click", async () => {
      if (state.apiOnline) {
        state.forceFallback = !state.forceFallback;
        updateApiStatusUI();
        await loadMetrics();
        await runScreening(true, null, false);
        showToast(
          state.forceFallback
            ? "Simulasi mode fallback (Rule-Based) aktif."
            : "Kembali menggunakan Isolation Forest (Python)."
        );
      } else {
        showToast("Mengecek ulang koneksi API backend...");
        await refreshApiStatus();
      }
    });

    // CSV
    const dz = $("csv-dropzone");
    const fileInput = $("csv-file-input");
    $("btn-pick-csv").addEventListener("click", () => fileInput.click());
    $("btn-download-sample-csv").addEventListener("click", downloadSampleCsv);
    fileInput.addEventListener("change", () => handleCsvFile(fileInput.files[0]));
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("dragover");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
      handleCsvFile(e.dataTransfer.files[0]);
    });
    $("btn-screen-csv").addEventListener("click", screenCsvRows);

    // IoT
    $("btn-simulate-iot").addEventListener("click", async () => {
      const res = await runScreening(false);
      updateSimResultCard(res, "Payload ESP32");
      if (res?.ok) showToast("📡 Simulasi payload ESP32 berhasil diproses.");
    });
    $("btn-copy-iot").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(JSON.stringify(buildIotPayload(), null, 2));
        showToast("📋 JSON ESP32 disalin.");
      } catch (_) {
        showToast("Gagal menyalin otomatis — blok & salin manual.");
      }
    });
  }

  function init() {
    try {
      const savedTheme = localStorage.getItem(STORAGE_THEME);
      if (savedTheme) state.theme = savedTheme;
    } catch (_) {}
    applyTheme(state.theme);

    loadContext();
    initDefaultValues();
    buildParamInputs();
    buildScenarios();
    loadLogs();
    renderLogs();
    updateContextChip();
    bindEvents();
    runScreening(true, null, false);
    refreshApiStatus();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();