window.WG_AUDIO = (() => {
  let muted = false;
  let ctx = null;

  function getCtx() {
    if (!ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) ctx = new AC();
    }
    if (ctx && ctx.state === "suspended") {
      ctx.resume().catch(() => {});
    }
    return ctx;
  }

  function beep(freq, startOffset, duration, type = "sine", gainPeak = 0.08) {
    const ac = getCtx();
    if (!ac) return;
    const osc = ac.createOscillator();
    const gain = ac.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, ac.currentTime + startOffset);
    gain.gain.setValueAtTime(0.0001, ac.currentTime + startOffset);
    gain.gain.exponentialRampToValueAtTime(gainPeak, ac.currentTime + startOffset + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + startOffset + duration);
    osc.connect(gain);
    gain.connect(ac.destination);
    osc.start(ac.currentTime + startOffset);
    osc.stop(ac.currentTime + startOffset + duration + 0.02);
  }

  return {
    isMuted: () => muted,
    toggleMute: () => {
      muted = !muted;
      return muted;
    },
    play: (kind) => {
      if (muted) return;
      try {
        if (kind === "normal") {
          beep(523.25, 0, 0.14);
          beep(659.25, 0.11, 0.18);
        } else if (kind === "warn") {
          beep(440, 0, 0.16, "triangle", 0.09);
          beep(392, 0.15, 0.2, "triangle", 0.09);
        } else if (kind === "crit") {
          beep(330, 0, 0.15, "sawtooth", 0.055);
          beep(262, 0.15, 0.22, "sawtooth", 0.055);
        } else if (kind === "save") {
          beep(587.33, 0, 0.11);
          beep(783.99, 0.09, 0.16);
        } else if (kind === "error") {
          beep(210, 0, 0.2, "square", 0.04);
        }
      } catch (_) {}
    },
  };
})();