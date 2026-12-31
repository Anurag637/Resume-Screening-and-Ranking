/**
 * TalentRank Pro SaaS (v3) — Interactive SPA Controller
 */

import { api } from "./api.js";
import {
  renderHeatmapHTML,
  renderHistogramSVG,
  renderRadarSVG,
  renderSkillGapsSVG,
} from "./charts.js";
import { createSaasController } from "./saas.js";

const SIGNAL_META = [
  { key: "skills", label: "Skills Match", segClass: "seg-skills", color: "#0f766e" },
  { key: "similarity", label: "Contextual Fit", segClass: "seg-similarity", color: "#0284c7" },
  { key: "experience", label: "Experience", segClass: "seg-experience", color: "#d97706" },
  { key: "education", label: "Education & Certs", segClass: "seg-education", color: "#6366f1" },
  { key: "quality", label: "Profile Impact", segClass: "seg-quality", color: "#10b981" },
];

const DEFAULT_PRESETS = {
  balanced: { skills: 40, similarity: 25, experience: 15, education: 10, quality: 10 },
  skills_first: { skills: 55, similarity: 20, experience: 12, education: 5, quality: 8 },
  experience_first: { skills: 28, similarity: 22, experience: 35, education: 7, quality: 8 },
  academic: { skills: 25, similarity: 22, experience: 10, education: 33, quality: 10 },
};

