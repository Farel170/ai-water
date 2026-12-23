window.WG_VISUALS = (() => {
  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function escapeXml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderGauge(score, status) {
    const safeScore = Number.isFinite(score) ? clamp(score, 0, 1) : 0;
    const angleDeg = -90 + safeScore * 180;
    const isBlocked = status === "INPUT DITOLAK (GUARDRAIL)";

    const color =
      status === "PERLU CEK (KRITIS)"
        ? "#E11D48"
        : status === "PERLU CEK (SEDANG)"
        ? "#F59E0B"
        : isBlocked
        ? "#64748B"
        : "#10B981";

    const riskTxt =
      status === "PERLU CEK (KRITIS)"
        ? "Risiko Tinggi"
        : status === "PERLU CEK (SEDANG)"
        ? "Risiko Sedang"
        : isBlocked
        ? "Diblokir"
        : "Risiko Rendah";

    return `
      <svg viewBox="0 0 220 132" width="100%" style="max-width:215px; display:block;" aria-label="Skor Anomali ${safeScore.toFixed(2)}">
        <!-- Segmen sesuai ambang: Hijau (0–0.43), Amber (0.47–0.68), Merah (0.72–1.00) -->
        <path d="M 24 108 A 86 86 0 0 1 91.2 24.1" fill="none" stroke="#10B981" stroke-width="17" stroke-linecap="round" opacity="0.9"/>
        <path d="M 101.9 22.4 A 86 86 0 0 1 156.1 35.4" fill="none" stroke="#F59E0B" stroke-width="17" stroke-linecap="round" opacity="0.9"/>
        <path d="M 164.8 41.7 A 86 86 0 0 1 196 108" fill="none" stroke="#F43F5E" stroke-width="17" stroke-linecap="round" opacity="0.9"/>

        <!-- Jarum penunjuk -->
        <g transform="translate(110,108) rotate(${angleDeg})">
          <line x1="0" y1="0" x2="0" y2="-66" stroke="var(--text-main)" stroke-width="5" stroke-linecap="round"/>
          <circle cx="0" cy="0" r="9" fill="var(--text-main)"/>
          <circle cx="0" cy="0" r="4" fill="#FFFFFF"/>
        </g>

        <text x="110" y="90" text-anchor="middle" font-family="JetBrains Mono, monospace" font-weight="700" font-size="25" fill="${color}">
          ${isBlocked ? "N/A" : safeScore.toFixed(2)}
        </text>
        <text x="110" y="126" text-anchor="middle" font-family="Nunito, sans-serif" font-weight="900" font-size="12.5" fill="var(--text-muted)">
          SKOR ANOMALI • ${riskTxt}
        </text>
      </svg>`;
  }

  function renderMiniStation(readings, status, valveState, isStuck) {
    const turb = readings?.turbidity ?? 1.2;
    const doVal = readings?.do ?? 7.4;
    const temp = readings?.temperature ?? 26.5;

    // Warna air berubah sesuai kekeruhan & status
    let waterColor = "#22D3EE";
    let waterTop = "#A5F3FC";
    if (turb >= 9 || status === "PERLU CEK (KRITIS)") {
      waterColor = "#B45309";
      waterTop = "#F59E0B";
    } else if (turb >= 3.5 || status === "PERLU CEK (SEDANG)") {
      waterColor = "#14B8A6";
      waterTop = "#FDE68A";
    }

    // Jumlah gelembung oksigen berdasarkan nilai DO
    const showBubble2 = doVal >= 4.5;
    const showBubble3 = doVal >= 6.5;

    // Tinggi merkuri termometer
    const tempPct = clamp((temp - 15) / 25, 0.1, 1);
    const mercuryH = Math.round(tempPct * 46);
    const mercuryY = 88 - mercuryH;

    // Status katup & animasi aliran pipa
    const valveColor =
      valveState === "locked" ? "#E11D48" : valveState === "monitor" ? "#F59E0B" : "#10B981";
    const flowDash = valveState === "locked" ? "none" : "6 6";
    const flowClass = valveState === "locked" ? "" : "pipe-flow";

    return `
      <svg viewBox="0 0 260 135" width="100%" style="max-width:255px; display:block;" aria-label="Mini Station Tandon Air">
        <!-- Lantai taman -->
        <rect x="12" y="108" width="236" height="18" rx="9" fill="#4ADE80" stroke="#16A34A" stroke-width="2"/>
        <circle cx="26" cy="107" r="10" fill="#22C55E"/>
        <circle cx="234" cy="107" r="9" fill="#22C55E"/>

        <!-- Termometer mini -->
        <rect x="22" y="34" width="14" height="64" rx="7" fill="#FFFFFF" stroke="#64748B" stroke-width="2.2"/>
        <rect x="25.5" y="${mercuryY}" width="7" height="${mercuryH}" rx="3.5" fill="#F43F5E"/>
        <circle cx="29" cy="96" r="10" fill="#F43F5E" stroke="#9F1239" stroke-width="2"/>

        <!-- Tangki tandon air -->
        <rect x="52" y="24" width="96" height="84" rx="18" fill="#E0F2FE" stroke="#0284C7" stroke-width="4"/>
        <rect x="56" y="48" width="88" height="56" rx="14" fill="${waterColor}" opacity="0.9"/>
        <path d="M58,50 Q80,43 100,50 T142,50" fill="none" stroke="${waterTop}" stroke-width="3.5" stroke-linecap="round"/>

        <!-- Gelembung oksigen DO -->
        <circle cx="76" cy="92" r="3.5" fill="#FFFFFF" opacity="0.75" class="bubble"/>
        ${showBubble2 ? `<circle cx="102" cy="96" r="4" fill="#FFFFFF" opacity="0.8" class="bubble bubble-b2"/>` : ""}
        ${showBubble3 ? `<circle cx="126" cy="91" r="3" fill="#FFFFFF" opacity="0.8" class="bubble bubble-b3"/>` : ""}

        <!-- Atap tandon -->
        <path d="M44,28 Q100,0 156,28 Z" fill="#F97316" stroke="#C2410C" stroke-width="3" stroke-linejoin="round"/>

        <!-- Badge sensor stuck -->
        ${
          isStuck
            ? `<rect x="74" y="59" width="52" height="19" rx="6" fill="#7C2D12"/>
               <text x="100" y="72" text-anchor="middle" font-size="9.5" font-weight="900" fill="#FEF3C7">STUCK!</text>`
            : ""
        }

        <!-- Pipa distribusi & aliran -->
        <path d="M148,78 L228,78" stroke="#64748B" stroke-width="14" stroke-linecap="round"/>
        <path d="M148,78 L228,78" stroke="${waterColor}" stroke-width="7" stroke-dasharray="${flowDash}" class="${flowClass}" stroke-linecap="round"/>

        <!-- Katup distribusi -->
        <g transform="translate(188,78)">
          <rect x="-15" y="-15" width="30" height="30" rx="8" fill="${valveColor}" stroke="#0F172A" stroke-width="2.5"/>
          <line x1="0" y1="-22" x2="0" y2="-15" stroke="#0F172A" stroke-width="4"/>
          <line x1="-13" y1="-24" x2="13" y2="-24" stroke="${valveColor}" stroke-width="5" stroke-linecap="round"/>
          <text x="0" y="4" text-anchor="middle" font-size="11" font-weight="900" fill="#FFFFFF">
            ${valveState === "locked" ? "✕" : valveState === "monitor" ? "!" : "✓"}
          </text>
        </g>

        <!-- Lampu status pompa -->
        <circle cx="228" cy="78" r="9" fill="${valveColor}" stroke="#FFFFFF" stroke-width="2.5"/>
      </svg>`;
  }

  function renderSparkline(logs) {
    const data = [...(logs || [])].slice(0, 14).reverse();
    if (data.length === 0) {
      return `<p class="muted-text" style="margin:0;">Belum ada data log untuk digambar.</p>`;
    }

    const W = 720;
    const H = 128;
    const padX = 28;
    const padY = 18;
    const plotW = W - padX * 2;
    const plotH = H - padY * 2;

    const xAt = (i) => (data.length === 1 ? W / 2 : padX + (i / (data.length - 1)) * plotW);
    const yAt = (s) => padY + (1 - clamp(Number(s) || 0, 0, 1)) * plotH;

    const pts = data.map((d, i) => `${xAt(i).toFixed(1)},${yAt(d.score).toFixed(1)}`).join(" ");
    const yWarn = yAt(0.45);
    const yCrit = yAt(0.7);

    const dots = data
      .map((d, i) => {
        const sc = Number(d.score) || 0;
        const c = sc >= 0.7 ? "#F43F5E" : sc >= 0.45 ? "#F59E0B" : "#10B981";
        return `
          <g>
            <circle cx="${xAt(i)}" cy="${yAt(sc)}" r="5.5" fill="${c}" stroke="#FFFFFF" stroke-width="2">
              <title>${escapeXml(d.time)} | ${escapeXml(d.point)} | Skor ${sc.toFixed(2)} (${escapeXml(d.status)})</title>
            </circle>
            <text x="${xAt(i)}" y="${H - 2}" text-anchor="middle" font-size="9.5" fill="var(--text-muted)" font-family="JetBrains Mono, monospace">
              ${escapeXml(d.time)}
            </text>
          </g>`;
      })
      .join("");

    return `
      <svg viewBox="0 0 ${W} ${H}" width="100%" style="display:block; max-height:135px;">
        <line x1="${padX}" y1="${yCrit}" x2="${W - padX}" y2="${yCrit}" stroke="#F43F5E" stroke-width="1.3" stroke-dasharray="5 5" opacity="0.7"/>
        <line x1="${padX}" y1="${yWarn}" x2="${W - padX}" y2="${yWarn}" stroke="#F59E0B" stroke-width="1.3" stroke-dasharray="5 5" opacity="0.7"/>
        ${data.length > 1 ? `<polyline fill="none" stroke="#0EA5E9" stroke-width="3" stroke-linejoin="round" stroke-linecap="round" points="${pts}"/>` : ""}
        ${dots}
      </svg>`;
  }

  return { renderGauge, renderMiniStation, renderSparkline };
})();