/**
 * Zero-dependency pure SVG data visualization helpers.
 */

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * Score distribution histogram (5 score bands).
 */
export function renderHistogramSVG(histogram = []) {
  if (!histogram.length) {
    return `<p class="card-caption">No distribution data available.</p>`;
  }
  const w = 420;
  const h = 190;
  const padL = 28;
  const padR = 14;
  const padT = 22;
  const padB = 34;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;
  const maxVal = Math.max(1, ...histogram.map((b) => b.count));
  const barGap = 14;
  const barW = (innerW - barGap * (histogram.length - 1)) / histogram.length;
  const colors = ["#be123c", "#d97706", "#ca8a04", "#0284c7", "#0f766e"];

  const gridLines = [0, 0.5, 1]
    .map((f) => {
      const y = padT + innerH - f * innerH;
      const val = Math.round(f * maxVal);
      return `
        <line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}"
              stroke="var(--border)" stroke-dasharray="${f === 0 ? "none" : "3 3"}" />
        <text x="${padL - 7}" y="${(y + 4).toFixed(1)}" text-anchor="end"
              fill="var(--ink-muted)" font-size="10.5" font-variant-numeric="tabular-nums">${val}</text>
      `;
    })
    .join("");

  const bars = histogram
    .map((bin, i) => {
      const bh = Math.max(bin.count > 0 ? 6 : 2, (bin.count / maxVal) * innerH);
      const x = padL + i * (barW + barGap);
      const y = padT + innerH - bh;
      const fill = bin.count > 0 ? colors[i] : "var(--border)";
      return `
        <g>
          <title>${escapeHtml(bin.label)}: ${bin.count} candidate(s)</title>
          <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}"
                rx="6" fill="${fill}" opacity="${bin.count > 0 ? "0.92" : "0.4"}" />
          <text x="${(x + barW / 2).toFixed(1)}" y="${(y - 6).toFixed(1)}" text-anchor="middle"
                fill="var(--ink)" font-size="11.5" font-weight="700" font-variant-numeric="tabular-nums">${bin.count}</text>
          <text x="${(x + barW / 2).toFixed(1)}" y="${h - 12}" text-anchor="middle"
                fill="var(--ink-secondary)" font-size="11">${escapeHtml(bin.label)}</text>
        </g>
      `;
    })
    .join("");

  return `<svg class="svg-chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Score distribution histogram">${gridLines}${bars}</svg>`;
}

/**
 * Horizontal skill coverage / gap bar chart.
 */
export function renderSkillGapsSVG(gaps = []) {
  const top = gaps.slice(0, 7);
  if (!top.length) {
    return `<p class="card-caption">No taxonomy skills detected in the Job Description.</p>`;
  }
  const w = 520;
  const rowH = 27;
  const padT = 8;
  const padB = 8;
  const labelW = 148;
  const pctW = 54;
  const trackW = w - labelW - pctW - 14;
  const h = padT + padB + top.length * rowH;

  const rows = top
    .map((g, i) => {
      const y = padT + i * rowH;
      const fillW = Math.max(2, (g.coverage_pct / 100) * trackW);
      const color =
        g.coverage_pct >= 67 ? "var(--ok)" : g.coverage_pct >= 34 ? "var(--accent)" : "var(--danger)";
      const name = g.skill.length > 20 ? g.skill.slice(0, 19) + "…" : g.skill;
      return `
        <g>
          <title>${escapeHtml(g.skill)} (${g.required ? "Required" : "Preferred"}): ${g.matched}/${g.matched + g.missing} (${g.coverage_pct}%)</title>
          <text x="0" y="${y + 16}" fill="${g.required ? "var(--ink)" : "var(--ink-secondary)"}"
                font-size="12" font-weight="${g.required ? "650" : "500"}">
            ${escapeHtml(name)}${g.required ? " *" : ""}
          </text>
          <rect x="${labelW}" y="${y + 6}" width="${trackW}" height="12" rx="6" fill="var(--bg-subtle)" />
          <rect x="${labelW}" y="${y + 6}" width="${fillW.toFixed(1)}" height="12" rx="6" fill="${color}" />
          <text x="${w - 2}" y="${y + 16}" text-anchor="end"
                fill="var(--ink-secondary)" font-size="11.5" font-weight="650" font-variant-numeric="tabular-nums">
            ${Math.round(g.coverage_pct)}%
          </text>
        </g>
      `;
    })
    .join("");

  return `<svg class="svg-chart" viewBox="0 0 ${w} ${h}" role="img" aria-label="Skill coverage chart">${rows}</svg>`;
}

