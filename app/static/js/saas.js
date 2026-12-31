/**
 * Email Auth Modal, Workspace Chrome & Settings Console (100% Free — No Payments/Billing).
 */

import { api } from "./api.js";

export function createSaasController({ state, $, $$, esc, toast, onAuthChanged, onLaunchSandbox }) {
  let settingsTab = "profile";
  let inviteTokenFromUrl = new URLSearchParams(window.location.search).get("invite") || "";

  function openAuth(mode = "login", inviteToken = "") {
    setAuthMode(mode);
    if (inviteToken) {
      $("#reg-invite").value = inviteToken;
      $("#reg-workspace-wrap").hidden = true;
    } else {
      $("#reg-workspace-wrap").hidden = false;
    }
    $("#auth-dialog").showModal();
  }

  function setAuthMode(mode) {
    const isReg = mode === "register";
    $("#auth-tab-login").classList.toggle("active", !isReg);
    $("#auth-tab-register").classList.toggle("active", isReg);
    $("#login-form").hidden = isReg;
    $("#register-form").hidden = !isReg;
    $("#auth-dialog-title").textContent = isReg ? "Sign up free with email" : "Log in with email";
  }

  function syncChromeForAuth() {
    const loggedIn = !!state.user;
    $("#app-nav-tabs").hidden = !loggedIn;
    $("#landing-nav-links").hidden = loggedIn;
    $("#auth-guest-actions").hidden = loggedIn;
    $("#auth-user-actions").hidden = !loggedIn;

    if (loggedIn) {
      const u = state.user;
      const initials = (u.full_name || u.email || "U")
        .split(/\s+/)
        .slice(0, 2)
        .map((s) => s[0]?.toUpperCase() || "")
        .join("");
      $("#header-user-avatar").textContent = initials || "U";
      $("#header-user-name").textContent = u.full_name;
    }
  }

  // -----------------------------------------------------------------------
  // Settings Console
  // -----------------------------------------------------------------------

  async function renderSettings(tabOverride = null) {
    if (!state.user) return;
    if (tabOverride) settingsTab = tabOverride;

    for (const b of $$(".settings-tab")) {
      b.classList.toggle("active", b.dataset.stab === settingsTab);
    }
    for (const p of $$(".settings-panel")) {
      p.hidden = p.id !== `spanel-${settingsTab}`;
    }

    if (settingsTab === "profile") {
      $("#prof-full-name").value = state.user.full_name || "";
      $("#prof-email").value = state.user.email || "";
      $("#prof-org-name").value = state.user.org_name || "";
      $("#prof-role").textContent = state.user.role.toUpperCase();
      $("#prof-org-name").disabled = !["owner", "admin"].includes(state.user.role);
    } else if (settingsTab === "usage") {
      await loadUsagePanel();
    } else if (settingsTab === "team") {
      await loadTeamPanel();
    } else if (settingsTab === "keys") {
      await loadKeysPanel();
    } else if (settingsTab === "audit") {
      await loadAuditPanel();
    }
  }

  async function loadUsagePanel() {
    const { usage: u } = await api.usage();
    const statCard = (label, value, sub) => `
      <div class="usage-card">
        <div class="kpi-label">${esc(label)}</div>
        <div class="kpi-value" style="font-size:26px;">${value}</div>
        <div class="kpi-foot">${esc(sub)}</div>
      </div>
    `;
    $("#workspace-usage-grid").innerHTML =
      statCard("Runs This Month", u.runs_used, `Month ${u.month}`) +
      statCard("Resumes Parsed", u.resumes_parsed, "This month") +
      statCard("JD Templates", u.templates_count, "Saved in workspace") +
      statCard("Team / API Keys", `${u.members_count} / ${u.api_keys_count}`, "Active members & keys");
  }

  async function loadTeamPanel() {
    const data = await api.listTeam();
    const canAdmin = ["owner", "admin"].includes(state.user.role);
    $("#invite-card").hidden = !canAdmin;
    $("#team-seat-meta").textContent = `${data.members.length} active member(s) — unlimited free seats`;

    $("#team-members-tbody").innerHTML = data.members
      .map(
        (m) => `
          <tr>
            <td><strong>${esc(m.full_name)}</strong><div class="cand-sub">${esc(m.email)}</div></td>
            <td><span class="chip ${m.role === "owner" ? "chip-req" : ""}">${esc(m.role.toUpperCase())}</span></td>
            <td>${m.last_login_at ? esc(new Date(m.last_login_at).toLocaleDateString()) : "—"}</td>
            <td>${canAdmin && m.role !== "owner" ? `<button type="button" class="btn btn-danger btn-sm" data-rm-member="${esc(m.id)}">Remove</button>` : "—"}</td>
          </tr>
        `
      )
      .join("");

    for (const b of $$("[data-rm-member]", $("#team-members-tbody"))) {
      b.addEventListener("click", async () => {
        try {
          await api.removeMember(b.dataset.rmMember);
          toast("Member removed.", "success");
          await loadTeamPanel();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    }

    $("#pending-invites-list").innerHTML = data.pending_invites.length
      ? data.pending_invites
          .map(
            (inv) => `
              <div class="file-chip">
                <span><strong>${esc(inv.email)}</strong> (${esc(inv.role)})</span>
                ${canAdmin ? `<button type="button" class="btn btn-danger btn-sm" data-rm-inv="${esc(inv.id)}">Revoke</button>` : ""}
              </div>
            `
          )
          .join("")
      : `<div class="card-caption">No pending invitations.</div>`;

    for (const b of $$("[data-rm-inv]", $("#pending-invites-list"))) {
      b.addEventListener("click", async () => {
        try {
          await api.revokeInvite(b.dataset.rmInv);
          toast("Invite revoked.", "success");
          await loadTeamPanel();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    }
  }

  async function loadKeysPanel() {
    const canAdmin = ["owner", "admin"].includes(state.user.role);
    if (!canAdmin) {
      $("#keys-tbody").innerHTML = `<tr><td colspan="4" class="card-caption">Admin or Owner role required to manage API keys.</td></tr>`;
      return;
    }
    const data = await api.listKeys();
    $("#keys-limit-meta").textContent = `${data.keys.length} active key(s) — authenticate integrations with X-API-Key`;
    $("#keys-tbody").innerHTML = data.keys.length
      ? data.keys
          .map(
            (k) => `
              <tr>
                <td><strong>${esc(k.name)}</strong></td>
                <td class="mono">${esc(k.key_prefix)}</td>
                <td>${k.last_used_at ? esc(new Date(k.last_used_at).toLocaleString()) : "Never"}</td>
                <td><button type="button" class="btn btn-danger btn-sm" data-revoke-key="${esc(k.id)}">Revoke</button></td>
              </tr>
            `
          )
          .join("")
      : `<tr><td colspan="4" style="color:var(--ink-muted);padding:16px;">No API keys created yet.</td></tr>`;

    for (const b of $$("[data-revoke-key]", $("#keys-tbody"))) {
      b.addEventListener("click", async () => {
        try {
          await api.revokeKey(b.dataset.revokeKey);
          toast("API key revoked.", "success");
          await loadKeysPanel();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    }
  }

  async function loadAuditPanel() {
    const canAdmin = ["owner", "admin"].includes(state.user.role);
    if (!canAdmin) {
      $("#audit-tbody").innerHTML = `<tr><td colspan="4" class="card-caption">Admin or Owner role required to view audit logs.</td></tr>`;
      return;
    }
    const data = await api.auditLogs();
    $("#audit-tbody").innerHTML = data.logs
      .map(
        (l) => `
          <tr>
            <td style="white-space:nowrap;font-size:12px;color:var(--ink-muted);">${esc(new Date(l.created_at).toLocaleString())}</td>
            <td class="mono" style="font-size:12px;">${esc(l.action)}</td>
            <td style="font-size:12.5px;">${esc(l.actor_email || "system")}</td>
            <td style="font-size:12.5px;color:var(--ink-secondary);">${esc(l.detail)}</td>
          </tr>
        `
      )
      .join("");
  }

  // -----------------------------------------------------------------------
  // Bind Events
  // -----------------------------------------------------------------------

  function bind() {
    $("#btn-open-login").addEventListener("click", () => openAuth("login"));
    $("#btn-open-register").addEventListener("click", () => openAuth("register"));
    $("#btn-hero-start").addEventListener("click", () => openAuth("register"));
    $("#btn-hero-demo").addEventListener("click", onLaunchSandbox);
    $("#btn-sandbox-signup")?.addEventListener("click", () => openAuth("register"));

    $("#auth-tab-login").addEventListener("click", () => setAuthMode("login"));
    $("#auth-tab-register").addEventListener("click", () => setAuthMode("register"));

    $("#btn-logout").addEventListener("click", async () => {
      await api.logout();
      state.user = null;
      state.currentRun = null;
      state.templates = [];
      state.runs = [];
      syncChromeForAuth();
      onAuthChanged();
      toast("Signed out.", "info");
    });

    $("#login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api.login({
          email: $("#login-email").value.trim(),
          password: $("#login-password").value,
        });
        state.user = res.user;
        $("#auth-dialog").close();
        $("#login-form").reset();
        syncChromeForAuth();
        onAuthChanged();
        toast(`Welcome back, ${res.user.full_name}!`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("#register-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api.register({
          full_name: $("#reg-name").value.trim(),
          email: $("#reg-email").value.trim(),
          password: $("#reg-password").value,
          workspace_name: $("#reg-workspace").value.trim() || null,
          invite_token: $("#reg-invite").value.trim() || null,
        });
        state.user = res.user;
        $("#auth-dialog").close();
        $("#register-form").reset();
        if (inviteTokenFromUrl) {
          inviteTokenFromUrl = "";
          window.history.replaceState({}, "", "/");
        }
        syncChromeForAuth();
        onAuthChanged();
        toast(`Workspace "${res.user.org_name}" created!`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    for (const b of $$(".settings-tab")) {
      b.addEventListener("click", () => renderSettings(b.dataset.stab));
    }

    $("#profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api.updateProfile({
          full_name: $("#prof-full-name").value.trim(),
          workspace_name: $("#prof-org-name").disabled ? undefined : $("#prof-org-name").value.trim(),
        });
        state.user = res.user;
        syncChromeForAuth();
        toast("Workspace profile updated.", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("#password-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api.changePassword({
          current_password: $("#pw-current").value,
          new_password: $("#pw-new").value,
        });
        $("#password-form").reset();
        toast("Password changed successfully.", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("#invite-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api.inviteMember({
          email: $("#inv-email").value.trim(),
          role: $("#inv-role").value,
        });
        $("#invite-form").reset();
        $("#invite-result").hidden = false;
        $("#invite-result").innerHTML =
          `<strong>Invite created for ${esc(res.email)}</strong> — share this link (expires in 7 days):<div class="key-reveal" style="margin-top:6px;">${esc(res.invite_url)}</div>`;
        toast("Invite link generated.", "success");
        await loadTeamPanel();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("#apikey-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api.createKey($("#apikey-name").value.trim());
        $("#apikey-form").reset();
        $("#apikey-reveal").hidden = false;
        $("#apikey-reveal").innerHTML =
          `<strong>Copy this key now — it won't be shown again:</strong><div class="key-reveal" style="margin-top:6px;">${esc(res.secret_key)}</div>`;
        toast("API key created.", "success");
        await loadKeysPanel();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    if (inviteTokenFromUrl) {
      setTimeout(() => openAuth("register", inviteTokenFromUrl), 150);
    }
  }

  return {
    bind,
    openAuth,
    syncChromeForAuth,
    renderSettings,
  };
}
