/**
 * SaaS Landing Page, Auth Modal, Upgrade Modal & Workspace Settings Console.
 */

import { api } from "./api.js";

export function createSaasController({ state, $, $$, esc, toast, switchView, onAuthChanged, onLaunchSandbox }) {
  let settingsTab = "profile";
  let inviteTokenFromUrl = new URLSearchParams(window.location.search).get("invite") || "";

  function openAuth(mode = "login", inviteToken = "") {
    const dlg = $("#auth-dialog");
    setAuthMode(mode);
    if (inviteToken) {
      $("#reg-invite").value = inviteToken;
      $("#reg-workspace-wrap").hidden = true;
    } else {
      $("#reg-workspace-wrap").hidden = false;
    }
    dlg.showModal();
  }

  function setAuthMode(mode) {
    const isReg = mode === "register";
    $("#auth-tab-login").classList.toggle("active", !isReg);
    $("#auth-tab-register").classList.toggle("active", isReg);
    $("#login-form").hidden = isReg;
    $("#register-form").hidden = !isReg;
    $("#auth-dialog-title").textContent = isReg ? "Create your free workspace" : "Welcome back";
  }

  function openUpgradeModal(message, requiredPlan = "pro") {
    $("#upgrade-message").textContent = message;
    $("#upgrade-plan-name").textContent = requiredPlan === "enterprise" ? "Enterprise" : "Pro";
    $("#upgrade-dialog").showModal();
  }

  async function renderLandingPricing() {
    try {
      const data = await api.plans();
      state.plans = data.plans || [];
      state.billingEnabled = !!data.billing_enabled;
      state.devPlanSwitch = !!data.dev_plan_switch;
      const grid = $("#landing-pricing-grid");
      if (!grid) return;
      grid.innerHTML = state.plans
        .map((p) => {
          const featured = p.id === "pro";
          const price = p.price_inr === 0 ? "Free" : `₹${p.price_inr.toLocaleString("en-IN")}`;
          const suffix = p.price_inr === 0 ? "" : `<span>/ mo ($${p.price_usd})</span>`;
          return `
            <article class="pricing-card ${featured ? "featured" : ""}">
              <div>
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                  <h3 style="margin:0;font-size:17px;font-weight:750;">${esc(p.name)}</h3>
                  ${featured ? `<span class="plan-badge pro">Popular</span>` : ""}
                </div>
                <p style="margin:6px 0 0;font-size:13px;color:var(--ink-secondary);">${esc(p.tagline)}</p>
                <div class="price-amount">${price} ${suffix}</div>
                <ul class="feature-list">
                  ${p.features.map((f) => `<li>${esc(f)}</li>`).join("")}
                </ul>
              </div>
              <button type="button" class="btn ${featured ? "btn-primary" : ""}" data-landing-cta="${esc(p.id)}" style="width:100%;">
                ${p.id === "free" ? "Start Free" : `Get ${esc(p.name)}`}
              </button>
            </article>
          `;
        })
        .join("");

      for (const b of $$("[data-landing-cta]", grid)) {
        b.addEventListener("click", () => {
          if (state.user) {
            settingsTab = "billing";
            switchView("settings");
          } else {
            openAuth("register");
          }
        });
      }
    } catch {
      // silent
    }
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
      const badge = $("#header-plan-badge");
      badge.textContent = u.plan_id.toUpperCase();
      badge.className = `plan-badge ${u.plan_id}`;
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
      const canEditOrg = ["owner", "admin"].includes(state.user.role);
      $("#prof-org-name").disabled = !canEditOrg;
    } else if (settingsTab === "billing") {
      await loadBillingPanel();
    } else if (settingsTab === "team") {
      await loadTeamPanel();
    } else if (settingsTab === "keys") {
      await loadKeysPanel();
    } else if (settingsTab === "audit") {
      await loadAuditPanel();
    }
  }

  async function loadBillingPanel() {
    const sub = await api.subscription();
    const p = sub.plan;
    const u = sub.usage;
    state.billingEnabled = !!sub.billing_enabled;
    state.devPlanSwitch = !!sub.dev_plan_switch;

    const meter = (label, used, max) => {
      const pct = Math.min(100, Math.round((used / Math.max(1, max)) * 100));
      return `
        <div class="usage-card">
          <div class="kpi-label">${esc(label)}</div>
          <div class="kpi-value" style="font-size:22px;">${used} <span style="font-size:13px;color:var(--ink-muted);font-weight:500;">/ ${max.toLocaleString()}</span></div>
          <div class="usage-bar"><div class="usage-bar-fill" style="width:${pct}%;background:${pct >= 90 ? "var(--danger)" : "var(--accent)"};"></div></div>
        </div>
      `;
    };

    $("#billing-usage-grid").innerHTML =
      meter("Screening Runs (mo)", u.runs_used, p.runs_per_month) +
      meter("JD Templates", u.templates_count, p.max_templates) +
      meter("Team Seats", u.members_count, p.max_members) +
      meter("API Keys", u.api_keys_count, p.max_api_keys);

    $("#billing-status-note").textContent = state.billingEnabled
      ? "Razorpay live/test gateway is active. Plan upgrades activate automatically after webhook confirmation."
      : state.devPlanSwitch
        ? "Development plan switching is enabled (DEV_ALLOW_PLAN_SWITCH=true)."
        : "Billing gateway keys (RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET) are not configured on this server yet. You can run all Starter Free features and configure Razorpay later in environment variables.";

    const canManage = ["owner", "admin"].includes(state.user.role);
    $("#billing-plans-grid").innerHTML = sub.plans
      .map((plan) => {
        const isCurrent = plan.id === p.id;
        const price = plan.price_inr === 0 ? "Free" : `₹${plan.price_inr.toLocaleString("en-IN")}`;
        let actionHtml = "";
        if (isCurrent) {
          actionHtml = `<button type="button" class="btn" disabled style="width:100%;">Current Plan</button>`;
        } else if (state.devPlanSwitch && state.user.role === "owner") {
          actionHtml = `<button type="button" class="btn btn-primary" data-dev-plan="${esc(plan.id)}" style="width:100%;">Switch to ${esc(plan.name)} (Dev)</button>`;
        } else if (plan.id !== "free" && canManage) {
          actionHtml = `<button type="button" class="btn btn-primary" data-checkout-plan="${esc(plan.id)}" style="width:100%;">Upgrade to ${esc(plan.name)}</button>`;
        } else {
          actionHtml = `<button type="button" class="btn" disabled style="width:100%;">${canManage ? "Included" : "Admin Only"}</button>`;
        }
        return `
          <article class="pricing-card ${plan.id === "pro" ? "featured" : ""}">
            <div>
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <h3 style="margin:0;font-size:16px;">${esc(plan.name)}</h3>
                ${isCurrent ? `<span class="plan-badge pro">Active</span>` : ""}
              </div>
              <div class="price-amount" style="font-size:28px;">${price} ${plan.price_inr ? `<span>/ mo</span>` : ""}</div>
              <ul class="feature-list">${plan.features.map((f) => `<li>${esc(f)}</li>`).join("")}</ul>
            </div>
            ${actionHtml}
          </article>
        `;
      })
      .join("");

    for (const btn of $$("[data-checkout-plan]", $("#billing-plans-grid"))) {
      btn.addEventListener("click", async () => {
        try {
          const order = await api.checkout(btn.dataset.checkoutPlan);
          toast(`Razorpay order ${order.order_id} created (₹${(order.amount_paise / 100).toFixed(0)}). Complete checkout with key ${order.key_id}.`, "success");
        } catch (err) {
          toast(err.message, "error");
        }
      });
    }
    for (const btn of $$("[data-dev-plan]", $("#billing-plans-grid"))) {
      btn.addEventListener("click", async () => {
        try {
          const res = await api.devSwitchPlan(btn.dataset.devPlan);
          state.user = res.user;
          syncChromeForAuth();
          toast(`Switched workspace to ${res.plan.name}.`, "success");
          await loadBillingPanel();
        } catch (err) {
          toast(err.message, "error");
        }
      });
    }
  }

  async function loadTeamPanel() {
    const data = await api.listTeam();
    const canAdmin = ["owner", "admin"].includes(state.user.role);
    $("#invite-card").hidden = !canAdmin;
    $("#team-seat-meta").textContent = `${data.members.length} of ${data.seat_limit} seat(s) active`;

    $("#team-members-tbody").innerHTML = data.members
      .map(
        (m) => `
          <tr>
            <td><strong>${esc(m.full_name)}</strong><div class="cand-sub">${esc(m.email)}</div></td>
            <td><span class="plan-badge ${m.role === "owner" ? "pro" : ""}">${esc(m.role)}</span></td>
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
    $("#keys-limit-meta").textContent = `${data.keys.length} of ${data.limit} active key(s)`;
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
    window.__trpOnUpgradeRequired = openUpgradeModal;

    // Header auth triggers
    $("#btn-open-login").addEventListener("click", () => openAuth("login"));
    $("#btn-open-register").addEventListener("click", () => openAuth("register"));
    $("#btn-hero-start").addEventListener("click", () => openAuth("register"));
    $("#btn-hero-demo").addEventListener("click", onLaunchSandbox);
    $("#btn-sandbox-signup")?.addEventListener("click", () => openAuth("register"));
    $("#btn-upgrade-go").addEventListener("click", () => {
      $("#upgrade-dialog").close();
      settingsTab = "billing";
      switchView("settings");
    });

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

    // Login form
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

    // Register form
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

    // Settings sub-tabs
    for (const b of $$(".settings-tab")) {
      b.addEventListener("click", () => renderSettings(b.dataset.stab));
    }

    // Profile form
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

    // Password change form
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

    // Invite member form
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

    // Create API Key form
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

    // Auto-open register dialog when visiting /?invite=...
    if (inviteTokenFromUrl) {
      setTimeout(() => openAuth("register", inviteTokenFromUrl), 150);
    }
  }

  return {
    bind,
    openAuth,
    openUpgradeModal,
    renderLandingPricing,
    syncChromeForAuth,
    renderSettings,
  };
}