/**
 * 5-axis radar polygon SVG for candidate deep-dive drawer.
 */
export function renderRadarSVG(signals = []) {
  if (!signals.length) return "";
  const size = 210;
  const cx = size / 2;
  const cy = size / 2 + 4;
  const r = 68;
  const n = signals.length;

  const pt = (idx, ratio) => {
    const angle = (Math.PI * 2 * idx) / n - Math.PI / 2;
    return [cx + Math.cos(angle) * r * ratio, cy + Math.sin(angle) * r * ratio];
  };

  const rings = [0.33, 0.66, 1.0]
    .map((ratio) => {
      const coords = signals.map((_, i) => pt(i, ratio).map((v) => v.toFixed(1)).join(",")).join(" ");
      return `<polygon points="${coords}" fill="none" stroke="var(--border-strong)" stroke-width="0.9" opacity="0.7" />`;
    })
    .join("");

  const axes = signals
    .map((sig, i) => {
      const [ex, ey] = pt(i, 1.0);
      const [lx, ly] = pt(i, 1.24);
      const shortLabel = {
        skills: "Skills",
        similarity: "Context",
        experience: "Exp",
        education: "Edu",
        quality: "Impact",
      }[sig.key] || sig.label;
      return `
        <line x1="${cx}" y1="${cy}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}" stroke="var(--border)" stroke-width="0.9" />
        <text x="${lx.toFixed(1)}" y="${(ly + 3.5).toFixed(1)}" text-anchor="middle"
              fill="var(--ink-secondary)" font-size="10.5" font-weight="650">${escapeHtml(shortLabel)}</text>
      `;
    })
    .join("");

  const polyPts = signals
    .map((sig, i) => pt(i, Math.max(0.06, sig.raw_score / 100)).map((v) => v.toFixed(1)).join(","))
    .join(" ");

  const dots = signals
    .map((sig, i) => {
      const [dx, dy] = pt(i, Math.max(0.06, sig.raw_score / 100));
      return `<circle cx="${dx.toFixed(1)}" cy="${dy.toFixed(1)}" r="3.5" fill="var(--accent)"><title>${escapeHtml(sig.label)}: ${sig.raw_score}/100</title></circle>`;
    })
    .join("");

  return `
    <svg viewBox="0 0 ${size} ${size}" width="210" height="210" role="img" aria-label="5-signal candidate radar chart" style="display:block;margin:0 auto;">
      ${rings}${axes}
      <polygon points="${polyPts}" fill="color-mix(in srgb, var(--accent) 22%, transparent)" stroke="var(--accent)" stroke-width="2" />
      ${dots}
    </svg>
  `;
}

/**
 * Candidate x Skill coverage matrix heatmap table.
 */
export function renderHeatmapHTML(matrix, blindMode = false) {
  if (!matrix || !matrix.skills || !matrix.skills.length || !matrix.rows || !matrix.rows.length) {
    return `<p class="card-caption">Matrix will appear when structured JD skills are matched.</p>`;
  }
  const headCols = matrix.skills
    .map((sk) => {
      const short = sk.name.length > 13 ? sk.name.slice(0, 12) + "…" : sk.name;
      return `<th class="${sk.required ? "req-col" : ""}" title="${escapeHtml(sk.name)} (${sk.required ? "Required" : "Preferred"})">${escapeHtml(short)}</th>`;
    })
    .join("");

  const rows = matrix.rows
    .map((row) => {
      const lbl = blindMode ? row.blind_label : row.name;
      const cells = row.cells
        .map(
          (hit, idx) =>
            `<td><div class="hm-cell ${hit ? "hm-hit" : "hm-miss"}" title="${escapeHtml(lbl)} — ${escapeHtml(matrix.skills[idx].name)}: ${hit ? "Matched" : "Missing"}">${hit ? "✓" : "·"}</div></td>`
        )
        .join("");
      return `<tr><th class="row-lbl" title="${escapeHtml(lbl)}">#${row.rank} ${escapeHtml(lbl)}</th>${cells}</tr>`;
    })
    .join("");

  return `<table class="heatmap-table"><thead><tr><th class="row-lbl">Candidate</th>${headCols}</tr></thead><tbody>${rows}</tbody></table>`;
}
