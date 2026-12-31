/**
 * FocusDeskBossScene - Static scene, iron/gold plate, boss artwork, effects & cut-scene.
 * Pure visual layer: no API, no storage, no battle math. Compositor-only (transform/opacity).
 */
(function (root) {
  "use strict";

  const ART = {
    idle: "/assets/boss/idle.webp",
    taunt: "/assets/boss/taunt.webp",
    windup: "/assets/boss/windup.webp",
    attack: "/assets/boss/attack.webp",
    hit: "/assets/boss/hit.webp",
    knockback: "/assets/boss/knockback.webp",
    weakened: "/assets/boss/weakened.webp",
    defeated: "/assets/boss/defeated.webp",
    shadow: "/assets/boss/shadow.webp",
    impact: "/assets/fx/impact.webp",
    slash: "/assets/fx/slash.webp",
    sand: "/assets/fx/sand.webp",
    glow: "/assets/fx/glow.webp",
  };

  const EASE_JOLLY = "cubic-bezier(0.16, 1, 0.3, 1)";
  const EASE_SPRING = "cubic-bezier(0.175, 0.885, 0.32, 1.275)";
  const NG = [-6, 3, -2, 5, -4, 2, 6, -3, 4, -5, 2];
  const LN = [0, -0.055, 0.035, -0.03, 0.05, -0.04, 0.02, -0.025, 0.05, 0, -0.035];
  const VAO = {
    dap: [
      { transform: "scale(2.7) rotate(-14deg)", opacity: 0 },
      { transform: "scale(0.86) rotate(3deg)", opacity: 1, offset: 0.62 },
      { transform: "none" },
    ],
    nay: [
      { transform: "translateY(0.7em) scale(0.2)", opacity: 0 },
      { transform: "translateY(-0.2em) scale(1.22, 1.14)", opacity: 1, offset: 0.6 },
      { transform: "none" },
    ],
  };
  const BONG_SHAPES = {
    to: [
      "0 0 600 170",
      "M34 12C160 3 430 6 562 11C588 13 595 34 592 82C596 132 588 154 558 158C420 167 170 165 40 159C13 156 5 132 8 84C4 36 12 15 34 12Z",
    ],
    nho: [
      "0 0 200 100",
      "M28 11C70 2 140 3 174 12C195 19 198 38 195 54C193 78 183 90 150 94C110 99 62 98 30 91C8 85 3 66 5 48C6 26 12 16 28 11Z",
    ],
  };

  const TOOL_CARDS = [
    {
      id: "shield",
      name: "Khiên",
      tip: "Lần sai kế không mất tim, boss không hồi",
      a: "var(--boss-tool-shield-a)",
      b: "var(--boss-tool-shield-b)",
      svg: '<path d="M24 4l16 6v12c0 11-7 18-16 22C15 40 8 33 8 22V10Z"/><path d="M17 23l5 6 10-12" fill="none"/>',
    },
    {
      id: "hint",
      name: "Gợi ý",
      tip: "Bỏ 2 đáp án sai ở câu này (đúng không đẩy lịch)",
      a: "var(--boss-tool-hint-a)",
      b: "var(--boss-tool-hint-b)",
      svg: '<path d="M24 4a14 14 0 0 1 8 26v5H16v-5A14 14 0 0 1 24 4Z"/><path d="M18 40h12M21 45h6M20 20l4 5 4-5" fill="none"/>',
    },
    {
      id: "double",
      name: "Đòn đôi",
      tip: "Đúng thì sát thương gấp đôi, sai thì mất thẻ",
      a: "var(--boss-tool-double-a)",
      b: "var(--boss-tool-double-b)",
      svg: '<path d="M8 8l8 1 22 24-5 5L10 16ZM40 8l-8 1-22 24 5 5 23-22Z"/><path d="M8 40l6-6M40 40l-6-6"/>',
    },
    {
      id: "swap",
      name: "Đổi câu",
      tip: "Đổi sang câu dự bị khác",
      a: "var(--boss-tool-swap-a)",
      b: "var(--boss-tool-swap-b)",
      svg: '<rect x="6" y="10" width="20" height="28" rx="4"/><rect x="22" y="14" width="20" height="28" rx="4"/><path d="M28 28h9l-4-4M37 28l-4 4" fill="none"/>',
    },
  ];

  const MAJOR_BOSS_SVG = `
    <svg class="boss-major-svg" viewBox="0 0 200 232" stroke="var(--boss-ink)" stroke-width="5" stroke-linejoin="round" aria-hidden="true">
      <path fill="var(--boss-major-cloak)" d="M55 222q4-90 25-122h40q21 32 25 122q-45 14-90 0Z"/>
      <circle cx="100" cy="72" r="46" fill="var(--boss-parchment)" stroke="var(--boss-gold-mid)" stroke-width="10"/>
      <circle cx="100" cy="72" r="46" fill="none" stroke-width="3"/>
      <path fill="none" d="M100 44v28l20 12" stroke-linecap="round"/>
      <path fill="var(--boss-gold-bright)" d="M66 30l6-24 14 16 14-20 14 20 14-16 6 24q-34-12-68 0Z"/>
    </svg>
  `;

  let _hallSvgCache = "";
  let _hallMobileSvgCache = "";

  function isReducedMotion() {
    return Boolean(
      root.matchMedia && root.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  function bossNameOf(kind) {
    return kind === "main" ? "Giám Khảo Đồng Hồ" : "Kẻ Lãng Quên";
  }

  function titleCaseVi(str) {
    return String(str || "")
      .toLocaleLowerCase("vi")
      .replace(/(^|\s)\S/g, (ch) => ch.toLocaleUpperCase("vi"));
  }

  function chu(el, text, { c, s, goc = 1, kieu = "dap", nhip = 26, tre = 0, ms = 250 } = {}) {
    if (!el) return 0;
    const str = String(text || "");
    el.classList.add("boss-chu");
    if (c) el.style.setProperty("--c", c);
    if (s) el.style.setProperty("--s", s);
    el.setAttribute("aria-label", str);
    const calm = isReducedMotion();
    let i = 0;
    const words = str.normalize("NFC").split(" ");
    const nodes = words.flatMap((w, wi) => {
      const W = document.createElement("span");
      W.className = "w";
      W.setAttribute("aria-hidden", "true");
      for (const ch of w) {
        const l = document.createElement("span");
        l.className = "l";
        l.dataset.c = ch;
        l.textContent = ch;
        l.style.cssText = `rotate:${NG[i % 11] * goc}deg;translate:0 ${LN[i % 11] * goc}em`;
        if (!calm && kieu && typeof l.animate === "function") {
          l.animate(VAO[kieu] || VAO.dap, {
            duration: ms,
            delay: tre + i * nhip,
            easing: kieu === "dap" ? "cubic-bezier(0.4, 0, 0.6, 1)" : EASE_JOLLY,
            fill: "backwards",
          });
        }
        W.append(l);
        i++;
      }
      return wi < words.length - 1 ? [W, " "] : [W];
    });
    el.replaceChildren(...nodes);
    return i * nhip + ms + tre;
  }

  function noi(el, text, { nhip = 55, tre = 0 } = {}) {
    if (!el) return;
    const str = String(text || "");
    el.classList.add("boss-loi");
    const calm = isReducedMotion();
    const words = str.split(" ");
    const nodes = words.flatMap((w, i) => {
      const span = document.createElement("span");
      span.textContent = w;
      if (!calm && typeof span.animate === "function") {
        span.animate(
          [
            { transform: "translateY(0.45em) scale(0.7)", opacity: 0 },
            { transform: "translateY(-0.1em) scale(1.06)", opacity: 1, offset: 0.65 },
            { transform: "none" },
          ],
          { duration: 190, delay: tre + i * nhip, easing: EASE_JOLLY, fill: "backwards" }
        );
      }
      return i < words.length - 1 ? [span, " "] : [span];
    });
    el.replaceChildren(...nodes);
  }

  function bong(el, h = "nho") {
    if (!el) return;
    el.classList.add("boss-bong");
    if (el.querySelector(".vo")) return;
    const [v, p] = BONG_SHAPES[h] || BONG_SHAPES.nho;
    el.insertAdjacentHTML(
      "afterbegin",
      `<svg class="vo" viewBox="${v}" preserveAspectRatio="none" aria-hidden="true"><path class="bo" d="${p}"/><path d="${p}"/></svg>` +
        `<svg class="duoi" viewBox="0 0 62 52" aria-hidden="true"><path d="M1 0C8 25 30 41 58 47C45 33 39 19 38 0Z"/><path d="M2 3C10 26 31 41 58 47C46 34 40 20 38.5 3"/></svg>`
    );
  }

  function nhun(el, k = 1) {
    if (isReducedMotion() || !el || typeof el.animate !== "function") return;
    el.animate(
      [
        { transform: "none" },
        { transform: `scale(${1 + 0.035 * k}, ${1 - 0.05 * k})` },
        { transform: `scale(${1 - 0.02 * k}, ${1 + 0.03 * k})` },
        { transform: "none" },
      ],
      { duration: 280, easing: "ease-out" }
    );
  }

  function noPath(n, a, b) {
    return (
      "M" +
      Array.from({ length: n * 2 }, (_, i) => {
        const r = i % 2 ? b * (1 + NG[i % 11] * 0.022) : a * (1 + NG[(i * 3) % 11] * 0.034);
        const g = (i / n / 2) * 6.283 - 1.57;
        return `${(100 + Math.cos(g) * r).toFixed(1)} ${(75 + Math.sin(g) * r * 0.75).toFixed(1)}`;
      }).join("L") +
      "Z"
    );
  }

  function dauSvg(ok) {
    return (
      `<svg class="boss-card-dau" viewBox="0 0 54 54" aria-hidden="true" stroke="var(--boss-ink)" stroke-width="4" stroke-linejoin="round" stroke-linecap="round">` +
      `<path d="M27 4C41 3 51 13 50 27C51 41 40 51 26 50C12 50 3 40 4 26C4 13 14 4 27 4Z" fill="${ok ? "var(--boss-card-ok-border)" : "var(--boss-heart-on)"}"/>` +
      `<path d="${ok ? "M15 28L24 37L40 17" : "M17 17L37 37M37 17L17 37"}" stroke-width="7" fill="none"/></svg>`
    );
  }

  function preloadArt() {
    for (const key of Object.keys(ART)) {
      const img = new Image();
      img.src = ART[key];
    }
  }

  function buildHallSceneMarkup(narrow) {
    if (narrow && _hallMobileSvgCache) return _hallMobileSvgCache;
    if (!narrow && _hallSvgCache) return _hallSvgCache;

    let seed = 7;
    const rand = (a, b) => a + ((seed = (seed * 16807) % 2147483647) / 2147483647) * (b - a);
    const CX = 1150;
    const CY = 330;

    let g = `<defs>
      <linearGradient id="boss-wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0d0b1a"/><stop offset="1" stop-color="#2b1c33"/></linearGradient>
      <radialGradient id="boss-dial"><stop offset="0" stop-color="#ffe2a8"/><stop offset=".55" stop-color="#e08a3c"/><stop offset="1" stop-color="#5a2438"/></radialGradient>
      <radialGradient id="boss-glow"><stop offset="0" stop-color="#ffb457" stop-opacity=".55"/><stop offset="1" stop-color="#ffb457" stop-opacity="0"/></radialGradient>
      <linearGradient id="boss-flr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4a2c3c"/><stop offset="1" stop-color="#100b14"/></linearGradient>
      <linearGradient id="boss-shade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#07050c" stop-opacity=".75"/><stop offset=".6" stop-color="#07050c" stop-opacity="0"/></linearGradient>
    </defs><rect width="1600" height="900" fill="url(#boss-wall)"/>`;

    for (let y = 0; y < 620; y += 62) {
      for (let x = -((y / 62) % 2) * 70; x < 1600; x += 140) {
        g += `<rect x="${x + 3}" y="${y + 3}" width="134" height="56" rx="8" fill="#fff" opacity="${rand(0.008, 0.035).toFixed(3)}"/>`;
      }
    }
    g += `<circle cx="${CX}" cy="${CY}" r="520" fill="url(#boss-glow)"/>`;
    g += `<path d="M${CX - 340} 620V${CY}a340 340 0 0 1 680 0V620Z" fill="#150f22" stroke="#6d4a55" stroke-width="22"/>`;
    g += `<path d="M${CX - 340} 620V${CY}a340 340 0 0 1 680 0V620" fill="none" stroke="#c99a5b" stroke-width="4"/>`;
    g += `<circle cx="${CX}" cy="${CY}" r="268" fill="url(#boss-dial)" stroke="#0b0910" stroke-width="16"/>`;
    g += `<circle cx="${CX}" cy="${CY}" r="236" fill="none" stroke="#3a1c24" stroke-width="5"/>`;

    const numerals = ["XII", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI"];
    numerals.forEach((t, k) => {
      const a = (k * Math.PI) / 6;
      const x = (CX + Math.sin(a) * 204).toFixed(1);
      const y = (CY - Math.cos(a) * 204).toFixed(1);
      g += `<text x="${x}" y="${Number(y) + 13}" text-anchor="middle" font-size="38" font-family="serif" font-weight="700" fill="#3a1c24" transform="rotate(${k * 30} ${x} ${y})">${t}</text>`;
    });

    g += `<path d="M${CX} ${CY}L${CX - 96} ${CY - 116}M${CX} ${CY}L${CX + 150} ${CY - 36}" stroke="#2a121a" stroke-width="15" stroke-linecap="round"/>`;
    g += `<circle cx="${CX}" cy="${CY}" r="20" fill="#2a121a"/>`;
    g += `<path d="M${CX + 60} ${CY - 258}l-22 92 40 44-30 70 12 40M${CX + 56} ${CY - 122}l74 26 30 60M${CX - 250} ${CY + 40}l86 18 34 56-12 60" fill="none" stroke="#1a0c16" stroke-width="5" opacity=".75"/>`;
    g += `<path d="M${CX + 150} ${CY - 222}l64 -10-18 66-40 -12Z" fill="#150f22"/>`;
    g += `<path d="M${CX + 252} ${CY - 286}l52 6-18 46Z" fill="url(#boss-dial)" stroke="#0b0910" stroke-width="5"/>`;

    const shelf = (x0, w) => {
      g += `<rect x="${x0 - 10}" y="40" width="${w + 20}" height="580" fill="#1d1220" stroke="#0b0910" stroke-width="8"/>`;
      for (let y = 150; y <= 610; y += 115) {
        let x = x0 + 4;
        while (x < x0 + w - 18) {
          const bw = rand(16, 34);
          const bh = rand(62, 98);
          const c = ["#7a2f3f", "#2f5966", "#8a6a32", "#4b3a72", "#355c43", "#6b4a3a"][rand(0, 6) | 0];
          const lean = rand(0, 1) < 0.1 ? rand(-12, 12) : 0;
          g += `<g transform="rotate(${lean.toFixed(1)} ${(x + bw / 2).toFixed(1)} ${y})"><rect x="${x.toFixed(1)}" y="${(y - bh).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" rx="3" fill="${c}" stroke="#0b0910" stroke-width="3"/><path d="M${(x + 3).toFixed(1)} ${(y - bh + 14).toFixed(1)}h${(bw - 6).toFixed(1)}M${(x + 3).toFixed(1)} ${y - 16}h${(bw - 6).toFixed(1)}" stroke="#e8c88a" stroke-width="3" opacity=".55"/></g>`;
          x += bw + (rand(0, 1) < 0.12 ? rand(14, 30) : 1);
        }
        g += `<rect x="${x0 - 6}" y="${y}" width="${w + 12}" height="13" fill="#5a3a2c" stroke="#0b0910" stroke-width="3"/>`;
      }
    };
    shelf(20, 190);
    shelf(1520, 180);
    shelf(232, 120);

    g += `<rect y="612" width="1600" height="288" fill="url(#boss-flr)"/><path d="M0 612h1600" stroke="#c99a5b" stroke-width="5"/>`;
    for (let x = -1400; x <= 3800; x += 190) {
      g += `<path d="M${(CX + (x - CX) * 0.3).toFixed(1)} 612L${x} 900" stroke="#0b0910" stroke-width="3" opacity=".7"/>`;
    }
    for (const y of [636, 668, 712, 772, 856]) {
      g += `<path d="M0 ${y}h1600" stroke="#0b0910" stroke-width="3" opacity=".7"/>`;
    }
    g += `<path d="M780 640q90-46 170 0q40 18-30 26h-150q-50-8 10-26ZM1400 660q70-52 170-8v24h-180Z" fill="#c8883f" stroke="#0b0910" stroke-width="4" opacity=".8"/>`;

    for (const [x, y, r, c] of [
      [700, 690, -14, "#7a2f3f"],
      [1460, 720, 18, "#2f5966"],
      [340, 650, 9, "#8a6a32"],
    ]) {
      g += `<g transform="translate(${x} ${y}) rotate(${r})"><rect width="92" height="26" rx="4" fill="${c}" stroke="#0b0910" stroke-width="4"/><rect x="6" y="7" width="82" height="9" fill="#efe0bd"/></g>`;
    }
    for (let i = 0; i < 22; i++) {
      const x = rand(360, 1560).toFixed(1);
      const y = (i < 14 ? rand(60, 540) : rand(650, 800)).toFixed(1);
      g += `<g transform="translate(${x} ${y}) rotate(${rand(-50, 50).toFixed(1)}) scale(${rand(0.5, 1.1).toFixed(2)})" opacity="${rand(0.35, 0.8).toFixed(2)}"><path d="M0 0h34l10 12v40l-20 -4-24 5Z" fill="#efe0bd" stroke="#0b0910" stroke-width="2"/><path d="M8 16h26M8 25h28M8 34h20" stroke="#7d6c55" stroke-width="2.5"/></g>`;
    }
    for (const [x, l] of [
      [430, 170],
      [640, 230],
      [1500, 150],
    ]) {
      g += `<path d="M${x} 0V${l}" stroke="#0b0910" stroke-width="5"/><circle cx="${x}" cy="${l + 34}" r="90" fill="url(#boss-glow)"/><path d="M${x - 22} ${l}h44l-6 12v40l-16 14-16-14v-40Z" fill="#ffd27a" stroke="#0b0910" stroke-width="6"/><path d="M${x} ${l + 12}v40" stroke="#0b0910" stroke-width="3"/>`;
    }
    g += `<rect width="1600" height="900" fill="url(#boss-shade)"/>`;

    _hallSvgCache = `<svg class="boss-scene-svg" viewBox="0 0 1600 900" width="100%" height="100%" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${g}</svg>`;
    _hallMobileSvgCache = `<svg class="boss-scene-svg" viewBox="620 60 900 840" width="100%" height="100%" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${g}</svg>`;
    return narrow ? _hallMobileSvgCache : _hallSvgCache;
  }

  function buildPlateHtml(bossName) {
    const ticks = Array.from(
      { length: 12 },
      (_, k) => `<path d="M56 7v7" stroke="#0b0910" stroke-width="3" transform="rotate(${k * 30} 56 50)"/>`
    ).join("");
    const diamonds = [255, 413, 571]
      .map((x) => `<path d="M${x} 28l8 8-8 8-8-8ZM${x} 58l8 8-8 8-8-8Z"/>`)
      .join("");

    return `
      <svg class="boss-plate-svg" viewBox="0 0 760 96" aria-hidden="true">
        <defs>
          <linearGradient id="boss-iron" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6a6478"/><stop offset=".45" stop-color="#2b2636"/><stop offset="1" stop-color="#141019"/></linearGradient>
          <linearGradient id="boss-gold" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffe9b0"/><stop offset=".5" stop-color="#d09a48"/><stop offset="1" stop-color="#7a4f22"/></linearGradient>
          <linearGradient id="boss-blood" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ff9a78"/><stop offset=".35" stop-color="#e5303f"/><stop offset="1" stop-color="#6e0c28"/></linearGradient>
          <clipPath id="boss-tube"><path d="M96 36H716l14 15-14 15H96Z"/></clipPath>
        </defs>
        <path d="M84 24H722l30 27-30 27H84Z" fill="url(#boss-iron)" stroke="#0b0910" stroke-width="6"/>
        <path d="M90 31H719l22 20-22 20H90Z" fill="url(#boss-gold)" stroke="#0b0910" stroke-width="3"/>
        <g clip-path="url(#boss-tube)">
          <rect x="96" y="36" width="634" height="30" fill="#1c0d14"/>
          <rect id="bossGhostBar" class="boss-hp-ghost" x="96" y="36" width="634" height="30" fill="#ffe0b0"/>
          <g id="bossHpBar" class="boss-hp-fill">
            <rect x="96" y="36" width="634" height="30" fill="url(#boss-blood)"/>
            <rect x="96" y="40" width="634" height="5" rx="2" fill="#fff" opacity=".4"/>
          </g>
        </g>
        <path d="M96 36H716l14 15-14 15H96Z" fill="none" stroke="#0b0910" stroke-width="3"/>
        <g stroke="#0b0910" stroke-width="3" fill="url(#boss-gold)">
          ${diamonds}
          <path d="M748 36l12 15-12 15-9-15Z"/>
        </g>
        <path d="M118 2H430l-14 14 14 14H118Z" fill="#efe0bd" stroke="#0b0910" stroke-width="4"/>
        <text id="bossPlateTitle" x="132" y="24" font-size="21" font-weight="700" fill="#2a1410"></text>
        <text id="bossHpn" x="706" y="24" text-anchor="end" font-size="22" font-weight="700" fill="#ffe9b0" stroke="#0b0910" stroke-width="5" paint-order="stroke"></text>
        <circle cx="56" cy="50" r="46" fill="url(#boss-gold)" stroke="#0b0910" stroke-width="5"/>
        ${ticks}
      </svg>
      <div class="boss-face" id="bossFace" aria-hidden="true"></div>
      <p class="boss-info" id="bossInfo"></p>
    `;
  }

  function buildFigureHtml(kind, bossName) {
    if (kind === "main") {
      return `<div id="bossPoseWrap" class="boss-pose-wrap boss-figure-main boss-pose-idle" aria-label="${bossName}">${MAJOR_BOSS_SVG}</div>`;
    }
    return `<div id="bossPoseWrap" class="boss-pose-wrap boss-figure-minor boss-pose-idle"><img id="bossPoseImg" class="boss-pose-img" src="${ART.idle}" alt="${bossName}" /></div>`;
  }

  function buildToolIconSvg(def) {
    return `<svg viewBox="0 0 48 48" fill="#fff6e0" stroke="#1c120a" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${def.svg}</svg>`;
  }

  function buildHeartsHtml(current, maxHearts) {
    const out = [];
    for (let k = 0; k < maxHearts; k++) {
      const filled = k < current;
      out.push(
        `<svg class="boss-heart-svg${filled ? " is-full" : " is-empty"}" viewBox="0 0 32 32" stroke="#1c120a" stroke-width="3" stroke-linejoin="round" fill="${filled ? "var(--boss-heart-on)" : "var(--boss-heart-off)"}" aria-hidden="true"><path d="M16 28C4 20 3 13 4 10c2-7 10-7 12-1c2-6 10-6 12 1c1 3 0 10-12 18Z"/></svg>`
      );
    }
    return out.join("");
  }

  function buildBattleShellHtml(kind, bossName, battleNumber = 1) {
    const narrow = Boolean(root.matchMedia && root.matchMedia("(max-width: 760px)").matches);
    const dayNum = Math.max(1, Number(battleNumber) || 1) * 15;
    const label = kind === "main" ? `Boss chính · Ngày ${dayNum}` : `Boss phụ · Ngày ${dayNum}`;
    const [qView, qPath] = BONG_SHAPES.to;
    const [sView, sPath] = BONG_SHAPES.nho;
    const tailSvg =
      `<svg class="duoi" viewBox="0 0 62 52" aria-hidden="true"><path d="M1 0C8 25 30 41 58 47C45 33 39 19 38 0Z"/><path d="M2 3C10 26 31 41 58 47C46 34 40 20 38.5 3"/></svg>`;
    const qBong = `<svg class="vo" viewBox="${qView}" preserveAspectRatio="none" aria-hidden="true"><path class="bo" d="${qPath}"/><path d="${qPath}"/></svg>${tailSvg}`;
    const sBong = `<svg class="vo" viewBox="${sView}" preserveAspectRatio="none" aria-hidden="true"><path class="bo" d="${sPath}"/><path d="${sPath}"/></svg>${tailSvg}`;
    return `
      <div class="boss-stage boss-s-hp1 boss-s-t1" id="bossStage">
        <div class="boss-bg" id="bossBg">${buildHallSceneMarkup(narrow)}</div>
        <div class="boss-ring" aria-hidden="true"></div>
        <div class="boss-topbar">
          <div class="boss-plate" id="bossPlate">${buildPlateHtml(bossName)}</div>
          <button type="button" class="boss-leave-btn" id="bossLeaveBtn">Rời trận</button>
        </div>
        <div class="boss-arena-row">
          <div class="boss-say boss-bong" id="bossSay" role="status" aria-live="polite">${sBong}<span class="boss-loi" id="bossSayText"></span></div>
          <div class="boss-debuffs" id="bossDebuffs"></div>
          <div class="boss-actor" id="bossActor">${buildFigureHtml(kind, bossName)}</div>
          <img class="boss-fx" id="bossFx" alt="" aria-hidden="true" />
        </div>
        <div class="boss-question-bubble boss-bong" id="bossQuestion" tabindex="-1">
          ${qBong}
          <div class="boss-question-text" id="bossQuestionText"></div>
          <div class="boss-fuse hidden" id="bossFuse" role="timer" aria-label="Còn 30 giây">
            <div class="boss-time-bar hidden" id="bossTimeBar" aria-hidden="true"></div>
            <div class="boss-fuse-lua" id="bossFuseSpark" aria-hidden="true">
              <svg viewBox="0 0 60 60" stroke="var(--boss-ink)" stroke-width="3.5" stroke-linejoin="round"><path d="M30 2l6 14 13-8-5 15 15 6-15 6 6 14-14-6-6 15-6-15-14 6 6-14-15-6 15-6-5-15 13 8Z" fill="var(--boss-fuse-spark-a)"/><path d="M30 16l4 9 9 4-9 4-4 10-4-10-9-4 9-4Z" fill="var(--boss-fuse-spark-b)" stroke="none"/></svg>
            </div>
          </div>
          <div class="boss-save-alert hidden" id="bossSaveAlert" role="alert"></div>
        </div>
        <div class="boss-hand" id="bossHand"></div>
        <p class="sr-only" id="bossResult" role="status"></p>
        <div class="boss-me" id="bossMe">
          <p class="boss-tip" id="bossTip" aria-live="polite"></p>
          <div class="boss-me-row">
            <div class="boss-buffs" id="bossBuffs"></div>
            <div class="boss-hearts" id="bossHearts" role="img"></div>
          </div>
        </div>
        <div class="boss-danger" id="bossDanger" aria-hidden="true"></div>
        <div class="boss-stamp" id="bossStamp" aria-hidden="true"></div>
        <div class="boss-intro" id="bossIntro" aria-hidden="true">
          <svg class="vet" viewBox="0 0 1000 200" preserveAspectRatio="none" aria-hidden="true"><path d="M0 34C120 14 260 30 420 18C600 8 820 22 1000 8L1000 158C880 176 700 160 520 178C340 190 160 168 0 186Z" fill="var(--boss-ink)"/><path d="M0 46C200 26 460 40 700 26C820 20 920 26 1000 20M0 172C220 158 420 176 640 166C800 158 900 164 1000 148" fill="none" stroke="var(--boss-gold-warm)" stroke-width="5" vector-effect="non-scaling-stroke"/></svg>
          <small>${label}</small>
          <b id="bossIntroName"></b>
        </div>
        <div class="boss-finisher hidden" id="bossFin">
          <img class="boss-fin-img boss-fin-sand" id="bossFinSand" alt="" />
          <div class="boss-fin-shadow" id="bossFinShadow"></div>
          <div class="boss-fin-wind" id="bossFinWind"></div>
          <div class="boss-fin-att" id="bossFinAtt"></div>
          <img class="boss-fin-img boss-fin-slash" id="bossFinSlash" alt="" />
          <img class="boss-fin-img boss-fin-slash2" id="bossFinSlash2" alt="" />
          <img class="boss-fin-img boss-fin-imp" id="bossFinImp" alt="" />
          <div class="boss-fin-name" id="bossFinName"><b id="bossFinTitle"></b></div>
          <svg class="boss-fin-crack" id="bossFinCrack" viewBox="0 0 100 100" preserveAspectRatio="none" stroke="var(--boss-hit-shine)" fill="none" stroke-width=".35" aria-hidden="true"><path d="M50 45L38 30L41 18L28 0M50 45L66 38L71 22L88 8M50 45L70 56L86 55L100 66M50 45L55 66L49 80L57 100M50 45L32 56L18 54L0 70M38 30L20 27L0 14M70 56L74 76L90 100M32 56L28 78L10 100M66 38L84 36L100 26"/></svg>
          <div class="boss-fin-flash" id="bossFinFlash"></div>
          <div class="boss-fin-bar boss-fin-bar-t"></div>
          <div class="boss-fin-bar boss-fin-bar-b"></div>
          <button type="button" class="boss-fin-skip" id="bossFinSkip">Bỏ qua (Esc)</button>
        </div>
        <div class="boss-end hidden" id="bossEnd"></div>
      </div>
    `;
  }

  function setFaceArt(kind) {
    const face = document.getElementById("bossFace");
    if (!face) return;
    if (kind === "main") {
      face.style.backgroundImage = "none";
      face.innerHTML = `<div class="boss-face-major">${MAJOR_BOSS_SVG}</div>`;
    } else {
      face.innerHTML = "";
      face.style.backgroundImage = `url(${ART.idle})`;
    }
  }

  function setPose(kind, poseName) {
    const wrap = document.getElementById("bossPoseWrap");
    if (!wrap) return;
    const valid = ["idle", "taunt", "windup", "attack", "hit", "knockback", "weakened", "defeated"].includes(poseName)
      ? poseName
      : "idle";
    if (kind === "main") {
      const nextCls = `boss-pose-wrap boss-figure-main boss-pose-${valid}`;
      const changed = wrap.className !== nextCls;
      wrap.className = nextCls;
      if (changed && !isReducedMotion() && typeof wrap.animate === "function") {
        wrap.animate(
          [{ transform: "scale(1.06, 0.92)" }, { transform: "scale(1, 1)" }],
          { duration: 220, easing: EASE_SPRING }
        );
      }
      return;
    }
    const img = document.getElementById("bossPoseImg");
    if (!img) return;
    const src = ART[valid] || ART.idle;
    const changed = !img.src.endsWith(src);
    img.src = src;
    if (changed && !isReducedMotion() && typeof img.animate === "function") {
      img.animate(
        [{ transform: "translateX(-50%) scale(1.08, 0.9)" }, { transform: "translateX(-50%)" }],
        { duration: 260, easing: EASE_SPRING }
      );
    }
  }

  function flashFx(fxName, delay = 0) {
    if (isReducedMotion()) return;
    const fx = document.getElementById("bossFx");
    if (!fx || !ART[fxName] || typeof fx.animate !== "function") return;
    fx.src = ART[fxName];
    fx.animate(
      [
        { opacity: 0, transform: "scale(0.4)" },
        { opacity: 1, transform: "scale(1)", offset: 0.35 },
        { opacity: 0, transform: "scale(1.35)" },
      ],
      { duration: 520, delay }
    );
  }

  function popDamage(text, color, opts = {}) {
    const stage = document.getElementById("bossStage");
    if (!stage) return;
    const boss = document.getElementById("bossActor");
    const str = String(text || "");
    const hoi = str[0] === "+";
    const to = Boolean(opts.isCrit);
    const el = document.createElement("div");
    el.className = "boss-dmg boss-so" + (to ? " to" : "");
    if (boss && boss.offsetWidth > 0) {
      el.style.left = `${boss.offsetLeft + boss.offsetWidth * (hoi ? 0.8 : 0.13)}px`;
      el.style.top = `${boss.offsetTop + boss.offsetHeight * (hoi ? 0.3 : 0.31)}px`;
    } else {
      el.style.right = "20vw";
      el.style.top = "26vh";
    }
    if (to) {
      el.innerHTML =
        `<svg class="no" viewBox="0 0 200 150" aria-hidden="true" stroke="var(--boss-ink)" stroke-width="5" stroke-linejoin="round">` +
        `<path d="${noPath(11, 96, 60)}" fill="var(--boss-burst-outer)"/><path d="${noPath(9, 70, 44)}" fill="var(--boss-burst-inner)" stroke="none"/></svg>`;
    }
    const b = document.createElement("b");
    el.append(b);
    stage.append(el);
    chu(b, str, {
      c: hoi ? "var(--boss-heal-fill)" : to ? "var(--boss-shout-c)" : color || "var(--boss-hit-soft)",
      s: hoi ? "var(--boss-heal-shine)" : to ? "var(--boss-win-spark-c)" : "var(--boss-hit-shine)",
      kieu: hoi ? "nay" : "dap",
      nhip: 42,
    });
    if (to) {
      const sub = document.createElement("small");
      el.append(sub);
      const streak = Math.max(1, Number(opts.streak) || 1);
      chu(sub, opts.double ? "Đòn đôi!" : `Liền ${streak} câu!`, {
        c: "var(--boss-shout-cream)",
        s: "var(--boss-hit-shine)",
        kieu: "nay",
        nhip: 14,
        tre: 170,
      });
    }
    if (isReducedMotion() || typeof el.animate !== "function") {
      setTimeout(() => el.remove(), 1000);
      return;
    }
    el.querySelector(".no")?.animate(
      [
        { transform: "scale(0.2) rotate(-30deg)", opacity: 0 },
        { transform: "scale(1.16) rotate(4deg)", opacity: 1, offset: 0.55 },
        { transform: "none" },
      ],
      { duration: 240, easing: EASE_JOLLY }
    );
    const anim = el.animate(
      [
        { transform: "none", opacity: 1 },
        { transform: "translate(-1vw, 3vh) scale(0.95)", opacity: 1, offset: 0.25 },
        {
          transform: `translate(${hoi ? 2 : -7}vw, -13vh) rotate(${hoi ? 8 : -14}deg) scale(0.7)`,
          opacity: 0,
        },
      ],
      { duration: 360, delay: to ? 1000 : 760, easing: "cubic-bezier(0.5, 0, 0.8, 0.5)", fill: "forwards" }
    );
    anim.onfinish = () => el.remove();
  }

  function showStamp(text, color, subText = "") {
    const el = document.getElementById("bossStamp");
    if (!el) return;
    el.getAnimations().forEach((a) => a.cancel());
    const fuse = document.getElementById("bossFuse");
    el.style.top = String(text || "").startsWith("Gỡ") ? "49vh" : fuse && !fuse.classList.contains("hidden") ? "43vh" : "";
    const n = chu(el, text, { c: color, s: "var(--boss-stamp-shine)", nhip: 30 });
    const m = document.createElement("small");
    m.textContent = subText;
    el.append(m);
    if (isReducedMotion() || typeof el.animate !== "function") {
      el.style.opacity = "1";
      setTimeout(() => {
        if (el) el.style.opacity = "0";
      }, 1200);
      return;
    }
    m.animate(
      [
        { opacity: 0, transform: "translateY(-0.6em)" },
        { opacity: 1, transform: "none" },
      ],
      { duration: 180, delay: n * 0.7, fill: "backwards" }
    );
    el.animate(
      [
        { opacity: 1, transform: "none" },
        { opacity: 1, transform: "none", offset: 0.84 },
        { opacity: 0, transform: "translateY(-5vh) scale(0.9)" },
      ],
      { duration: 1500, easing: "linear" }
    );
  }

  function spawnAfterimages(kind, dx, count = 3) {
    if (isReducedMotion() || kind === "main") return;
    const actor = document.getElementById("bossActor");
    const img = document.getElementById("bossPoseImg");
    if (!actor || !img || typeof img.animate !== "function") return;
    for (let k = 1; k <= count; k++) {
      const ghost = img.cloneNode();
      ghost.removeAttribute("id");
      ghost.className = "boss-ghosted";
      actor.prepend(ghost);
      const anim = ghost.animate(
        [
          { transform: "translateX(-50%)", opacity: 0.55 },
          { transform: `translateX(calc(-50% + ${(dx * k) / count}px))`, opacity: 0 },
        ],
        { duration: 300 + k * 90, easing: EASE_JOLLY, fill: "forwards" }
      );
      anim.onfinish = () => ghost.remove();
    }
  }

  function animateActor(transforms, opts) {
    if (isReducedMotion()) return;
    const actor = document.getElementById("bossActor");
    if (!actor || typeof actor.animate !== "function") return;
    actor.animate(
      transforms.map((t) => ({ transform: t })),
      opts
    );
  }

  function animateIdle(kind, idx, isLockedFn, restFn) {
    if (isReducedMotion()) return;
    const mode = idx % 3;
    if (mode === 0) {
      animateActor(
        ["none", "translateY(-4vh) scale(0.97, 1.04)", "translateY(0) scale(1.05, 0.95)", "none"],
        { duration: 520 }
      );
    } else if (mode === 1) {
      animateActor(
        ["none", "translateX(-4vw) rotate(-6deg)", "translateX(-4vw) rotate(-6deg)", "none"],
        { duration: 1100, easing: EASE_JOLLY }
      );
    } else {
      setPose(kind, "windup");
      animateActor(["none", "rotate(5deg)", "rotate(-5deg)", "rotate(4deg)", "none"], { duration: 700 });
      setTimeout(() => {
        if (!isLockedFn()) restFn();
      }, 900);
    }
  }

  function playHitSequence(kind, crit, dmg, narrow, opts = {}) {
    setPose(kind, crit ? "knockback" : "hit");
    flashFx(crit ? "slash" : "impact");
    popDamage(`-${dmg}`, crit ? "var(--boss-shout-c)" : "var(--boss-hit-soft)", {
      isCrit: crit,
      double: opts.double,
      streak: opts.streak,
    });
    animateActor(
      ["none", "translateX(34px) rotate(5deg)", "translateX(-16px)", "translateX(10px)", "none"],
      { duration: 450 }
    );
    spawnAfterimages(kind, narrow ? 60 : 140);
  }

  function playAttackSequence(kind, lostHeart, healedAmount, narrow) {
    if (healedAmount > 0) {
      popDamage(`+${healedAmount}`, "var(--boss-heal-text)");
      flashFx("glow");
    }
    setPose(kind, "attack");
    flashFx("sand", 120);
    if (!isReducedMotion()) {
      const stage = document.getElementById("bossStage"); // a battle opened again has another one
      if (stage && typeof stage.animate === "function") {
        stage.animate(
          [0, -12, 10, -6, 0].map((x) => ({ transform: `translateX(${x}px)` })),
          { duration: 340, delay: 150 }
        );
      }
      animateActor(
        [
          "none",
          "translateX(6vw) scale(0.94)",
          "translateX(6vw) scale(0.94)",
          "translateX(-30vw) scale(1.3) rotate(-9deg)",
          "translateX(-30vw) scale(1.3) rotate(-9deg)",
          "none",
        ],
        { duration: 760, easing: "cubic-bezier(0.7, 0, 0.2, 1)" }
      );
      setTimeout(() => {
        if (!stage?.isConnected) return;
        spawnAfterimages(kind, narrow ? 90 : 260, 4);
        if (lostHeart) {
          flashFx("slash");
          const heartsEl = document.getElementById("bossHearts");
          if (heartsEl && typeof heartsEl.animate === "function") {
            heartsEl.animate(
              [0, -14, 12, -8, 0].map((x) => ({ transform: `translateX(${x}px)` })),
              { duration: 380 }
            );
          }
        }
      }, 330);
    }
  }

  function playTauntSequence(kind) {
    setPose(kind, "taunt");
    flashFx("sand");
    animateActor(
      [
        "none",
        "translateX(-9vw) scale(1.2) rotate(-7deg)",
        "translateX(-9vw) scale(1.2) rotate(-4deg)",
        "translateX(-9vw) scale(1.2) rotate(-7deg)",
        "none",
      ],
      { duration: 1800, easing: EASE_JOLLY }
    );
    if (!isReducedMotion()) {
      const danger = document.getElementById("bossDanger");
      if (danger && typeof danger.animate === "function") {
        danger.animate(
          [{ opacity: 0 }, { opacity: 0.7 }, { opacity: 0.1 }, { opacity: 0.6 }, { opacity: 0 }],
          { duration: 1800 }
        );
      }
    }
  }

  function playIntroBanner(bossName) {
    const intro = document.getElementById("bossIntro");
    const nameEl = document.getElementById("bossIntroName");
    const pretty = titleCaseVi(bossName || "Kẻ Lãng Quên");
    if (nameEl) {
      chu(nameEl, pretty, { nhip: 46, tre: 230, ms: 290 });
    }
    if (isReducedMotion()) return;
    const actor = document.getElementById("bossActor");
    if (actor && typeof actor.animate === "function") {
      actor.animate(
        [
          { transform: "translateY(-90vh)" },
          { transform: "translateY(0) scale(1.12, 0.86)", offset: 0.6 },
          { transform: "none" },
        ],
        { duration: 800, easing: EASE_JOLLY }
      );
    }
    if (intro && typeof intro.animate === "function") {
      intro.getAnimations({ subtree: true }).forEach((a) => a.cancel());
      if (nameEl) chu(nameEl, pretty, { nhip: 46, tre: 230, ms: 290 });
      intro.animate(
        [
          { opacity: 1 },
          { opacity: 1, offset: 0.86 },
          { opacity: 0, transform: "translateY(-3vh)" },
        ],
        { duration: 1900 }
      );
      intro.querySelector(".vet")?.animate(
        [{ transform: "translateX(-104%)" }, { transform: "none" }],
        { duration: 260, easing: EASE_JOLLY }
      );
      intro.querySelector("small")?.animate(
        [{ opacity: 0, transform: "translateX(-6vw)" }, { opacity: 1, transform: "none" }],
        { duration: 240, delay: 150, easing: EASE_JOLLY, fill: "backwards" }
      );
    }
  }

  function startFinisher(kind, onDone, opts = {}) {
    const fin = document.getElementById("bossFin");
    const titleText = kind === "main" ? "NGỪNG ĐỌNG THỜI GIAN" : "XOÁ SẠCH KÝ ỨC";
    if (!fin || isReducedMotion() || typeof fin.animate !== "function") {
      onDone();
      return () => {};
    }

    const titleEl = document.getElementById("bossFinTitle");
    if (titleEl) {
      chu(titleEl, titleText, { kieu: "nay", nhip: 34, tre: 1330 });
    }

    const shadow = document.getElementById("bossFinShadow");
    const wind = document.getElementById("bossFinWind");
    const att = document.getElementById("bossFinAtt");
    if (kind === "main") {
      if (shadow) shadow.innerHTML = MAJOR_BOSS_SVG;
      if (wind) wind.innerHTML = MAJOR_BOSS_SVG;
      if (att) att.innerHTML = MAJOR_BOSS_SVG;
    } else {
      if (shadow) shadow.innerHTML = `<img class="boss-fin-figure-img" src="${ART.shadow}" alt="" />`;
      if (wind) wind.innerHTML = `<img class="boss-fin-figure-img" src="${ART.windup}" alt="" />`;
      if (att) att.innerHTML = `<img class="boss-fin-figure-img" src="${ART.attack}" alt="" />`;
    }

    document.getElementById("bossFinSand").src = ART.sand;
    document.getElementById("bossFinSlash").src = ART.slash;
    document.getElementById("bossFinSlash2").src = ART.slash;
    document.getElementById("bossFinImp").src = ART.impact;

    fin.classList.remove("hidden");
    fin.getAnimations({ subtree: true }).forEach((a) => a.cancel());

    const an = (sel, kf, delay, duration, o = {}) => {
      const el = document.querySelector(sel);
      if (el && typeof el.animate === "function") {
        el.animate(kf, { delay, duration, fill: "forwards", easing: EASE_JOLLY, ...o });
      }
    };

    an("#bossFin", [{ opacity: 0 }, { opacity: 1 }], 0, 250);
    an(".boss-fin-bar-t", [{ transform: "translateY(-100%)" }, { transform: "none" }], 0, 350);
    an(".boss-fin-bar-b", [{ transform: "translateY(100%)" }, { transform: "none" }], 0, 350);
    an("#bossFinWind", [{ opacity: 0, transform: "scale(0.6)" }, { opacity: 1, transform: "scale(1)" }], 150, 500);
    an("#bossFinSand", [{ opacity: 0, transform: "rotate(0) scale(0.4)" }, { opacity: 0.4, transform: "rotate(200deg) scale(1.1)" }], 400, 1500, { easing: "ease-in" });
    an("#bossFinShadow", [{ opacity: 0, transform: "translateY(30vh) scale(0.8)" }, { opacity: 1, transform: "translateX(-14vw)" }], 800, 900);
    an("#bossFinName", [
      { opacity: 0, transform: "translateX(-60vw) skewX(-20deg)" },
      { opacity: 1, transform: "none", offset: 0.25 },
      { opacity: 1, transform: "translateX(2vw)", offset: 0.85 },
      { opacity: 0, transform: "translateX(60vw)" },
    ], 1100, 1300, { easing: "linear" });
    an("#bossFinWind", [{ opacity: 1 }, { opacity: 0 }], 2350, 80);
    an("#bossFinAtt", [{ opacity: 0, transform: "scale(0.7)" }, { opacity: 1, transform: "scale(1.55)" }], 2350, 280, { easing: "cubic-bezier(0.6, 0, 1, 0.6)" });
    an("#bossFinSlash", [
      { opacity: 0, transform: "scale(0.3) rotate(-25deg)" },
      { opacity: 1, transform: "scale(1.2) rotate(-25deg)", offset: 0.4 },
      { opacity: 0, transform: "scale(1.4) rotate(-25deg)" },
    ], 2620, 380);
    an("#bossFinSlash2", [
      { opacity: 0, transform: "scale(0.3) scaleX(-1) rotate(-30deg)" },
      { opacity: 1, transform: "scale(1.2) scaleX(-1) rotate(-30deg)", offset: 0.4 },
      { opacity: 0, transform: "scale(1.4) scaleX(-1) rotate(-30deg)" },
    ], 2760, 380);
    an("#bossFinImp", [
      { opacity: 0, transform: "scale(0.2)" },
      { opacity: 1, transform: "scale(1)", offset: 0.3 },
      { opacity: 0, transform: "scale(1.6)" },
    ], 2950, 500);
    an("#bossFinFlash", [{ opacity: 0 }, { opacity: 1, offset: 0.15 }, { opacity: 0 }], 2950, 500);
    an("#bossFinCrack", [{ opacity: 0 }, { opacity: 1 }], 3050, 60);
    fin.animate(
      [0, -28, 24, -18, 12, 0].map((x) => ({ transform: `translate(${x}px, ${-x / 2}px)` })),
      { delay: 2950, duration: 450, composite: "add" }
    );
    for (const sel of ["#bossFinAtt", "#bossFinShadow", "#bossFinSand", "#bossFinCrack"]) {
      an(sel, [{ opacity: 0 }], 3650, 500, { easing: "ease-in" });
    }

    const timer = setTimeout(onDone, 4300);
    // ketlieu's bang is 0.68 s in; starting at 1940 ms meets the slash at 2620 ms.
    const soundTimer = typeof opts.onKetLieu === "function" ? setTimeout(() => opts.onKetLieu(), 1940) : null;
    return () => {
      clearTimeout(timer);
      clearTimeout(soundTimer);
      fin.getAnimations({ subtree: true }).forEach((a) => a.cancel());
      fin.classList.add("hidden");
    };
  }

  root.FocusDeskBossScene = {
    ART,
    TOOL_CARDS,
    MAJOR_BOSS_SVG,
    EASE_JOLLY,
    EASE_SPRING,
    isReducedMotion,
    bossNameOf,
    titleCaseVi,
    chu,
    noi,
    bong,
    nhun,
    noPath,
    dauSvg,
    preloadArt,
    buildHallSceneMarkup,
    buildToolIconSvg,
    buildHeartsHtml,
    buildBattleShellHtml,
    setFaceArt,
    setPose,
    flashFx,
    popDamage,
    showStamp,
    animateIdle,
    playHitSequence,
    playAttackSequence,
    playTauntSequence,
    playIntroBanner,
    startFinisher,
  };
})(typeof globalThis !== "undefined" ? globalThis : window);