const state = {
  activeView: "landing",
  user: null,
  plans: [],
  billingEnabled: false,
  devPlanSwitch: false,
  isSandbox: false,
  presets: DEFAULT_PRESETS,
  templates: [],
  runs: [],
  currentRun: null,
  selectedFiles: [],
  pastedResumes: [],
  studioWeights: { ...DEFAULT_PRESETS.balanced },
  reweightDraft: { ...DEFAULT_PRESETS.balanced },
  compareIds: new Set(),
  aiEnabled: false,
  taxonomyCount: 0,
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function toast(msg, kind = "info") {
  const container = $("#toast-container");
  while (container.children.length >= 2) container.firstElementChild.remove();
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 220ms";
    setTimeout(() => el.remove(), 230);
  }, 3600);
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(iso) {
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function normalizeWeights(w) {
  const total = Object.values(w).reduce((a, b) => a + Number(b || 0), 0);
  if (total <= 0) return { skills: 40, similarity: 25, experience: 15, education: 10, quality: 10 };
  const out = {};
  for (const s of SIGNAL_META) {
    out[s.key] = Math.round(((Number(w[s.key] || 0) / total) * 100) * 10) / 10;
  }
  return out;
}

function scoreColor(score) {
  if (score >= 78) return "var(--ok)";
  if (score >= 60) return "var(--info)";
  if (score >= 42) return "var(--warn)";
  return "var(--danger)";
}

function verdictClass(verdict) {
  if (verdict === "Strong Match") return "verdict-strong";
  if (verdict === "Good Fit") return "verdict-good";
  if (verdict === "Potential") return "verdict-potential";
  return "verdict-low";
}

function redactLocalText(text, cand) {
  let out = String(text || "")
    .replace(/\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b/g, "[REDACTED EMAIL]")
    .replace(/(?:https?:\/\/)?(?:www\.)?linkedin\.com\/in\/[A-Za-z0-9\-_%]+\/?/gi, "[REDACTED PROFILE]")
    .replace(/(?:https?:\/\/)?(?:www\.)?github\.com\/[A-Za-z0-9\-_.]+\/?/gi, "[REDACTED REPO]")
    .replace(/https?:\/\/[^\s<>()\[\],"']+/gi, "[REDACTED URL]")
    .replace(/(?:(?:\+|00)\d{1,3}[\s.\-]?)?(?:\(?\d{2,4}\)?[\s.\-]?)?\d{3,5}[\s.\-]?\d{4,5}\b/g, "[REDACTED PHONE]");
  if (cand.profile?.contact?.location) {
    const le = cand.profile.contact.location.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    out = out.replace(new RegExp(le, "gi"), "[REDACTED LOCATION]");
  }
  if (cand.candidate_name && cand.candidate_name.toLowerCase() !== "unknown candidate") {
    const escaped = cand.candidate_name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    out = out.replace(new RegExp(escaped, "gi"), "[REDACTED NAME]");
    for (const part of cand.candidate_name.split(/\s+/)) {
      if (part.length >= 3) {
        const pe = part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        out = out.replace(new RegExp(`\\b${pe}\\b`, "gi"), "[REDACTED]");
      }
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// Theme Toggle & Dialog Fallbacks
// ---------------------------------------------------------------------------

function initThemeToggle() {
  const meta = $('meta[name="color-scheme"]');
  $("#theme-toggle").addEventListener("click", () => {
    const osScheme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    let stored = null;
    try { stored = localStorage.getItem("color-scheme"); } catch {}
    const rendered = stored === "dark" || stored === "light" ? stored : osScheme;
    const target = rendered === "dark" ? "light" : "dark";
    try {
      if (target === osScheme) {
        localStorage.removeItem("color-scheme");
        meta.content = "light dark";
      } else {
        localStorage.setItem("color-scheme", target);
        meta.content = target;
      }
    } catch {
      meta.content = target;
    }
  });
  window.addEventListener("storage", (e) => {
    if (e.key === "color-scheme") meta.content = e.newValue || "light dark";
  });
}

function initDialogFallbacks() {
  if ("closedBy" in HTMLDialogElement.prototype) return;
  const outside = (e, dlg) => {
    const r = dlg.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  for (const dlg of $$('dialog[closedby="any"]')) {
    let pressedOutside = false;
    dlg.addEventListener("pointerdown", (e) => { pressedOutside = outside(e, dlg); });
    dlg.addEventListener("pointerup", (e) => { if (pressedOutside && outside(e, dlg)) dlg.close(); });
  }
}

async function confirmDialog(title, message, okLabel = "Delete") {
  const dlg = $("#confirm-dialog");
  $("#confirm-title").textContent = title;
  $("#confirm-message").textContent = message;
  $("#confirm-ok-btn").textContent = okLabel;
  dlg.returnValue = "";
  dlg.showModal();
  return new Promise((resolve) => {
    dlg.addEventListener(
      "close",
      () => {
        const val = dlg.returnValue;
        dlg.returnValue = "";
        resolve(val === "confirm");
      },
      { once: true }
    );
  });
}

// ---------------------------------------------------------------------------
// Navigation
// ---------------------------------------------------------------------------

let saas = null;

function switchView(viewName) {
  if (!state.user && viewName !== "landing" && !(viewName === "results" && state.isSandbox)) {
    saas?.openAuth("login");
    return;
  }
  state.activeView = viewName;
  for (const tab of $$("#app-nav-tabs .nav-tab")) {
    const active = tab.dataset.nav === viewName;
    tab.classList.toggle("active", active);
    if (active) tab.setAttribute("aria-current", "page");
    else tab.removeAttribute("aria-current");
  }
  for (const panel of $$(".view-panel")) {
    panel.hidden = panel.id !== `view-${viewName}`;
  }
  updateHeaderIndicators();
  window.scrollTo({ top: 0, behavior: "instant" });
  if (state.user) {
    if (viewName === "history") loadHistory();
    if (viewName === "templates") loadTemplates();
    if (viewName === "settings") saas?.renderSettings();
  }
}

function updateHeaderIndicators() {
  const run = state.currentRun;
  const resultsBadge = $("#nav-results-badge");
  if (run && state.user) {
    resultsBadge.textContent = run.candidates.length;
    resultsBadge.hidden = false;
  } else {
    resultsBadge.hidden = true;
  }
  $("#header-blind-pill").hidden = !(run && run.blind_mode && state.activeView === "results");
  $("#sandbox-banner").hidden = !state.isSandbox;
}

// ---------------------------------------------------------------------------
// Sandbox Demo (Guest or Logged-in Preview)
// ---------------------------------------------------------------------------

async function launchPublicSandbox() {
  try {
    const run = await api.demoScreen("tpl-fullstack-sr", false);
    state.currentRun = run;
    state.isSandbox = !state.user;
    state.reweightDraft = { ...run.weights };
    state.compareIds.clear();
    renderResults();
    switchView("results");
    toast("Sandbox loaded with 6 diverse sample resumes.", "success");
  } catch (err) {
    toast(err.message || "Could not launch sandbox demo.", "error");
  }
}

// ---------------------------------------------------------------------------
// View 1: Studio
// ---------------------------------------------------------------------------

function renderSliders(containerId, weights, onChange, barId = null) {
  const container = $(containerId);
  const norm = normalizeWeights(weights);
  container.innerHTML = SIGNAL_META.map(
    (s) => `
      <div class="slider-item">
        <div class="slider-head">
          <label for="${containerId.slice(1)}-${s.key}">${esc(s.label)}</label>
          <span class="slider-val" data-val-for="${s.key}">${norm[s.key].toFixed(0)}%</span>
        </div>
        <input id="${containerId.slice(1)}-${s.key}" type="range" min="0" max="100" step="1"
               value="${Math.round(weights[s.key])}" data-weight-key="${s.key}">
      </div>
    `
  ).join("");

  const syncVisuals = () => {
    const n = normalizeWeights(weights);
    for (const s of SIGNAL_META) {
      const lbl = container.querySelector(`[data-val-for="${s.key}"]`);
      if (lbl) lbl.textContent = `${n[s.key].toFixed(0)}%`;
    }
    if (barId) {
      $(barId).innerHTML = SIGNAL_META.map(
        (s) => `<div class="weight-seg ${s.segClass}" style="flex:${Math.max(0.5, n[s.key])}"></div>`
      ).join("");
    }
  };
  syncVisuals();

  for (const input of $$("input[type=range]", container)) {
    input.addEventListener("input", (e) => {
      weights[e.target.dataset.weightKey] = Number(e.target.value);
      syncVisuals();
      onChange?.(weights);
    });
  }
}

let jdDebounce = null;
function scheduleJdAnalyze() {
  const text = $("#jd-textarea").value;
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  $("#jd-word-count").textContent = `${words} word${words === 1 ? "" : "s"}`;
  clearTimeout(jdDebounce);
  if (text.trim().length < 20) {
    $("#jd-live-preview").innerHTML =
      `<div style="font-size:12.5px;color:var(--ink-muted);">Paste at least 20 characters to see live skill, experience, and degree extraction.</div>`;
    return;
  }
  jdDebounce = setTimeout(async () => {
    try {
      const res = await api.analyzeSkills(text, "jd", $("#job-title-input").value);
      const reqChips = res.required_skills.length
        ? res.required_skills.map((s) => `<span class="chip chip-req">${esc(s)}</span>`).join("")
        : `<span style="font-size:12px;color:var(--ink-muted);">None detected yet</span>`;
      const prefChips = res.preferred_skills
        .map((s) => `<span class="chip chip-pref">${esc(s)}</span>`)
        .join("");
      $("#jd-live-preview").innerHTML = `
        <div class="jd-meta-row">
          <span class="meta-pill"><strong>Role:</strong> ${esc(res.title)}</span>
          ${res.min_years_experience ? `<span class="meta-pill"><strong>Exp:</strong> ${res.min_years_experience}+ yrs</span>` : ""}
          ${res.required_education !== "none" ? `<span class="meta-pill"><strong>Edu:</strong> ${esc(res.required_education_label)}</span>` : ""}
          <span class="meta-pill"><strong>Skills:</strong> ${res.all_skills.length}</span>
        </div>
        <div>
          <div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:var(--ink-muted);margin-bottom:5px;">Required Skills</div>
          <div class="chip-group">${reqChips}</div>
        </div>
        ${prefChips ? `<div><div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:var(--ink-muted);margin-bottom:5px;">Preferred / Bonus</div><div class="chip-group">${prefChips}</div></div>` : ""}
      `;
    } catch {}
  }, 260);
}

function renderFileList() {
  const list = $("#file-list");
  const items = [];
  state.selectedFiles.forEach((file, idx) => {
    const ext = file.name.includes(".") ? file.name.split(".").pop().toLowerCase() : "file";
    items.push(`
      <div class="file-chip">
        <div class="file-chip-info">
          <span class="file-ext">${esc(ext)}</span>
          <span class="file-chip-name" title="${esc(file.name)}">${esc(file.name)}</span>
          <span class="file-chip-meta">${formatBytes(file.size)}</span>
        </div>
        <button type="button" class="icon-btn" style="width:26px;height:26px;" data-rm-file="${idx}" aria-label="Remove ${esc(file.name)}">&times;</button>
      </div>
    `);
  });
  state.pastedResumes.forEach((pr, idx) => {
    items.push(`
      <div class="file-chip">
        <div class="file-chip-info">
          <span class="file-ext">txt</span>
          <span class="file-chip-name" title="${esc(pr.name)}">${esc(pr.name)} (pasted)</span>
          <span class="file-chip-meta">${pr.text.split(/\s+/).length} words</span>
        </div>
        <button type="button" class="icon-btn" style="width:26px;height:26px;" data-rm-paste="${idx}" aria-label="Remove ${esc(pr.name)}">&times;</button>
      </div>
    `);
  });
  list.innerHTML = items.join("");
  for (const btn of $$("[data-rm-file]", list)) {
    btn.addEventListener("click", () => {
      state.selectedFiles.splice(Number(btn.dataset.rmFile), 1);
      renderFileList();
    });
  }
  for (const btn of $$("[data-rm-paste]", list)) {
    btn.addEventListener("click", () => {
      state.pastedResumes.splice(Number(btn.dataset.rmPaste), 1);
      renderFileList();
    });
  }
}

function addFiles(fileList) {
  const allowed = [".pdf", ".docx", ".txt", ".md"];
  let rejected = 0;
  for (const f of fileList) {
    const ext = "." + (f.name.split(".").pop() || "").toLowerCase();
    if (!allowed.includes(ext)) { rejected++; continue; }
    if (!state.selectedFiles.some((x) => x.name === f.name && x.size === f.size)) {
      state.selectedFiles.push(f);
    }
  }
  if (rejected) toast(`Skipped ${rejected} unsupported file(s). Use PDF, DOCX, TXT, or MD.`, "error");
  renderFileList();
}

async function runScreening({ demo = false } = {}) {
  if (!state.user) {
    saas.openAuth("login");
    return;
  }
  if (demo) {
    if (!state.templates.length) await loadTemplates();
    const first = state.templates[0];
    if (first) {
      $("#jd-textarea").value = first.description;
      $("#job-title-input").value = first.title;
      $("#run-title-input").value = `${first.title} — Demo Run`;
      state.studioWeights = { ...first.default_weights };
      renderSliders("#studio-sliders", state.studioWeights, () => {}, "#studio-weight-bar");
      scheduleJdAnalyze();
    }
    $("#use-samples-checkbox").checked = true;
  }

  const jdText = $("#jd-textarea").value.trim();
  if (jdText.length < 20) {
    toast("Please enter a Job Description (at least 20 characters).", "error");
    $("#jd-textarea").focus();
    return;
  }
  const useSamples = $("#use-samples-checkbox").checked;
  if (!useSamples && state.selectedFiles.length === 0 && state.pastedResumes.length === 0) {
    toast("Upload resumes, paste text, or enable the 6-resume sample pack.", "error");
    return;
  }

  const btn = $("#btn-run-screening");
  const orig = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner" aria-hidden="true"></span> Analyzing &amp; Ranking…`;

  try {
    const fd = new FormData();
    fd.append("job_description", jdText);
    fd.append("job_title", $("#job-title-input").value.trim());
    fd.append("run_title", $("#run-title-input").value.trim());
    fd.append("weights_json", JSON.stringify(state.studioWeights));
    fd.append("blind_mode", String($("#studio-blind-checkbox").checked));
    fd.append("use_samples", String(useSamples));
    fd.append("save_run", "true");
    if (state.pastedResumes.length) fd.append("pasted_resumes", JSON.stringify(state.pastedResumes));
    for (const file of state.selectedFiles) fd.append("files", file);

    const run = await api.screen(fd);
    state.currentRun = run;
    state.isSandbox = false;
    state.reweightDraft = { ...run.weights };
    state.compareIds.clear();
    toast(`Ranked ${run.candidates.length} candidate(s) successfully.`, "success");
    await loadHistoryCount();
    renderResults();
    switchView("results");
  } catch (err) {
    if (err.status !== 402) toast(err.message || "Screening failed.", "error");
  } finally {
    btn.disabled = false;
    btn.innerHTML = orig;
  }
}

// ---------------------------------------------------------------------------
// View 2: Results & Analytics
// ---------------------------------------------------------------------------

function renderResults() {
  const run = state.currentRun;
  $("#results-empty").hidden = !!run;
  $("#results-content").hidden = !run;
  updateHeaderIndicators();
  if (!run) return;

  const a = run.analytics;
  $("#results-heading").textContent = run.job_title;
  $("#results-meta").textContent =
    `${run.title} • Screened ${formatDate(run.created_at)} • ${run.candidates.length} candidate(s)` +
    (run.blind_mode ? " • Blind Mode ON (PII Redacted)" : "");
  $("#results-blind-toggle").checked = !!run.blind_mode;
  $("#reweight-panel").hidden = state.isSandbox;
  $("#btn-export-trigger").hidden = state.isSandbox;
  $("#btn-compare-selected").hidden = state.isSandbox;

  const banner = $("#failed-files-banner");
  if (run.failed_files && run.failed_files.length) {
    banner.hidden = false;
    banner.innerHTML =
      `<strong>${run.failed_files.length} file(s) could not be parsed:</strong> ` +
      run.failed_files.map((f) => `${esc(f.filename)} (${esc(f.error)})`).join(" &middot; ");
  } else {
    banner.hidden = true;
  }

  const topGap = a?.skill_gaps?.[0];
  $("#kpi-grid").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Screened Pool</div>
      <div class="kpi-value">${a?.total_candidates ?? run.candidates.length}</div>
      <div class="kpi-foot">${(a?.status_counts?.shortlisted || 0) + (a?.status_counts?.interview || 0)} shortlisted / interview</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Strong Matches</div>
      <div class="kpi-value" style="color:var(--ok);">${a?.strong_matches ?? 0}</div>
      <div class="kpi-foot">${a?.good_fits ?? 0} good fit &middot; ${a?.potential_matches ?? 0} potential</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Average Score</div>
      <div class="kpi-value" style="color:var(--accent);">${(a?.avg_score ?? 0).toFixed(1)}</div>
      <div class="kpi-foot">Median ${(a?.median_score ?? 0).toFixed(1)} &middot; Top ${(a?.top_score ?? 0).toFixed(1)}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Widest Skill Gap</div>
      <div class="kpi-value" style="font-size:20px;color:var(--danger);padding-top:4px;">${topGap ? esc(topGap.skill) : "None"}</div>
      <div class="kpi-foot">${topGap ? `${topGap.coverage_pct}% coverage (${topGap.missing} missing)` : "All skills well covered"}</div>
    </div>
  `;

  $("#chart-histogram").innerHTML = renderHistogramSVG(a?.score_histogram || []);
  $("#chart-skill-gaps").innerHTML = renderSkillGapsSVG(a?.skill_gaps || []);
  $("#chart-heatmap").innerHTML = renderHeatmapHTML(a?.skill_matrix, run.blind_mode);

  const normPct = normalizeWeights(run.weights);
  $("#reweight-summary-badge").textContent =
    `S ${Math.round(normPct.skills)} · C ${Math.round(normPct.similarity)} · E ${Math.round(normPct.experience)}`;
  renderSliders("#reweight-sliders", state.reweightDraft, () => {});
  renderCandidateRows();
  syncCompareButton();
}

function getFilteredCandidates() {
  const run = state.currentRun;
  if (!run) return [];
  const q = ($("#results-search").value || "").trim().toLowerCase();
  const tier = $("#filter-verdict").value;
  const status = $("#filter-status").value;

  return run.candidates.filter((c) => {
    if (tier !== "all" && c.verdict !== tier) return false;
    if (status !== "all" && c.status !== status) return false;
    if (q) {
      const display = run.blind_mode ? c.blind_label : `${c.candidate_name} ${c.filename}`;
      const hay = `${display} ${c.profile.skills.join(" ")} ${c.verdict} ${c.summary_line}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function renderCandidateRows() {
  const run = state.currentRun;
  if (!run) return;
  const tbody = $("#candidates-tbody");
  const filtered = getFilteredCandidates();
  const reqTotal = run.jd_analysis.required_skills.length;
  $("#results-showing-count").textContent = `Showing ${filtered.length} of ${run.candidates.length}`;

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;padding:28px;color:var(--ink-muted);">No candidates match your current search/filter.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((c) => {
      const name = run.blind_mode ? c.blind_label : c.candidate_name;
      const sub = run.blind_mode ? `${c.profile.word_count} words · PII redacted` : c.filename;
      const reqPct = reqTotal > 0 ? Math.round((c.matched_required_skills.length / reqTotal) * 100) : 0;
      const expVal = c.profile.years_experience;
      const dupChip = c.profile.is_duplicate_of
        ? ` <span class="chip chip-warn" style="font-size:10px;padding:1px 6px;">Duplicate</span>`
        : "";
      const checked = state.compareIds.has(c.id) ? "checked" : "";

      return `
        <tr data-cand-id="${esc(c.id)}">
          <td><input type="checkbox" class="compare-check" data-cid="${esc(c.id)}" ${checked} ${state.isSandbox ? "disabled" : ""} aria-label="Select ${esc(name)} for comparison"></td>
          <td data-value="${c.rank}"><span class="rank-pill ${c.rank === 1 ? "top-1" : ""}">#${c.rank}</span></td>
          <th scope="row" data-value="${esc(name)}">
            <button type="button" class="cand-name-btn" data-open-cand="${esc(c.id)}">${esc(name)}</button>${dupChip}
            <div class="cand-sub" title="${esc(sub)}">${esc(sub)}</div>
          </th>
          <td data-value="${c.score}">
            <div class="score-cell">
              <span class="score-num" style="color:${scoreColor(c.score)}">${c.score.toFixed(1)}</span>
              <span class="mini-bar" aria-hidden="true">
                <span class="mini-bar-fill" style="display:block;width:${Math.min(100, c.score)}%;background:${scoreColor(c.score)};"></span>
              </span>
            </div>
          </td>
          <td data-value="${esc(c.verdict)}"><span class="verdict-badge ${verdictClass(c.verdict)}">${esc(c.verdict)}</span></td>
          <td data-value="${reqPct}" class="tabular">${reqTotal > 0 ? `<strong>${c.matched_required_skills.length}/${reqTotal}</strong> <span style="color:var(--ink-muted);font-size:12px;">(${reqPct}%)</span>` : "—"}</td>
          <td data-value="${expVal ?? -1}" class="tabular">${expVal !== null && expVal !== undefined ? `${expVal.toFixed(1)} yrs` : "—"}</td>
          <td>
            <select class="status-select" data-status-cid="${esc(c.id)}" ${state.isSandbox ? "disabled" : ""} aria-label="Pipeline status for ${esc(name)}">
              <option value="new" ${c.status === "new" ? "selected" : ""}>New</option>
              <option value="shortlisted" ${c.status === "shortlisted" ? "selected" : ""}>Shortlisted</option>
              <option value="interview" ${c.status === "interview" ? "selected" : ""}>Interview</option>
              <option value="rejected" ${c.status === "rejected" ? "selected" : ""}>Rejected</option>
            </select>
          </td>
          <td><button type="button" class="btn btn-sm" data-open-cand="${esc(c.id)}">Inspect</button></td>
        </tr>
      `;
    })
    .join("");

  for (const btn of $$("[data-open-cand]", tbody)) {
    btn.addEventListener("click", () => openCandidateDrawer(btn.dataset.openCand));
  }
  for (const chk of $$(".compare-check", tbody)) {
    chk.addEventListener("change", () => {
      const id = chk.dataset.cid;
      if (chk.checked) {
        if (state.compareIds.size >= 4) { chk.checked = false; toast("Compare up to 4 candidates at once.", "error"); return; }
        state.compareIds.add(id);
      } else {
        state.compareIds.delete(id);
      }
      syncCompareButton();
    });
  }
  for (const sel of $$("[data-status-cid]", tbody)) {
    sel.addEventListener("change", async () => {
      if (state.isSandbox) return;
      const cid = sel.dataset.statusCid;
      try {
        await api.updateCandidate(run.id, cid, { status: sel.value });
        const cand = run.candidates.find((x) => x.id === cid);
        if (cand) cand.status = sel.value;
        toast(`Status updated to ${sel.value}.`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }
}

function syncCompareButton() {
  $("#compare-count").textContent = state.compareIds.size;
  $("#btn-compare-selected").disabled = state.compareIds.size < 2;
}

function sortTableBy(button) {
  const table = $("#candidates-table");
  const tbody = $("#candidates-tbody");
  const th = button.closest("th");
  const dir = th.getAttribute("aria-sort") === "ascending" ? "descending" : "ascending";
  for (const h of table.tHead.rows[0].cells) h.removeAttribute("aria-sort");
  th.setAttribute("aria-sort", dir);

  const index = th.cellIndex;
  const type = th.dataset.type || "text";
  const factor = dir === "ascending" ? 1 : -1;
  const rows = [...tbody.rows].filter((r) => r.dataset.candId);
  const val = (r) => r.cells[index].dataset.value ?? r.cells[index].textContent.trim();

  rows.sort((a, b) =>
    factor * (type === "number" ? Number(val(a)) - Number(val(b)) : collator.compare(val(a), val(b)))
  );
  for (const row of rows) {
    if (typeof tbody.moveBefore === "function") tbody.moveBefore(row, null);
    else tbody.appendChild(row);
  }
  $("#sort-live-status").textContent = `Sorted by ${button.textContent.trim()}, ${dir}, ${rows.length} rows`;
}

// ---------------------------------------------------------------------------
// Candidate Deep-Dive Drawer
// ---------------------------------------------------------------------------

function openCandidateDrawer(candId) {
  const run = state.currentRun;
  if (!run) return;
  const cand = run.candidates.find((c) => c.id === candId);
  if (!cand) return;

  const blind = run.blind_mode;
  const displayName = blind ? cand.blind_label : cand.candidate_name;
  $("#drawer-cand-name").textContent = displayName;
  $("#drawer-cand-meta").innerHTML =
    `<span class="verdict-badge ${verdictClass(cand.verdict)}">${esc(cand.verdict)}</span> ` +
    `<strong style="margin-left:6px;color:${scoreColor(cand.score)}" class="tabular">${cand.score.toFixed(1)}/100</strong> ` +
    `&middot; Rank #${cand.rank} &middot; ${cand.profile.years_experience !== null ? `${cand.profile.years_experience.toFixed(1)} yrs exp` : "Exp unspecified"}`;

  const sigRows = cand.signals
    .map((s) => {
      const color = SIGNAL_META.find((m) => m.key === s.key)?.color || "var(--accent)";
      return `
        <div class="signal-row">
          <div class="signal-row-top">
            <span>${esc(s.label)} <span style="color:var(--ink-muted);font-weight:500;">(${s.weight_pct.toFixed(0)}%)</span></span>
            <span class="tabular">${s.raw_score.toFixed(0)} <span style="color:var(--ink-muted);font-weight:500;">→ +${s.weighted_points.toFixed(1)}</span></span>
          </div>
          <div class="signal-bar-track"><div class="signal-bar-fill" style="width:${s.raw_score}%;background:${color};"></div></div>
          <div class="signal-detail">${esc(s.detail)}</div>
        </div>
      `;
    })
    .join("");

  const cInfo = cand.profile.contact || {};
  const contactBlock = blind
    ? `<div class="chip chip-warn">PII redacted under Blind Screening Mode.</div>`
    : `<div class="jd-meta-row">
        ${cInfo.email ? `<span class="meta-pill">${esc(cInfo.email)}</span>` : ""}
        ${cInfo.phone ? `<span class="meta-pill">${esc(cInfo.phone)}</span>` : ""}
        ${cInfo.location ? `<span class="meta-pill">${esc(cInfo.location)}</span>` : ""}
        ${cInfo.linkedin ? `<a class="meta-pill" href="${esc(cInfo.linkedin.startsWith("http") ? cInfo.linkedin : "https://" + cInfo.linkedin)}" target="_blank" rel="noopener">LinkedIn ↗</a>` : ""}
        ${cInfo.github ? `<a class="meta-pill" href="${esc(cInfo.github.startsWith("http") ? cInfo.github : "https://" + cInfo.github)}" target="_blank" rel="noopener">GitHub ↗</a>` : ""}
      </div>`;

  const evidenceHtml = cand.evidence.length
    ? cand.evidence
        .map(
          (ev) => `
            <div class="evidence-item">
              <div class="evidence-sec">${esc(ev.section)}</div>
              <div>${esc(blind ? redactLocalText(ev.text, cand) : ev.text)}</div>
              ${ev.matched_terms.length ? `<div class="chip-group" style="margin-top:6px;">${ev.matched_terms.map((t) => `<span class="chip chip-req" style="font-size:10.5px;">${esc(t)}</span>`).join("")}</div>` : ""}
            </div>
          `
        )
        .join("")
    : `<div class="card-caption">No direct evidence snippets matched.</div>`;

  const rawTextDisplay = blind ? redactLocalText(cand.profile.raw_text, cand) : cand.profile.raw_text;

  $("#drawer-body").innerHTML = `
    ${contactBlock}
    <div style="font-size:13.5px;color:var(--ink-secondary);">${esc(cand.summary_line)}</div>
    ${cand.flags.length ? `<div class="chip-group">${cand.flags.map((f) => `<span class="chip chip-warn">${esc(f)}</span>`).join("")}</div>` : ""}

    <div class="signal-breakdown">
      <div>${renderRadarSVG(cand.signals)}</div>
      <div>${sigRows}</div>
    </div>

    <div>
      <div style="font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:var(--ink-muted);margin-bottom:7px;">Skill Alignment</div>
      <div class="chip-group">
        ${cand.matched_required_skills.map((s) => `<span class="chip chip-ok">✓ ${esc(s)}</span>`).join("")}
        ${cand.missing_required_skills.map((s) => `<span class="chip chip-miss">✗ ${esc(s)}</span>`).join("")}
        ${cand.matched_preferred_skills.map((s) => `<span class="chip chip-pref">+ ${esc(s)}</span>`).join("")}
      </div>
    </div>

    <div>
      <div style="font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:var(--ink-muted);margin-bottom:7px;">Evidence Highlights</div>
      <div style="display:flex;flex-direction:column;gap:8px;">${evidenceHtml}</div>
    </div>

    ${
      state.isSandbox
        ? `<div class="sandbox-banner" style="margin:0;"><span>Sign up free to generate executive briefs and save recruiter notes.</span></div>`
        : `
          <div>
            <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:7px;">
              <div style="font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:var(--ink-muted);">Executive Brief &amp; Interview Probe</div>
              <button type="button" class="btn btn-soft btn-sm" id="btn-gen-brief">${state.aiEnabled ? "Generate AI Brief" : "Generate Brief"}</button>
            </div>
            <div id="drawer-brief-area">${cand.ai_brief ? `<div class="brief-box">${esc(cand.ai_brief)}</div>` : `<div class="card-caption">Generate a concise recruiter brief and tailored interview question.</div>`}</div>
          </div>

          <div style="padding-top:12px;border-top:1px solid var(--border);display:flex;flex-direction:column;gap:10px;">
            <div class="form-row-2">
              <div class="field">
                <label class="field-label" for="drawer-status-select">Pipeline Status</label>
                <select id="drawer-status-select" class="select">
                  <option value="new" ${cand.status === "new" ? "selected" : ""}>New</option>
                  <option value="shortlisted" ${cand.status === "shortlisted" ? "selected" : ""}>Shortlisted</option>
                  <option value="interview" ${cand.status === "interview" ? "selected" : ""}>Interview</option>
                  <option value="rejected" ${cand.status === "rejected" ? "selected" : ""}>Rejected</option>
                </select>
              </div>
              <div class="field" style="justify-content:flex-end;">
                <button type="button" class="btn btn-primary" id="btn-save-notes">Save Status &amp; Notes</button>
              </div>
            </div>
            <div class="field">
              <label class="field-label" for="drawer-notes">Recruiter Notes</label>
              <textarea id="drawer-notes" class="textarea" style="min-height:80px;">${esc(cand.notes)}</textarea>
            </div>
          </div>
        `
    }

    <details>
      <summary style="cursor:pointer;font-size:12.5px;font-weight:650;color:var(--ink-secondary);">View extracted resume text (${cand.profile.word_count} words)</summary>
      <pre class="raw-text-pre">${esc(rawTextDisplay)}</pre>
    </details>
  `;

  if (!state.isSandbox) {
    $("#btn-gen-brief")?.addEventListener("click", async () => {
      const btn = $("#btn-gen-brief");
      btn.disabled = true;
      try {
        const res = await api.generateBrief(run.id, cand.id);
        cand.ai_brief = res.brief;
        $("#drawer-brief-area").innerHTML = `<div class="brief-box">${esc(res.brief)}</div>`;
      } catch (err) {
        toast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    });

    $("#btn-save-notes")?.addEventListener("click", async () => {
      try {
        const status = $("#drawer-status-select").value;
        const notes = $("#drawer-notes").value;
        await api.updateCandidate(run.id, cand.id, { status, notes });
        cand.status = status;
        cand.notes = notes;
        renderCandidateRows();
        toast("Candidate status & notes saved.", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }

  $("#candidate-drawer").showModal();
}

async function openCompareModal() {
  const run = state.currentRun;
  if (!run || state.isSandbox || state.compareIds.size < 2) return;
  try {
    const data = await api.compare(run.id, [...state.compareIds]);
    const headCells = data.candidates
      .map(
        (c) => `<th>#${c.rank} ${esc(c.display_name)}<div style="font-weight:500;text-transform:none;font-size:11.5px;color:${scoreColor(c.score)}">${c.score.toFixed(1)} · ${esc(c.verdict)}</div></th>`
      )
      .join("");
    const signalRows = SIGNAL_META.map((sm) => {
      const cells = data.candidates
        .map((c) => {
          const hit = c.signals.find((x) => x.key === sm.key);
          return `<td class="tabular"><strong>${hit ? hit.raw_score.toFixed(0) : "—"}</strong></td>`;
        })
        .join("");
      return `<tr><td><strong>${esc(sm.label)}</strong></td>${cells}</tr>`;
    }).join("");
    const skillRows = data.skill_rows
      .map((sr) => `<tr><td>${esc(sr.skill)} ${sr.required ? `<span class="chip chip-req" style="font-size:10px;padding:1px 5px;">Req</span>` : ""}</td>${sr.present.map((p) => `<td>${p ? `<span class="chip chip-ok">✓ Yes</span>` : "—"}</td>`).join("")}</tr>`)
      .join("");

    $("#compare-body").innerHTML = `<div style="overflow-x:auto;"><table class="compare-table"><thead><tr><th style="min-width:150px;">Criterion</th>${headCells}</tr></thead><tbody><tr><td><strong>Experience</strong></td>${data.candidates.map((c) => `<td class="tabular">${c.years_experience !== null ? `${c.years_experience.toFixed(1)} yrs` : "—"}</td>`).join("")}</tr><tr><td><strong>Education</strong></td>${data.candidates.map((c) => `<td>${esc(c.education)}</td>`).join("")}</tr>${signalRows}${skillRows}</tbody></table></div>`;
    $("#compare-dialog").showModal();
  } catch (err) {
    toast(err.message, "error");
  }
}

// ---------------------------------------------------------------------------
// View 3 & 4: History & Templates
// ---------------------------------------------------------------------------

async function loadHistoryCount() {
  if (!state.user) return;
  try {
    const runs = await api.listRuns();
    state.runs = runs;
    const badge = $("#nav-history-badge");
    badge.textContent = runs.length;
    badge.hidden = runs.length === 0;
  } catch {}
}

async function loadHistory(q = "") {
  if (!state.user) return;
  try {
    const runs = await api.listRuns(q);
    state.runs = runs;
    const grid = $("#history-grid");
    if (!runs.length) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><h3>No screening runs saved yet</h3><p>Run a screening batch from Studio to persist candidate rankings here.</p><button type="button" class="btn btn-primary" data-go-studio>Go to Studio</button></div>`;
      $("[data-go-studio]", grid)?.addEventListener("click", () => switchView("studio"));
      return;
    }
    grid.innerHTML = runs
      .map(
        (r) => `
          <article class="run-card">
            <div>
              <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:8px;">
                <h3 style="margin:0;font-size:15.5px;font-weight:700;">${esc(r.title)}</h3>
                ${r.blind_mode ? `<span class="chip chip-warn" style="font-size:10.5px;">Blind</span>` : ""}
              </div>
              <div style="font-size:12.5px;color:var(--ink-secondary);margin-top:3px;">${esc(r.job_title)} &middot; ${formatDate(r.created_at)}</div>
            </div>
            <div class="run-card-stats">
              <div class="stat-mini"><div class="lbl">Pool</div><div class="val">${r.candidate_count}</div></div>
              <div class="stat-mini"><div class="lbl">Avg</div><div class="val" style="color:var(--accent);">${r.avg_score.toFixed(1)}</div></div>
              <div class="stat-mini"><div class="lbl">Top</div><div class="val" style="color:var(--ok);">${r.top_score.toFixed(1)}</div></div>
            </div>
            <div style="display:flex;gap:8px;justify-content:flex-end;">
              <button type="button" class="btn btn-danger btn-sm" data-del-run="${esc(r.id)}" data-run-name="${esc(r.title)}">Delete</button>
              <button type="button" class="btn btn-primary btn-sm" data-open-run="${esc(r.id)}">Open Run</button>
            </div>
          </article>
        `
      )
      .join("");
    for (const btn of $$("[data-open-run]", grid)) {
      btn.addEventListener("click", async () => {
        try {
          const full = await api.getRun(btn.dataset.openRun);
          state.currentRun = full;
          state.isSandbox = false;
          state.reweightDraft = { ...full.weights };
          state.compareIds.clear();
          renderResults();
          switchView("results");
        } catch (err) { toast(err.message, "error"); }
      });
    }
    for (const btn of $$("[data-del-run]", grid)) {
      btn.addEventListener("click", async () => {
        const ok = await confirmDialog("Delete screening run?", `Remove "${btn.dataset.runName}" permanently?`);
        if (!ok) return;
        try {
          await api.deleteRun(btn.dataset.delRun);
          if (state.currentRun?.id === btn.dataset.delRun) { state.currentRun = null; renderResults(); }
          toast("Run deleted.", "success");
          await loadHistory($("#history-search").value);
        } catch (err) { toast(err.message, "error"); }
      });
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

async function loadTemplates() {
  if (!state.user) return;
  try {
    const templates = await api.listJobs();
    state.templates = templates;
    $("#template-picker").innerHTML =
      `<option value="">Load template…</option>` +
      templates.map((t) => `<option value="${esc(t.id)}">${esc(t.title)} (${esc(t.level)})</option>`).join("");
    const grid = $("#templates-grid");
    grid.innerHTML = templates
      .map(
        (t) => `
          <article class="run-card">
            <div>
              <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                <h3 style="margin:0;font-size:15.5px;font-weight:700;">${esc(t.title)}</h3>
                <span class="chip">${esc(t.level)}</span>
              </div>
              <div style="font-size:12px;color:var(--ink-muted);margin-top:3px;">${esc(t.department)}</div>
              <p style="font-size:12.5px;color:var(--ink-secondary);margin:10px 0 0;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;">${esc(t.description)}</p>
            </div>
            <div style="display:flex;gap:8px;justify-content:flex-end;">
              <button type="button" class="btn btn-sm" data-edit-tpl="${esc(t.id)}">Edit</button>
              <button type="button" class="btn btn-danger btn-sm" data-del-tpl="${esc(t.id)}" data-tpl-name="${esc(t.title)}">Delete</button>
              <button type="button" class="btn btn-soft btn-sm" data-use-tpl="${esc(t.id)}">Use in Studio</button>
            </div>
          </article>
        `
      )
      .join("");
    for (const btn of $$("[data-use-tpl]", grid)) {
      btn.addEventListener("click", () => {
        const tpl = state.templates.find((x) => x.id === btn.dataset.useTpl);
        if (tpl) { applyTemplateToStudio(tpl); switchView("studio"); }
      });
    }
    for (const btn of $$("[data-edit-tpl]", grid)) {
      btn.addEventListener("click", () => {
        const tpl = state.templates.find((x) => x.id === btn.dataset.editTpl);
        if (!tpl) return;
        $("#template-modal-title").textContent = "Edit Job Template";
        $("#tpl-edit-id").value = tpl.id;
        $("#tpl-title").value = tpl.title;
        $("#tpl-dept").value = tpl.department;
        $("#tpl-level").value = tpl.level;
        $("#tpl-desc").value = tpl.description;
        $("#template-dialog").showModal();
      });
    }
    for (const btn of $$("[data-del-tpl]", grid)) {
      btn.addEventListener("click", async () => {
        const ok = await confirmDialog("Delete template?", `Delete "${btn.dataset.tplName}"?`);
        if (!ok) return;
        try {
          await api.deleteJob(btn.dataset.delTpl);
          toast("Template deleted.", "success");
          await loadTemplates();
        } catch (err) { toast(err.message, "error"); }
      });
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

function applyTemplateToStudio(tpl) {
  $("#job-title-input").value = tpl.title;
  $("#jd-textarea").value = tpl.description;
  state.studioWeights = { ...tpl.default_weights };
  renderSliders("#studio-sliders", state.studioWeights, () => {}, "#studio-weight-bar");
  scheduleJdAnalyze();
}

async function runLabExtract() {
  const txt = $("#lab-input").value.trim();
  if (!txt) return;
  try {
    const res = await api.analyzeSkills(txt, "resume");
    $("#lab-output").innerHTML = Object.entries(res.skill_categories || {})
      .map(
        ([cat, list]) => `<div style="margin-bottom:8px;"><div style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:var(--ink-muted);margin-bottom:4px;">${esc(cat)}</div><div class="chip-group">${list.map((s) => `<span class="chip chip-req">${esc(s)}</span>`).join("")}</div></div>`
      )
      .join("") || `<span class="card-caption">No canonical skills matched.</span>`;
  } catch (err) { toast(err.message, "error"); }
}

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------

async function handleAuthChanged() {
  if (state.user) {
    state.isSandbox = false;
    await Promise.all([loadTemplates(), loadHistoryCount()]);
    switchView("studio");
    runLabExtract();
  } else {
    state.isSandbox = false;
    switchView("landing");
  }
}

async function init() {
  initThemeToggle();
  initDialogFallbacks();

  saas = createSaasController({
    state,
    $,
    $$,
    esc,
    toast,
    switchView,
    onAuthChanged: handleAuthChanged,
    onLaunchSandbox: launchPublicSandbox,
  });
  saas.bind();

  $("#brand-home-btn").addEventListener("click", () => switchView(state.user ? "studio" : "landing"));
  for (const el of $$("[data-nav]")) {
    el.addEventListener("click", () => switchView(el.dataset.nav));
  }

  renderSliders("#studio-sliders", state.studioWeights, () => {
    for (const b of $$("#studio-presets .preset-btn")) b.classList.remove("active");
  }, "#studio-weight-bar");

  for (const b of $$("#studio-presets .preset-btn")) {
    b.addEventListener("click", () => {
      const p = state.presets[b.dataset.preset];
      if (!p) return;
      state.studioWeights = { ...p };
      for (const x of $$("#studio-presets .preset-btn")) x.classList.toggle("active", x === b);
      renderSliders("#studio-sliders", state.studioWeights, () => {}, "#studio-weight-bar");
    });
  }

  for (const b of $$("#reweight-presets .preset-btn")) {
    b.addEventListener("click", () => {
      const p = state.presets[b.dataset.preset];
      if (!p) return;
      state.reweightDraft = { ...p };
      renderSliders("#reweight-sliders", state.reweightDraft, () => {});
    });
  }

  $("#btn-apply-reweight").addEventListener("click", async () => {
    if (!state.currentRun || state.isSandbox) return;
    try {
      const updated = await api.rescore(state.currentRun.id, state.reweightDraft, true);
      state.currentRun = updated;
      state.reweightDraft = { ...updated.weights };
      renderResults();
      toast("Candidates re-ranked with updated weights.", "success");
    } catch (err) { toast(err.message, "error"); }
  });

  $("#template-picker").addEventListener("change", (e) => {
    const tpl = state.templates.find((x) => x.id === e.target.value);
    if (tpl) applyTemplateToStudio(tpl);
  });
  $("#jd-textarea").addEventListener("input", scheduleJdAnalyze);
  $("#job-title-input").addEventListener("input", scheduleJdAnalyze);

  const dz = $("#dropzone");
  const fi = $("#file-input");
  dz.addEventListener("click", () => fi.click());
  dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fi.click(); } });
  fi.addEventListener("change", () => { if (fi.files.length) addFiles(fi.files); fi.value = ""; });
  ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag-over"); }));
  ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("drag-over"); }));
  dz.addEventListener("drop", (e) => { if (e.dataTransfer?.files?.length) addFiles(e.dataTransfer.files); });

  $("#btn-add-pasted").addEventListener("click", () => $("#paste-dialog").showModal());
  $("#btn-paste-cancel").addEventListener("click", () => $("#paste-dialog").close());
  $("#paste-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const name = $("#paste-name").value.trim() || "Pasted_Resume.txt";
    const text = $("#paste-text").value.trim();
    if (text.length < 20) { toast("Paste at least 20 characters.", "error"); return; }
    state.pastedResumes.push({ name, text });
    $("#paste-form").reset();
    $("#paste-dialog").close();
    renderFileList();
  });

  $("#screening-form").addEventListener("submit", (e) => { e.preventDefault(); runScreening({ demo: false }); });
  $("#btn-quick-demo").addEventListener("click", () => runScreening({ demo: true }));
  $("#btn-results-demo").addEventListener("click", () => runScreening({ demo: true }));

  $("#results-blind-toggle").addEventListener("change", async (e) => {
    if (!state.currentRun) return;
    const blind = e.target.checked;
    if (state.isSandbox) {
      state.currentRun.blind_mode = blind;
      renderResults();
      return;
    }
    try {
      state.currentRun = await api.updateRun(state.currentRun.id, { blind_mode: blind });
      renderResults();
    } catch (err) { e.target.checked = !blind; toast(err.message, "error"); }
  });

  $("#btn-compare-selected").addEventListener("click", openCompareModal);

  const exportMenu = $("#export-menu");
  const exportTrig = $("#btn-export-trigger");
  if (!CSS.supports("position-anchor: --export-btn")) {
    exportMenu.addEventListener("beforetoggle", (e) => {
      if (e.newState !== "open") return;
      const r = exportTrig.getBoundingClientRect();
      exportMenu.style.top = `${r.bottom + 6}px`;
      exportMenu.style.right = `${Math.max(12, window.innerWidth - r.right)}px`;
    });
  }
  for (const item of $$("[data-export]", exportMenu)) {
    item.addEventListener("click", async () => {
      if (!state.currentRun || state.isSandbox) return;
      const fmt = item.dataset.export;
      exportMenu.hidePopover?.();
      try {
        const res = await fetch(api.exportUrl(state.currentRun.id, fmt), { credentials: "same-origin" });
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          if (res.status === 402 && body.detail?.message) {
            saas.openUpgradeModal(body.detail.message, body.detail.required_plan || "pro");
            return;
          }
          toast(body.detail?.message || body.detail || "Export failed.", "error");
          return;
        }
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `talentrank_${state.currentRun.id}.${fmt}`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        toast(`Downloaded ${fmt.toUpperCase()} report.`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
  }
  if (!Object.hasOwn(HTMLElement.prototype, "popover")) {
    exportTrig.addEventListener("click", () => exportMenu.classList.toggle(":popover-open"));
  }

  $("#results-search").addEventListener("input", renderCandidateRows);
  $("#filter-verdict").addEventListener("change", renderCandidateRows);
  $("#filter-status").addEventListener("change", renderCandidateRows);
  for (const btn of $$(".sort-btn")) btn.addEventListener("click", () => sortTableBy(btn));

  let histTimer = null;
  $("#history-search").addEventListener("input", (e) => {
    clearTimeout(histTimer);
    histTimer = setTimeout(() => loadHistory(e.target.value), 200);
  });

  $("#btn-new-template").addEventListener("click", () => {
    $("#template-modal-title").textContent = "New Job Template";
    $("#template-form").reset();
    $("#tpl-edit-id").value = "";
    $("#template-dialog").showModal();
  });
  $("#btn-tpl-cancel").addEventListener("click", () => $("#template-dialog").close());
  $("#template-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = $("#tpl-edit-id").value;
    const payload = {
      title: $("#tpl-title").value.trim(),
      department: $("#tpl-dept").value.trim() || "Engineering",
      level: $("#tpl-level").value.trim() || "Mid-Senior",
      description: $("#tpl-desc").value.trim(),
    };
    try {
      if (id) await api.updateJob(id, payload);
      else await api.createJob(payload);
      $("#template-dialog").close();
      toast(id ? "Template updated." : "Template created.", "success");
      await loadTemplates();
    } catch (err) {
      if (err.status !== 402) toast(err.message, "error");
    }
  });

  $("#btn-lab-analyze").addEventListener("click", runLabExtract);

  // Boot: load health, public pricing, and session status
  const [healthRes, meRes] = await Promise.allSettled([
    api.health(),
    api.me(),
    saas.renderLandingPricing(),
  ]);
  if (healthRes.status === "fulfilled") {
    state.presets = healthRes.value.weight_presets || DEFAULT_PRESETS;
    state.aiEnabled = !!healthRes.value.ai_enabled;
    state.taxonomyCount = healthRes.value.taxonomy_skill_count || 0;
    $("#lab-taxonomy-meta").textContent =
      `${state.taxonomyCount} canonical skills tracked — deterministic, transparent, and tunable per role.`;
  }
  if (meRes.status === "fulfilled" && meRes.value.authenticated) {
    state.user = meRes.value.user;
    saas.syncChromeForAuth();
    await Promise.all([loadTemplates(), loadHistoryCount()]);
    switchView("studio");
    runLabExtract();
  } else {
    state.user = null;
    saas.syncChromeForAuth();
    switchView("landing");
  }
}

init();
