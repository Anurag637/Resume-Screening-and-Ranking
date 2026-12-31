/**
 * API client for TalentRank Pro (Free v3.1) — email/password JWT cookie sessions.
 */

async function request(url, options = {}) {
  const res = await fetch(url, {
    credentials: "same-origin",
    ...options,
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") {
        msg = body.detail;
      } else if (body.detail && typeof body.detail === "object") {
        msg = body.detail.message || msg;
      }
    } catch {
      // ignore non-JSON error
    }
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export const api = {
  // Meta & Public
  health: () => request("/api/health"),
  demoScreen: (templateId = "tpl-fullstack-sr", blindMode = false) => {
    const fd = new FormData();
    fd.append("template_id", templateId);
    fd.append("blind_mode", String(blindMode));
    return request("/api/demo/screen", { method: "POST", body: fd });
  },

  // Email Auth
  me: () => request("/api/auth/me"),
  register: (payload) =>
    request("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  login: (payload) =>
    request("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  logout: () => request("/api/auth/logout", { method: "POST" }),
  updateProfile: (payload) =>
    request("/api/auth/me", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  changePassword: (payload) =>
    request("/api/auth/change-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  // Workspace Usage
  usage: () => request("/api/usage"),

  // Team
  listTeam: () => request("/api/team/members"),
  inviteMember: (payload) =>
    request("/api/team/invite", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  revokeInvite: (id) =>
    request(`/api/team/invites/${encodeURIComponent(id)}`, { method: "DELETE" }),
  removeMember: (id) =>
    request(`/api/team/members/${encodeURIComponent(id)}`, { method: "DELETE" }),

  // API Keys
  listKeys: () => request("/api/keys"),
  createKey: (name) =>
    request("/api/keys", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }),
  revokeKey: (id) =>
    request(`/api/keys/${encodeURIComponent(id)}`, { method: "DELETE" }),

  // Audit Logs
  auditLogs: () => request("/api/audit-logs"),

  // Templates
  listJobs: () => request("/api/jobs"),
  createJob: (payload) =>
    request("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  updateJob: (id, payload) =>
    request(`/api/jobs/${encodeURIComponent(id)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteJob: (id) =>
    request(`/api/jobs/${encodeURIComponent(id)}`, { method: "DELETE" }),

  // Skill Analyzer
  analyzeSkills: (text, mode = "jd", title = "") =>
    request("/api/skills/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, mode, title }),
    }),

  // Screening Runs
  screen: (formData) => request("/api/screen", { method: "POST", body: formData }),
  rescore: (runId, weights, persist = true) =>
    request(`/api/runs/${encodeURIComponent(runId)}/rescore`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ weights, persist }),
    }),
  listRuns: (q = "") => request(`/api/runs${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  getRun: (runId) => request(`/api/runs/${encodeURIComponent(runId)}`),
  updateRun: (runId, payload) =>
    request(`/api/runs/${encodeURIComponent(runId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteRun: (runId) => request(`/api/runs/${encodeURIComponent(runId)}`, { method: "DELETE" }),
  updateCandidate: (runId, candidateId, payload) =>
    request(
      `/api/runs/${encodeURIComponent(runId)}/candidates/${encodeURIComponent(candidateId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    ),
  generateBrief: (runId, candidateId) =>
    request(
      `/api/runs/${encodeURIComponent(runId)}/candidates/${encodeURIComponent(candidateId)}/ai-brief`,
      { method: "POST" }
    ),
  compare: (runId, ids) =>
    request(`/api/runs/${encodeURIComponent(runId)}/compare?ids=${encodeURIComponent(ids.join(","))}`),
  exportUrl: (runId, fmt) =>
    `/api/runs/${encodeURIComponent(runId)}/export/${encodeURIComponent(fmt)}`,
};
