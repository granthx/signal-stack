/* Signal Stack — Brutalist Web Design SPA Frontend */
const STAGES = ["created", "researched", "interviewed", "stacked", "monitored"];
const CAT_LABELS = {
  customers: "[CUSTOMERS]",
  competitors: "[COMPETITORS]",
  market: "[MARKET]",
  internal: "[INTERNAL]",
};
const VIEW_TITLES = {
  setup: "01 / COMPANY SETUP",
  profile: "02 / INTELLIGENCE PROFILE",
  interview: "03 / AI INTERVIEW",
  stack: "04 / SIGNAL STACK",
  sources: "05 / SOURCE MANAGER",
  feed: "06 / INTELLIGENCE FEED",
  brief: "07 / MONDAY BRIEF",
  settings: "08 / SETTINGS & AUTOMATION",
};

const state = {
  view: "setup",
  companyId: Number(localStorage.getItem("ss_company_id")) || null,
  password: sessionStorage.getItem("ss_password") || "",
  unlocked: false,
  overview: null,
  profileTab: "verified",
  sourceTab: "list",
  sourceStatuses: new Set(["pending", "approved", "dead"]),
  selectedSourceIds: new Set(),
  feedData: null,
  feedFilters: {
    cats: new Set(["customers", "competitors", "market", "internal"]),
    comps: new Set(),
    types: new Set(["opportunity", "threat", "neutral"]),
    vers: new Set(),
    sents: new Set(),
    minRel: 1,
    minImp: 1,
    dateBasis: "pub",
    from: isoDaysAgo(90),
    to: isoDaysAgo(0),
    incUndated: true,
    materialOnly: true,
    sort: "chrono",
  },
  briefTab: "report",
  selectedBriefId: null,
  briefWindow: 30,
};

function isoDaysAgo(n) {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - n);
  return d.toISOString().slice(0, 10);
}

function esc(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function fmtDate(iso) {
  if (!iso) return "UNKNOWN";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
  return d.toISOString().slice(0, 10);
}

function fmtDateTime(iso) {
  if (!iso) return "-";
  const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toISOString().slice(0, 16).replace("T", " ") + " UTC";
}

function tag(text, variant = "") {
  return `<span class="tag${variant ? " tag-" + variant : ""}">${esc(text)}</span>`;
}

function miniBar(val) {
  const v = Math.max(0, Math.min(1, Number(val) || 0));
  return `<span class="mini-bar"><span class="mini-bar-track"><span class="mini-bar-fill" style="width:${Math.round(v * 100)}%"></span></span>${v.toFixed(2)}</span>`;
}

let toastTimer = null;
function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "toast" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 4500);
}

function setBusy(on, text = "Executing...") {
  const bar = document.getElementById("busyBar");
  document.getElementById("busyText").textContent = text;
  bar.classList.toggle("hidden", !on);
}

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (state.password) headers["X-App-Password"] = state.password;
  if (opts.body && !(opts.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.body);
  }
  const resp = await fetch(path, { ...opts, headers });
  const text = await resp.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch { data = { raw: text }; }
  if (!resp.ok) {
    throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
  }
  return data;
}

async function loadOverview() {
  const q = state.companyId ? `?company_id=${state.companyId}` : "";
  const ov = await api("/api/overview" + q);
  state.overview = ov;
  if (ov.companies.length) {
    if (!state.companyId || !ov.companies.some(c => c.id === state.companyId)) {
      state.companyId = ov.companies[0].id;
      localStorage.setItem("ss_company_id", String(state.companyId));
    }
  } else {
    state.companyId = null;
  }
  renderChrome();
}

function activeCompany() {
  return (state.overview?.companies || []).find(c => c.id === state.companyId) || null;
}

function renderChrome() {
  const ov = state.overview;
  if (!ov) return;
  const sel = document.getElementById("companySelect");
  sel.innerHTML = ov.companies.length
    ? ov.companies.map(c => `<option value="${c.id}" ${c.id === state.companyId ? "selected" : ""}>${esc(c.name)}</option>`).join("")
    : `<option value="">(NO COMPANIES)</option>`;

  const comp = activeCompany();
  const meta = document.getElementById("companyMeta");
  const stLbl = document.getElementById("stageLabel");
  const stFill = document.getElementById("stageFill");
  if (comp) {
    meta.innerHTML = `<a href="${esc(comp.url)}" target="_blank" rel="noopener">${esc(comp.url)}</a>`;
    const idx = Math.max(0, STAGES.indexOf(comp.stage));
    stLbl.textContent = `STAGE [${idx + 1}/5]: ${comp.stage.toUpperCase()} (CTX v${comp.context_version})`;
    stFill.style.width = `${Math.round(((idx + 1) / STAGES.length) * 100)}%`;
  } else {
    meta.textContent = "Create a company to begin.";
    stLbl.textContent = "STAGE [0/5]: NONE";
    stFill.style.width = "0%";
  }

  const llmBox = document.getElementById("llmStatus");
  llmBox.innerHTML = ov.llm_providers.length
    ? tag("LLM ONLINE", "black") + tag(ov.llm_providers.join(" + ").toUpperCase(), "yellow")
    : tag("NO LLM KEY", "red");

  const authBox = document.getElementById("authBox");
  if (ov.read_only_mode) {
    authBox.classList.remove("hidden");
    authBox.innerHTML = tag("READ-ONLY DEMO MODE", "yellow");
  } else if (ov.password_required && !state.unlocked) {
    authBox.classList.remove("hidden");
    authBox.innerHTML = `
      ${tag("WRITE LOCKED", "yellow")}
      <div class="mt-1" style="display:flex;gap:4px;">
        <input id="pwInput" type="password" class="input-text" placeholder="Password" />
        <button id="pwUnlockBtn" class="btn btn-sm" type="button">OK</button>
      </div>`;
    document.getElementById("pwUnlockBtn").onclick = async () => {
      const pw = document.getElementById("pwInput").value;
      try {
        await api("/api/auth/verify", { method: "POST", body: { password: pw } });
        state.password = pw;
        state.unlocked = true;
        sessionStorage.setItem("ss_password", pw);
        showToast("Write access unlocked.");
        renderChrome();
      } catch (e) {
        showToast(e.message, true);
      }
    };
  } else if (ov.password_required && state.unlocked) {
    authBox.classList.remove("hidden");
    authBox.innerHTML = tag("WRITE UNLOCKED", "blue");
  } else {
    authBox.classList.add("hidden");
  }

  // Failure banner
  const fb = document.getElementById("failureBanner");
  if (ov.failures && ov.failures.length) {
    fb.classList.remove("hidden");
    fb.innerHTML = ov.failures.map(f =>
      `<div class="failure-item">[RUN FAILED] ${esc(f.trigger.toUpperCase())} '${esc(f.job_type)}' at ${esc(fmtDateTime(f.started_at))} -- ${esc(f.error)}</div>`
    ).join("");
  } else {
    fb.classList.add("hidden");
    fb.innerHTML = "";
  }

  // Nav active state
  document.querySelectorAll(".nav-btn").forEach(b => b.classList.toggle("active", b.dataset.view === state.view));
  document.getElementById("topbarCrumb").textContent = `SYS // ${VIEW_TITLES[state.view] || state.view}${comp ? " // " + comp.name.toUpperCase() : ""}`;
}

async function renderView() {
  renderChrome();
  const root = document.getElementById("mainContent");
  try {
    if (state.view === "setup") return renderSetup(root);
    if (!state.companyId) {
      root.innerHTML = `<div class="brutal-card"><strong>NO ACTIVE COMPANY.</strong> Go to 01 / COMPANY SETUP to onboard one.</div>`;
      return;
    }
    if (state.view === "profile") return await renderProfile(root);
    if (state.view === "interview") return await renderInterview(root);
    if (state.view === "stack") return await renderStack(root);
    if (state.view === "sources") return await renderSources(root);
    if (state.view === "feed") return await renderFeed(root);
    if (state.view === "brief") return await renderBrief(root);
    if (state.view === "settings") return await renderSettings(root);
  } catch (e) {
    root.innerHTML = `<div class="brutal-card" style="border-color:var(--warning-red-brutal);box-shadow:8px 8px 0 var(--warning-red-brutal);"><strong>[ERROR]</strong> ${esc(e.message)}</div>`;
  }
}

// ============================================================================ 01 SETUP
function renderSetup(root) {
  const ov = state.overview;
  const t = ov.totals;
  const comp = activeCompany();

  root.innerHTML = `
    <div class="split-hero">
      <div class="brutal-hero">
        <div>${tag("SYS // SIGNAL STACK", "black")}${tag("FREE-TIER PIPELINE", "yellow")}${tag("ZERO HARD-CODING")}</div>
        <div class="hero-headline">COMPANY INTELLIGENCE &amp; EXECUTIVE BRIEFING ENGINE</div>
        <p style="max-width:72ch;margin:0 0 1rem 0;">
          Continuous monitoring across <span class="highlight">CUSTOMERS</span>, <span class="highlight">COMPETITORS</span>,
          <span class="highlight">MARKET</span>, and <span class="highlight">INTERNAL</span> signals.
          Every report binds directly to crawled source URLs and strict verbatim quote checks.
        </p>
        <div style="border-top:3px solid #000;padding-top:0.75rem;font-size:0.86rem;line-height:1.9;">
          <strong>LIVE DATABASE METRICS:</strong><br/>
          COMPANIES: <strong>${t.companies}</strong> // APPROVED SOURCES: <strong>${t.approved_sources}</strong> // VERIFIED COMPETITORS: <strong>${t.competitors}</strong><br/>
          COLLECTED RECORDS: <strong>${t.records}</strong> // MATERIAL SIGNALS: <strong>${t.material_signals}</strong> // BRIEFS GENERATED: <strong>${t.briefs}</strong>
        </div>
      </div>

      <div class="brutal-card" style="margin-bottom:0;">
        <h2 class="section-title" style="margin-top:0;">[01] ONBOARD NEW COMPANY</h2>
        <form id="createCompanyForm">
          <div class="mb-2">
            <label class="field-label" for="newCompName">COMPANY NAME</label>
            <input id="newCompName" class="input-text" placeholder="MeetUniversity" required />
          </div>
          <div class="mb-2">
            <label class="field-label" for="newCompUrl">WEBSITE URL</label>
            <input id="newCompUrl" class="input-text" placeholder="https://www.meetuniversity.com" required />
          </div>
          <button type="submit" class="btn btn-primary" style="width:100%;">CREATE &amp; RESEARCH COMPANY</button>
        </form>
      </div>
    </div>

    <h2 class="section-title">CONFIGURED COMPANIES</h2>
    <div class="table-wrap">
      <table class="brutal-table">
        <thead>
          <tr>
            <th>ID</th><th>COMPANY</th><th>WEBSITE</th><th>STAGE</th><th>CTX</th>
            <th>SOURCES</th><th>COMPETITORS</th><th>RECORDS</th><th>SIGNALS</th><th>BRIEFS</th><th>SELECT</th>
          </tr>
        </thead>
        <tbody>
          ${ov.companies.map(c => `
            <tr>
              <td>${c.id}</td>
              <td><strong>${esc(c.name)}</strong></td>
              <td><a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.url)}</a></td>
              <td>${tag(c.stage.toUpperCase(), c.id === state.companyId ? "yellow" : "")}</td>
              <td>v${c.context_version}</td>
              <td>${c.approved_sources}</td>
              <td>${c.competitors}</td>
              <td>${c.records}</td>
              <td>${c.material_signals} / ${c.signals}</td>
              <td>${c.briefs}</td>
              <td><button class="btn btn-sm select-comp-btn" data-id="${c.id}">${c.id === state.companyId ? "ACTIVE" : "OPEN"}</button></td>
            </tr>`).join("")}
        </tbody>
      </table>
    </div>

    ${comp ? `
      <div class="brutal-workflow">
        WORKFLOW FOR ${esc(comp.name.toUpperCase())}: [1] RESEARCH -&gt; [2] AI INTERVIEW -&gt; [3] BUILD SIGNAL STACK -&gt; [4] APPROVE SOURCES -&gt; [5] CRAWL &amp; ANALYSE -&gt; [6] MONDAY BRIEF
      </div>
      <div class="btn-row">
        <button id="rerunResearchBtn" class="btn">RE-RUN INITIAL RESEARCH</button>
        <button id="deleteCompBtn" class="btn btn-danger">DELETE ${esc(comp.name.toUpperCase())}</button>
      </div>` : ""}
  `;

  document.getElementById("createCompanyForm").onsubmit = async (ev) => {
    ev.preventDefault();
    const name = document.getElementById("newCompName").value.trim();
    const url = document.getElementById("newCompUrl").value.trim();
    setBusy(true, `Researching ${name}: crawling site + public web/news search...`);
    try {
      const res = await api("/api/companies", { method: "POST", body: { name, url } });
      state.companyId = res.id;
      localStorage.setItem("ss_company_id", String(res.id));
      showToast(`Created & researched ${name} (${res.research_stats.verified} verified facts, ${res.research_stats.assumptions} assumptions).`);
      await loadOverview();
      state.view = "profile";
      await renderView();
    } catch (e) {
      showToast(e.message, true);
    } finally {
      setBusy(false);
    }
  };

  root.querySelectorAll(".select-comp-btn").forEach(btn => {
    btn.onclick = async () => {
      state.companyId = Number(btn.dataset.id);
      localStorage.setItem("ss_company_id", String(state.companyId));
      await loadOverview();
      renderView();
    };
  });

  const rr = document.getElementById("rerunResearchBtn");
  if (rr) rr.onclick = async () => {
    setBusy(true, `Re-running research for ${comp.name}...`);
    try {
      const res = await api(`/api/companies/${comp.id}/research`, { method: "POST" });
      showToast(`Research refreshed: ${res.stats.verified} verified facts.`);
      await loadOverview();
      renderView();
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };

  const del = document.getElementById("deleteCompBtn");
  if (del) del.onclick = async () => {
    if (!confirm(`Permanently delete ${comp.name} and all its collected records, signals, and briefs?`)) return;
    setBusy(true, `Deleting ${comp.name}...`);
    try {
      await api(`/api/companies/${comp.id}`, { method: "DELETE" });
      state.companyId = null;
      localStorage.removeItem("ss_company_id");
      showToast(`Deleted ${comp.name}.`);
      await loadOverview();
      renderView();
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };
}

// ============================================================================ 02 PROFILE
async function renderProfile(root) {
  const data = await api(`/api/companies/${state.companyId}/profile`);
  const { company: c, research: r, facts, qas, context_audits: audits } = data;
  const verified = facts.filter(f => f.status === "verified");
  const assumptions = facts.filter(f => f.status === "assumption");
  const founder = facts.filter(f => f.status === "founder");

  const tabs = [
    ["verified", `VERIFIED FACTS (${verified.length})`],
    ["assumptions", `ASSUMPTIONS (${assumptions.length})`],
    ["founder", `FOUNDER-PROVIDED (${founder.length})`],
    ["answers", `EDIT INTERVIEW (${qas.length})`],
    ["context", `BUSINESS CONTEXT CHANGE (${audits.length})`],
    ["raw", "RAW RESEARCH EVIDENCE"],
  ];

  let body = "";
  if (state.profileTab === "verified") {
    body = `
      <p class="muted">Directly supported by a fetched website page or public search result (exact URL checked).</p>
      <div class="table-wrap"><table class="brutal-table">
        <thead><tr><th>FIELD</th><th>VERIFIED FACT</th><th>SOURCE URL</th></tr></thead>
        <tbody>${verified.map(f => `<tr><td><strong>${esc(f.field)}</strong></td><td>${esc(f.value)}</td><td><a href="${esc(f.source_url)}" target="_blank" rel="noopener">${esc(f.source_url)}</a></td></tr>`).join("") || `<tr><td colspan="3">No verified facts yet.</td></tr>`}</tbody>
      </table></div>`;
  } else if (state.profileTab === "assumptions") {
    body = `
      <p class="muted">Inferred by AI -- NOT verified. The adaptive interview probes these with the founder.</p>
      <div class="table-wrap"><table class="brutal-table">
        <thead><tr><th>FIELD</th><th>ASSUMPTION</th><th>INFERRED FROM</th></tr></thead>
        <tbody>${assumptions.map(f => `<tr><td><strong>${esc(f.field)}</strong></td><td>${esc(f.value)}</td><td>${esc(f.source_url)}</td></tr>`).join("") || `<tr><td colspan="3">No assumptions recorded.</td></tr>`}</tbody>
      </table></div>
      ${r.research_gaps.length ? `<h2 class="section-title">RESEARCH GAPS</h2><div class="brutal-card"><ul>${r.research_gaps.map(g => `<li>${esc(g)}</li>`).join("")}</ul></div>` : ""}`;
  } else if (state.profileTab === "founder") {
    body = `
      <p class="muted">Structured from the founder interview. Edit cells, add new rows, or remove rows, then save.</p>
      <div id="founderRows">
        ${founder.map((f, i) => `
          <div class="form-row founder-row" data-id="${f.id}">
            <div><label class="field-label">FIELD #${i + 1}</label><input class="input-text f-field" value="${esc(f.field)}" /></div>
            <div style="grid-column:span 2;"><label class="field-label">VALUE</label><input class="input-text f-value" value="${esc(f.value)}" /></div>
            <div style="display:flex;align-items:flex-end;"><button type="button" class="btn btn-sm btn-danger f-del">REMOVE</button></div>
          </div>`).join("")}
      </div>
      <div class="btn-row">
        <button id="addFounderRowBtn" class="btn" type="button">+ ADD FACT ROW</button>
        <button id="saveFounderBtn" class="btn btn-primary" type="button">SAVE FOUNDER FACTS</button>
      </div>`;
  } else if (state.profileTab === "answers") {
    body = `
      <div class="btn-row">
        <button id="rebuildProfileBtn" class="btn btn-primary" type="button">REBUILD STRUCTURED PROFILE FROM ANSWERS</button>
      </div>
      ${qas.map(q => `
        <details class="brutal-acc">
          <summary>Q${String(q.q_no).padStart(2, "0")} ${q.is_followup ? "[FOLLOW-UP] " : ""}[${esc(q.theme)}] -- ${esc(q.question)}</summary>
          <div class="acc-body">
            <label class="field-label">ANSWER</label>
            <textarea class="input-area qa-edit-text" data-id="${q.id}" placeholder="${q.skipped ? "(skipped -- confidential)" : ""}">${esc(q.answer)}</textarea>
            <div class="btn-row"><button class="btn btn-sm qa-save-btn" data-id="${q.id}" type="button">UPDATE ANSWER</button></div>
          </div>
        </details>`).join("") || `<div class="brutal-card">No interview recorded yet.</div>`}`;
  } else if (state.profileTab === "context") {
    body = `
      <div class="brutal-card">
        <p>Describe how the business context changed (new market, segment, product line, or strategic focus). The engine reassesses active <strong>competitors and sources</strong>, removes obsolete ones, validates new candidates, and records a diff report.</p>
        <label class="field-label" for="ctxNote">WHAT CHANGED?</label>
        <textarea id="ctxNote" class="input-area" placeholder="e.g. Shifting focus to postgraduate STEM admissions in Germany & Ireland plus education-loan referrals."></textarea>
        <div class="btn-row"><button id="reassessBtn" class="btn btn-primary" type="button">REASSESS SIGNAL STACK &amp; COMPETITORS</button></div>
      </div>
      ${audits.map(a => `
        <details class="brutal-acc" open>
          <summary>CONTEXT CHANGE DIFF REPORT -- ${esc(fmtDateTime(a.created_at))}</summary>
          <div class="acc-body"><div class="md-body" style="border:none;box-shadow:none;padding:0;">${a.report_html}</div></div>
        </details>`).join("")}`;
  } else {
    body = `
      <div class="brutal-card">
        <h2 class="section-title" style="margin-top:0;">WEBSITE PAGES CRAWLED (${r.pages.length})</h2>
        <ul>${r.pages.map(p => `<li><a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.title || p.url)}</a>${p.error ? ` ${tag("ERR: " + p.error, "red")}` : ""}</li>`).join("")}</ul>
        <h2 class="section-title">PUBLIC SEARCH RESULTS (${r.search_results.length})</h2>
        <ul>${r.search_results.map(x => `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a> -- <span class="muted">${esc((x.snippet || "").slice(0, 180))}</span></li>`).join("")}</ul>
      </div>`;
  }

  root.innerHTML = `
    <h1 class="page-title">02 / INTELLIGENCE PROFILE -- ${esc(c.name)}</h1>
    <div class="brutal-card">
      <div>${tag("INDUSTRY: " + (r.industry || "UNKNOWN"), "black")}${tag("GEO: " + (r.geography || "UNKNOWN"))}${tag("CONTEXT v" + c.context_version, "yellow")}</div>
      <p style="margin:0.75rem 0 0 0;font-weight:700;">${esc(r.one_line)}</p>
    </div>
    ${r.interview_note ? `<div class="brutal-notice"><strong>[DEMO DISCLOSURE]</strong> ${esc(r.interview_note)}</div>` : ""}
    <div class="tabs">${tabs.map(([id, lbl]) => `<button class="tab-btn ${state.profileTab === id ? "active" : ""}" data-tab="${id}">${lbl}</button>`).join("")}</div>
    ${body}
  `;

  root.querySelectorAll(".tab-btn").forEach(b => {
    b.onclick = () => { state.profileTab = b.dataset.tab; renderProfile(root); };
  });

  if (state.profileTab === "founder") {
    const bindDel = () => root.querySelectorAll(".f-del").forEach(b => { b.onclick = () => b.closest(".founder-row").remove(); });
    bindDel();
    document.getElementById("addFounderRowBtn").onclick = () => {
      const div = document.createElement("div");
      div.className = "form-row founder-row";
      div.dataset.id = "";
      div.innerHTML = `
        <div><label class="field-label">FIELD</label><input class="input-text f-field" placeholder="growth_priorities" /></div>
        <div style="grid-column:span 2;"><label class="field-label">VALUE</label><input class="input-text f-value" placeholder="Enter founder fact..." /></div>
        <div style="display:flex;align-items:flex-end;"><button type="button" class="btn btn-sm btn-danger f-del">REMOVE</button></div>`;
      document.getElementById("founderRows").appendChild(div);
      bindDel();
    };
    document.getElementById("saveFounderBtn").onclick = async () => {
      const rows = [...root.querySelectorAll(".founder-row")].map(el => ({
        id: el.dataset.id ? Number(el.dataset.id) : null,
        field: el.querySelector(".f-field").value,
        value: el.querySelector(".f-value").value,
      })).filter(x => x.value.trim());
      setBusy(true, "Saving founder facts...");
      try {
        const res = await api(`/api/companies/${state.companyId}/founder-facts`, { method: "PUT", body: { facts: rows } });
        showToast(`Saved founder facts (context v${res.context_version}).`);
        await loadOverview();
        await renderProfile(root);
      } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
    };
  }

  if (state.profileTab === "answers") {
    root.querySelectorAll(".qa-save-btn").forEach(btn => {
      btn.onclick = async () => {
        const id = Number(btn.dataset.id);
        const val = root.querySelector(`.qa-edit-text[data-id="${id}"]`).value;
        try {
          await api(`/api/interview/${id}`, { method: "PUT", body: { answer: val } });
          showToast("Answer updated (context version bumped).");
          await loadOverview();
        } catch (e) { showToast(e.message, true); }
      };
    });
    const rb = document.getElementById("rebuildProfileBtn");
    if (rb) rb.onclick = async () => {
      setBusy(true, "Structuring founder interview answers into profile facts...");
      try {
        const res = await api(`/api/companies/${state.companyId}/interview/structure`, { method: "POST" });
        showToast(`Structured ${res.facts_created} founder facts.`);
        await renderProfile(root);
      } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
    };
  }

  if (state.profileTab === "context") {
    document.getElementById("reassessBtn").onclick = async () => {
      const note = document.getElementById("ctxNote").value.trim();
      if (!note) return showToast("Describe what changed first.", true);
      setBusy(true, "Reassessing competitors & sources against new context...");
      try {
        const res = await api(`/api/companies/${state.companyId}/context-change`, { method: "POST", body: { note } });
        showToast(`Reassessment complete: removed ${res.removed}, added ${res.added} sources.`);
        await loadOverview();
        await renderProfile(root);
      } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
    };
  }
}

// ============================================================================ 03 INTERVIEW
async function renderInterview(root) {
  const data = await api(`/api/companies/${state.companyId}/interview`);
  const comp = activeCompany();
  const pct = Math.min(100, Math.round((data.n_main_done / data.max_main) * 100));
  const doneQas = data.qas.filter(q => q.answered || q.skipped);

  let activeBlock = "";
  if (data.complete) {
    activeBlock = `
      <div class="brutal-card" style="background:var(--yellow-highlight-brutal);">
        <strong>[INTERVIEW COMPLETE]</strong> All ${data.max_main} main themes covered. Answers remain editable on 02 / Intelligence Profile.
        <div class="btn-row">
          ${!data.has_founder_facts ? `<button id="structBtn" class="btn btn-primary">BUILD STRUCTURED PROFILE FROM INTERVIEW</button>` : `<button id="goStackBtn" class="btn btn-primary">OPEN 04 / SIGNAL STACK</button>`}
        </div>
      </div>`;
  } else if (data.stage === "created") {
    activeBlock = `<div class="brutal-card">Run initial research on 01 / Company Setup before starting the interview.</div>`;
  } else if (data.pending) {
    const pq = data.pending;
    activeBlock = `
      <div class="brutal-card">
        <div class="mb-1">${tag("Q" + String(pq.q_no).padStart(2, "0"), "black")}${pq.is_followup ? tag("FOLLOW-UP", "yellow") : tag(pq.theme)}</div>
        <div style="font-size:1.05rem;font-weight:700;margin-bottom:0.4rem;">${esc(pq.question)}</div>
        <div class="muted mb-2">RATIONALE: ${esc(pq.rationale)}</div>
        <label class="field-label" for="ansInput">YOUR ANSWER</label>
        <textarea id="ansInput" class="input-area" placeholder="Type founder response..."></textarea>
        <div class="btn-row">
          <button id="submitAnsBtn" class="btn btn-primary" type="button">SUBMIT ANSWER</button>
          <button id="skipAnsBtn" class="btn" type="button">SKIP (CONFIDENTIAL)</button>
        </div>
      </div>`;
  } else {
    activeBlock = `
      <div class="brutal-card">
        <button id="genNextQBtn" class="btn btn-primary" type="button">GENERATE NEXT ADAPTIVE QUESTION</button>
      </div>`;
  }

  root.innerHTML = `
    <h1 class="page-title">03 / ADAPTIVE AI INTERVIEW -- ${esc(comp.name)}</h1>
    ${data.interview_note ? `<div class="brutal-notice"><strong>[DEMO DISCLOSURE]</strong> ${esc(data.interview_note)}</div>` : ""}
    <div class="brutal-card">
      <div class="progress-label">INTERVIEW PROGRESS: ${data.n_main_done} / ${data.max_main} MAIN QUESTIONS (+ UP TO ${data.max_followups} FOLLOW-UPS)</div>
      <div class="progress-track"><div class="progress-fill" style="width:${pct}%"></div></div>
    </div>

    ${doneQas.map(q => `
      <div class="qa-pair">
        <div class="qa-q">
          <div class="mb-1">${tag("Q" + String(q.q_no).padStart(2, "0"), "black")}${q.is_followup ? tag("FOLLOW-UP", "yellow") : tag(q.theme)}</div>
          <strong>${esc(q.question)}</strong>
        </div>
        <div class="qa-a">
          <div class="mb-1">${tag("FOUNDER RESPONSE", q.skipped ? "yellow" : "")}</div>
          ${q.skipped ? `<span class="highlight">SKIPPED // CONFIDENTIAL</span>` : esc(q.answer)}
        </div>
      </div>`).join("")}

    ${activeBlock}
  `;

  const genBtn = document.getElementById("genNextQBtn");
  if (genBtn) genBtn.onclick = async () => {
    setBusy(true, "Generating next adaptive question from profile & prior answers...");
    try {
      await api(`/api/companies/${state.companyId}/interview/next`, { method: "POST" });
      await renderInterview(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };

  const subBtn = document.getElementById("submitAnsBtn");
  if (subBtn) subBtn.onclick = async () => {
    const answer = document.getElementById("ansInput").value.trim();
    if (!answer) return showToast("Enter an answer or click SKIP.", true);
    setBusy(true, "Saving answer & generating next question...");
    try {
      await api(`/api/interview/${data.pending.id}/answer`, { method: "POST", body: { answer } });
      await api(`/api/companies/${state.companyId}/interview/next`, { method: "POST" });
      await renderInterview(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };

  const skpBtn = document.getElementById("skipAnsBtn");
  if (skpBtn) skpBtn.onclick = async () => {
    setBusy(true, "Skipping confidential question & generating next...");
    try {
      await api(`/api/interview/${data.pending.id}/skip`, { method: "POST" });
      await api(`/api/companies/${state.companyId}/interview/next`, { method: "POST" });
      await renderInterview(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };

  const stBtn = document.getElementById("structBtn");
  if (stBtn) stBtn.onclick = async () => {
    setBusy(true, "Structuring founder answers...");
    try {
      const res = await api(`/api/companies/${state.companyId}/interview/structure`, { method: "POST" });
      showToast(`Created ${res.facts_created} structured founder facts.`);
      await loadOverview();
      await renderInterview(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };

  const goStack = document.getElementById("goStackBtn");
  if (goStack) goStack.onclick = () => { state.view = "stack"; renderView(); };
}

// ============================================================================ 04 STACK
async function renderStack(root) {
  const data = await api(`/api/companies/${state.companyId}/stack`);
  const comp = activeCompany();
  const activeSrcs = data.sources.filter(x => x.status !== "removed");
  const approved = activeSrcs.filter(x => x.status === "approved");

  // Asymmetric 2-column alternating competitor rows
  let compHtml = "";
  for (let i = 0; i < data.competitors.length; i += 2) {
    const pair = data.competitors.slice(i, i + 2);
    const gridCls = (i / 2) % 2 === 0 ? "grid-asym-a" : "grid-asym-b";
    compHtml += `<div class="${gridCls}">${pair.map((cp, j) => `
      <div class="brutal-card ${j === 1 ? "offset" : ""}">
        <div class="mb-1">
          ${tag(cp.kind.toUpperCase(), "black")}
          ${cp.verified ? tag("VERIFIED", "yellow") : ""}
          ${tag("SIGNALS: " + cp.material_signals)}
        </div>
        <div style="font-size:1.1rem;font-weight:700;margin-bottom:4px;">
          <a href="${esc(cp.url)}" target="_blank" rel="noopener">${esc(cp.name.toUpperCase())}</a>
          ${cp.evidence_url ? ` // <a href="${esc(cp.evidence_url)}" target="_blank" rel="noopener">EVIDENCE</a>` : ""}
        </div>
        <div class="mono-sm mb-1">${esc(cp.description)}</div>
        <div style="border-top:2px solid #000;padding-top:6px;font-size:0.84rem;">
          <strong>WHY IT MATTERS:</strong> ${esc(cp.why_relevant)}
        </div>
      </div>`).join("")}</div>`;
  }

  const catTables = ["customers", "competitors", "market", "internal"].map(cat => {
    const group = activeSrcs.filter(x => x.category === cat);
    return `
      <h2 class="section-title">${CAT_LABELS[cat]} (${group.length})</h2>
      <div class="table-wrap"><table class="brutal-table">
        <thead><tr><th>STATUS</th><th>NAME</th><th>TYPE</th><th>REASON FOR INCLUSION</th><th>SPECIFIC</th><th>RECENT</th><th>CREDIBLE</th><th>TARGET</th></tr></thead>
        <tbody>
          ${group.map(x => `
            <tr>
              <td>${tag(x.status.toUpperCase(), x.status === "approved" ? "yellow" : x.status === "dead" ? "red" : "")}</td>
              <td><strong>${esc(x.name)}</strong></td>
              <td>${esc(x.type)}</td>
              <td>${esc(x.reason)}</td>
              <td>${miniBar(x.specificity)}</td>
              <td>${miniBar(x.recency)}</td>
              <td>${miniBar(x.credibility)}</td>
              <td>${x.url.startsWith("http") ? `<a href="${esc(x.url)}" target="_blank" rel="noopener">LINK</a>` : esc(x.url)}</td>
            </tr>`).join("") || `<tr><td colspan="8">No sources in this category.</td></tr>`}
        </tbody>
      </table></div>`;
  }).join("");

  root.innerHTML = `
    <h1 class="page-title">04 / SIGNAL STACK -- ${esc(comp.name)}</h1>
    <div class="btn-row">
      <button id="buildStackBtn" class="btn btn-primary">BUILD / REBUILD SIGNAL STACK</button>
      <button id="approveRecBtn" class="btn">APPROVE ALL RECOMMENDED</button>
    </div>
    <div class="metrics-row">
      <div class="metric-box"><div class="metric-label">APPROVED SOURCES</div><div class="metric-value">${approved.length}</div></div>
      ${["customers", "competitors", "market", "internal"].map(cat => `
        <div class="metric-box">
          <div class="metric-label">${cat.toUpperCase()}</div>
          <div class="metric-value">${approved.filter(x => x.category === cat).length} / ${activeSrcs.filter(x => x.category === cat).length}</div>
        </div>`).join("")}
    </div>
    <h2 class="section-title">COMPETITOR &amp; SUBSTITUTE PROFILES (${data.competitors.length})</h2>
    ${compHtml || `<div class="brutal-card">No competitors built yet. Click BUILD / REBUILD SIGNAL STACK above.</div>`}
    ${catTables}
  `;

  document.getElementById("buildStackBtn").onclick = async () => {
    setBusy(true, "Discovering & validating competitors and Signal Stack sources...");
    try {
      const res = await api(`/api/companies/${state.companyId}/stack/build`, { method: "POST" });
      showToast(`Built stack: ${res.competitors} competitors, ${res.sources_created} sources (${res.recommended} recommended).`);
      await loadOverview();
      await renderStack(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };

  document.getElementById("approveRecBtn").onclick = async () => {
    try {
      const res = await api(`/api/companies/${state.companyId}/sources/approve-recommended`, { method: "POST" });
      showToast(`Approved ${res.approved} recommended sources.`);
      await loadOverview();
      await renderStack(root);
    } catch (e) { showToast(e.message, true); }
  };
}

// ============================================================================ 05 SOURCE MANAGER
async function renderSources(root) {
  const [stack, hist] = await Promise.all([
    api(`/api/companies/${state.companyId}/stack`),
    api(`/api/companies/${state.companyId}/sources/history`),
  ]);
  const comp = activeCompany();
  const tabs = [
    ["list", `SOURCES & HEALTH (${stack.sources.length})`],
    ["add", "ADD SOURCE"],
    ["internal", `INTERNAL UPLOADS (${hist.internal_docs.length})`],
    ["history", `CRAWL HISTORY & DUPLICATES (${hist.crawl_runs.length})`],
  ];

  let body = "";
  if (state.sourceTab === "list") {
    const filtered = stack.sources.filter(x => state.sourceStatuses.has(x.status));
    body = `
      <div class="chip-group mb-2">
        ${["pending", "approved", "rejected", "dead", "removed"].map(st => `
          <label class="chip-label">
            <input type="checkbox" class="st-filter-cb" value="${st}" ${state.sourceStatuses.has(st) ? "checked" : ""} />
            ${st.toUpperCase()}
          </label>`).join("")}
      </div>
      <div class="btn-row">
        <button id="bulkAppr" class="btn btn-primary btn-sm">APPROVE SELECTED</button>
        <button id="bulkRej" class="btn btn-sm">REJECT SELECTED</button>
        <button id="bulkRem" class="btn btn-danger btn-sm">REMOVE SELECTED</button>
        <button id="bulkCrawl" class="btn btn-sm">CRAWL SELECTED</button>
        <button id="bulkRec" class="btn btn-sm">APPROVE ALL RECOMMENDED</button>
      </div>
      <div class="table-wrap"><table class="brutal-table">
        <thead>
          <tr><th>SEL</th><th>ID</th><th>STATUS</th><th>HEALTH</th><th>CAT</th><th>NAME</th><th>TYPE</th><th>REC</th><th>ITEMS</th><th>FAILS</th><th>BY</th><th>LAST ERROR</th></tr>
        </thead>
        <tbody>
          ${filtered.map(x => {
            const hlth = x.fail_count || x.status === "dead" ? tag("FAIL", "red") : x.last_success ? tag("OK", "yellow") : tag("NEW");
            return `
              <tr>
                <td><input type="checkbox" class="src-sel-cb" value="${x.id}" ${state.selectedSourceIds.has(x.id) ? "checked" : ""} /></td>
                <td>${x.id}</td>
                <td>${tag(x.status.toUpperCase(), x.status === "approved" ? "black" : "")}</td>
                <td>${hlth}</td>
                <td>${esc(x.category.toUpperCase())}</td>
                <td><strong>${esc(x.name)}</strong><div class="muted">${esc(x.reason.slice(0, 120))}</div></td>
                <td>${esc(x.type)}</td>
                <td>${x.recommended ? "YES" : "NO"}</td>
                <td>${x.items_total}</td>
                <td>${x.fail_count}</td>
                <td>${esc(x.discovered_by)}</td>
                <td class="mono-sm">${esc((x.last_error || "").slice(0, 100))}</td>
              </tr>`;
          }).join("") || `<tr><td colspan="12">No sources match selected statuses.</td></tr>`}
        </tbody>
      </table></div>`;
  } else if (state.sourceTab === "add") {
    body = `
      <div class="brutal-card">
        <form id="addSrcForm">
          <div class="form-row">
            <div>
              <label class="field-label" for="srcCat">CATEGORY</label>
              <select id="srcCat" class="input-select">
                <option value="customers">CUSTOMERS</option>
                <option value="competitors">COMPETITORS</option>
                <option value="market">MARKET</option>
              </select>
            </div>
            <div>
              <label class="field-label" for="srcKind">SOURCE TYPE</label>
              <select id="srcKind" class="input-select">
                <option value="site">SITE / RSS URL (AUTO-DETECT)</option>
                <option value="news_query">NEWS QUERY</option>
                <option value="web_search">WEB SEARCH (e.g. site:reddit.com ...)</option>
                <option value="hn_query">HACKER NEWS QUERY</option>
              </select>
            </div>
          </div>
          <div class="form-row">
            <div><label class="field-label" for="srcVal">URL OR SEARCH QUERY</label><input id="srcVal" class="input-text" required /></div>
            <div><label class="field-label" for="srcName">DISPLAY NAME</label><input id="srcName" class="input-text" /></div>
          </div>
          <div class="mb-2">
            <label class="field-label" for="srcReason">REASON FOR MONITORING</label>
            <textarea id="srcReason" class="input-area"></textarea>
          </div>
          <button type="submit" class="btn btn-primary">VALIDATE &amp; ADD SOURCE</button>
        </form>
      </div>`;
  } else if (state.sourceTab === "internal") {
    body = `
      <div class="brutal-card">
        <p>Upload CRM exports, sales/support transcripts, meeting notes, or internal reports (<strong>CSV, Excel, PDF, TXT</strong>). Tables compute exact aggregate frequency counts before chunking.</p>
        <p class="muted">Privacy note: uploaded content is sent to the configured free-tier LLM provider; use synthetic data for public demos. Scanned/image-only PDFs without embedded text require OCR first.</p>
        <form id="uploadInternalForm">
          <div class="form-row">
            <div><label class="field-label" for="intLabel">DISCLOSURE LABEL (SHOWN IN BRIEFS)</label><input id="intLabel" class="input-text" placeholder="SYNTHETIC SAMPLE TEST DATA -- demo upload" /></div>
            <div><label class="field-label" for="intFile">FILE</label><input id="intFile" type="file" class="input-text" accept=".csv,.xlsx,.xls,.pdf,.txt,.md" required /></div>
          </div>
          <button type="submit" class="btn btn-primary">INGEST FILE</button>
        </form>
      </div>
      <div class="table-wrap"><table class="brutal-table">
        <thead><tr><th>FILE</th><th>TYPE</th><th>LABEL</th><th>UPLOADED</th><th>CHARS</th></tr></thead>
        <tbody>${hist.internal_docs.map(d => `<tr><td><strong>${esc(d.filename)}</strong></td><td>${esc(d.kind.toUpperCase())}</td><td>${esc(d.label)}</td><td>${esc(fmtDateTime(d.uploaded_at))}</td><td>${d.chars}</td></tr>`).join("") || `<tr><td colspan="5">No internal files uploaded.</td></tr>`}</tbody>
      </table></div>`;
  } else {
    body = `
      <h2 class="section-title" style="margin-top:0;">CRAWL RUNS (${hist.crawl_runs.length})</h2>
      <div class="table-wrap"><table class="brutal-table">
        <thead><tr><th>RUN</th><th>TRIGGER</th><th>STARTED</th><th>STATUS</th><th>SOURCES</th><th>SKIPPED</th><th>NEW</th><th>DUPS</th><th>CHANGED</th><th>ERRORS</th></tr></thead>
        <tbody>
          ${hist.crawl_runs.map(r => `
            <tr>
              <td>#${r.id}</td>
              <td>${esc(r.trigger.toUpperCase())}</td>
              <td>${esc(fmtDateTime(r.started_at))}</td>
              <td>${tag(r.status.toUpperCase(), r.status === "failed" ? "red" : r.status === "success" ? "yellow" : "")}</td>
              <td>${r.stats.sources ?? "-"}</td>
              <td>${r.stats.skipped_fresh ?? 0}</td>
              <td>${r.stats.new ?? 0}</td>
              <td>${r.stats.duplicates ?? 0}</td>
              <td>${r.stats.changed ?? 0}</td>
              <td>${r.stats.errors ?? 0}</td>
            </tr>`).join("") || `<tr><td colspan="10">No crawl runs yet.</td></tr>`}
        </tbody>
      </table></div>
      ${hist.crawl_runs.slice(0, 3).map(r => `
        <details class="brutal-acc">
          <summary>PER-SOURCE DETAIL FOR CRAWL RUN #${r.id} (${esc(fmtDateTime(r.started_at))})</summary>
          <div class="acc-body">
            <div class="table-wrap" style="margin:0;"><table class="brutal-table">
              <thead><tr><th>SOURCE</th><th>FETCHED</th><th>NEW</th><th>DUPS</th><th>CHANGED</th><th>ERROR / NOTE</th></tr></thead>
              <tbody>${(r.per_source || []).map(p => `<tr><td>${esc(p.name)}</td><td>${p.fetched ?? 0}</td><td>${p.new ?? 0}</td><td>${p.duplicates ?? 0}</td><td>${p.changed ?? 0}</td><td>${esc(p.error || "")}</td></tr>`).join("")}</tbody>
            </table></div>
          </div>
        </details>`).join("")}
      <h2 class="section-title">DUPLICATES DETECTED (${hist.duplicates.length})</h2>
      <div class="table-wrap"><table class="brutal-table">
        <thead><tr><th>ITEM</th><th>TITLE</th><th>DUPLICATE OF</th><th>URL</th></tr></thead>
        <tbody>${hist.duplicates.map(d => `<tr><td>#${d.id}</td><td>${esc(d.title)}</td><td>#${d.duplicate_of}</td><td><a href="${esc(d.url)}" target="_blank" rel="noopener">LINK</a></td></tr>`).join("") || `<tr><td colspan="4">No duplicates flagged.</td></tr>`}</tbody>
      </table></div>`;
  }

  root.innerHTML = `
    <h1 class="page-title">05 / SOURCE MANAGER -- ${esc(comp.name)}</h1>
    <div class="tabs">${tabs.map(([id, lbl]) => `<button class="tab-btn ${state.sourceTab === id ? "active" : ""}" data-tab="${id}">${lbl}</button>`).join("")}</div>
    ${body}
  `;

  root.querySelectorAll(".tab-btn").forEach(b => {
    b.onclick = () => { state.sourceTab = b.dataset.tab; renderSources(root); };
  });

  if (state.sourceTab === "list") {
    root.querySelectorAll(".st-filter-cb").forEach(cb => {
      cb.onchange = () => {
        if (cb.checked) state.sourceStatuses.add(cb.value);
        else state.sourceStatuses.delete(cb.value);
        renderSources(root);
      };
    });
    root.querySelectorAll(".src-sel-cb").forEach(cb => {
      cb.onchange = () => {
        const id = Number(cb.value);
        if (cb.checked) state.selectedSourceIds.add(id);
        else state.selectedSourceIds.delete(id);
      };
    });
    const doBulk = async (status) => {
      const ids = [...state.selectedSourceIds];
      if (!ids.length) return showToast("Select at least one source checkbox.", true);
      try {
        const res = await api(`/api/companies/${state.companyId}/sources/bulk-status`, { method: "POST", body: { ids, status } });
        state.selectedSourceIds.clear();
        showToast(`Updated ${res.updated} source(s) to ${status.toUpperCase()}.`);
        await loadOverview();
        await renderSources(root);
      } catch (e) { showToast(e.message, true); }
    };
    document.getElementById("bulkAppr").onclick = () => doBulk("approved");
    document.getElementById("bulkRej").onclick = () => doBulk("rejected");
    document.getElementById("bulkRem").onclick = () => doBulk("removed");
    document.getElementById("bulkCrawl").onclick = async () => {
      const ids = [...state.selectedSourceIds];
      if (!ids.length) return showToast("Select at least one source to crawl.", true);
      setBusy(true, `Crawling ${ids.length} selected source(s)...`);
      try {
        const res = await api(`/api/companies/${state.companyId}/sources/crawl`, { method: "POST", body: { ids } });
        showToast(`Crawl done: ${res.new} new items, ${res.duplicates} duplicates, ${res.errors} errors.`);
        await loadOverview();
        await renderSources(root);
      } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
    };
    document.getElementById("bulkRec").onclick = async () => {
      try {
        const res = await api(`/api/companies/${state.companyId}/sources/approve-recommended`, { method: "POST" });
        showToast(`Approved ${res.approved} recommended sources.`);
        await loadOverview();
        await renderSources(root);
      } catch (e) { showToast(e.message, true); }
    };
  }

  if (state.sourceTab === "add") {
    document.getElementById("addSrcForm").onsubmit = async (ev) => {
      ev.preventDefault();
      setBusy(true, "Validating robots.txt, liveness, and recency...");
      try {
        const res = await api(`/api/companies/${state.companyId}/sources`, {
          method: "POST",
          body: {
            category: document.getElementById("srcCat").value,
            kind: document.getElementById("srcKind").value,
            value: document.getElementById("srcVal").value,
            name: document.getElementById("srcName").value,
            reason: document.getElementById("srcReason").value,
          },
        });
        showToast(`Added '${res.name}' (${res.status.toUpperCase()} / ${res.type}).`);
        state.sourceTab = "list";
        await loadOverview();
        await renderSources(root);
      } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
    };
  }

  if (state.sourceTab === "internal") {
    document.getElementById("uploadInternalForm").onsubmit = async (ev) => {
      ev.preventDefault();
      const fileInput = document.getElementById("intFile");
      if (!fileInput.files.length) return;
      const fd = new FormData();
      fd.append("file", fileInput.files[0]);
      fd.append("label", document.getElementById("intLabel").value);
      setBusy(true, `Ingesting ${fileInput.files[0].name}...`);
      try {
        const res = await api(`/api/companies/${state.companyId}/internal/upload`, { method: "POST", body: fd });
        showToast(`Ingested ${res.filename} (${res.kind}, ${res.chars} chars).`);
        await loadOverview();
        await renderSources(root);
      } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
    };
  }
}

// ============================================================================ 06 INTELLIGENCE FEED
async function renderFeed(root) {
  state.feedData = await api(`/api/companies/${state.companyId}/feed`);
  drawFeed(root);
}

function drawFeed(root) {
  const data = state.feedData;
  const comp = activeCompany();
  const f = state.feedFilters;
  const compNames = [...new Set(data.signals.map(s => s.competitor_name).filter(Boolean))].sort();
  const verNames = [...new Set(data.signals.map(s => s.verification_status).filter(Boolean))].sort();
  const sentNames = [...new Set(data.signals.map(s => s.sentiment).filter(Boolean))].sort();

  const filtered = data.signals.filter(sg => {
    if (!f.cats.has(sg.category) || !f.types.has(sg.signal_type)) return false;
    if (f.materialOnly && !sg.material) return false;
    if (f.comps.size && !f.comps.has(sg.competitor_name)) return false;
    if (f.vers.size && !f.vers.has(sg.verification_status)) return false;
    if (f.sents.size && !f.sents.has(sg.sentiment)) return false;
    if (sg.relevance < f.minRel || sg.impact < f.minImp) return false;
    const pub = sg.happened_at || sg.published_at;
    if (f.dateBasis === "pub") {
      if (!pub) {
        if (!f.incUndated) return false;
      } else {
        const d = pub.slice(0, 10);
        if (d < f.from || d > f.to) return false;
      }
    } else {
      const d = (sg.discovered_at || "").slice(0, 10);
      if (d < f.from || d > f.to) return false;
    }
    return true;
  });

  filtered.sort((a, b) => {
    if (f.sort === "score") return b.score - a.score;
    const pa = a.happened_at || a.published_at || "";
    const pb = b.happened_at || b.published_at || "";
    if (Boolean(pa) !== Boolean(pb)) return pb ? 1 : -1;
    return (pb || b.discovered_at || "").localeCompare(pa || a.discovered_at || "");
  });

  root.innerHTML = `
    <h1 class="page-title">06 / INTELLIGENCE FEED -- ${esc(comp.name)}</h1>
    <div class="metrics-row">
      <div class="metric-box"><div class="metric-label">COLLECTED RECORDS</div><div class="metric-value">${data.counts.collected_records}</div></div>
      <div class="metric-box"><div class="metric-label">ANALYSED SIGNALS</div><div class="metric-value">${data.counts.analysed_signals}</div></div>
      <div class="metric-box"><div class="metric-label">MATERIAL SIGNALS</div><div class="metric-value">${data.counts.material_signals}</div></div>
      <div class="metric-box"><div class="metric-label">VERBATIM QUOTES</div><div class="metric-value">${data.counts.verbatim_quotes}</div></div>
    </div>

    <details class="brutal-acc" open>
      <summary>FILTER CONTROLS</summary>
      <div class="acc-body">
        <div class="mb-2">
          <div class="field-label">CATEGORIES</div>
          <div class="chip-group">
            ${["customers", "competitors", "market", "internal"].map(c => `<label class="chip-label"><input type="checkbox" class="f-cat" value="${c}" ${f.cats.has(c) ? "checked" : ""} />${CAT_LABELS[c]}</label>`).join("")}
          </div>
        </div>
        <div class="form-row">
          <div>
            <div class="field-label">SIGNAL TYPE</div>
            <div class="chip-group">
              ${["opportunity", "threat", "neutral"].map(t => `<label class="chip-label"><input type="checkbox" class="f-type" value="${t}" ${f.types.has(t) ? "checked" : ""} />${t.toUpperCase()}</label>`).join("")}
            </div>
          </div>
          <div>
            <label class="field-label" for="fComp">COMPETITOR</label>
            <select id="fComp" class="input-select">
              <option value="">ALL COMPETITORS</option>
              ${compNames.map(n => `<option value="${esc(n)}" ${f.comps.has(n) ? "selected" : ""}>${esc(n)}</option>`).join("")}
            </select>
          </div>
          <div>
            <label class="field-label" for="fVer">VERIFICATION</label>
            <select id="fVer" class="input-select">
              <option value="">ALL CLASSES</option>
              ${verNames.map(v => `<option value="${esc(v)}" ${f.vers.has(v) ? "selected" : ""}>${esc(v.replaceAll("_", " ").toUpperCase())}</option>`).join("")}
            </select>
          </div>
          <div>
            <label class="field-label" for="fSent">SENTIMENT</label>
            <select id="fSent" class="input-select">
              <option value="">ALL SENTIMENTS</option>
              ${sentNames.map(v => `<option value="${esc(v)}" ${f.sents.has(v) ? "selected" : ""}>${esc(v.toUpperCase())}</option>`).join("")}
            </select>
          </div>
        </div>
        <div class="form-row">
          <div><label class="field-label" for="fRel">MIN RELEVANCE (${f.minRel}/5)</label><input id="fRel" type="range" min="1" max="5" value="${f.minRel}" style="width:100%;" /></div>
          <div><label class="field-label" for="fImp">MIN IMPACT (${f.minImp}/5)</label><input id="fImp" type="range" min="1" max="5" value="${f.minImp}" style="width:100%;" /></div>
          <div>
            <label class="field-label" for="fBasis">DATE BASIS</label>
            <select id="fBasis" class="input-select">
              <option value="pub" ${f.dateBasis === "pub" ? "selected" : ""}>PUBLICATION DATE</option>
              <option value="disc" ${f.dateBasis === "disc" ? "selected" : ""}>DISCOVERY DATE</option>
            </select>
          </div>
          <div><label class="field-label" for="fFrom">FROM DATE</label><input id="fFrom" type="date" class="input-text" value="${f.from}" /></div>
          <div><label class="field-label" for="fTo">TO DATE</label><input id="fTo" type="date" class="input-text" value="${f.to}" /></div>
        </div>
        <div class="btn-row">
          <label class="chip-label"><input type="checkbox" id="fUndated" ${f.incUndated ? "checked" : ""} />INCLUDE UNDATED ITEMS</label>
          <label class="chip-label"><input type="checkbox" id="fMat" ${f.materialOnly ? "checked" : ""} />MATERIAL ONLY</label>
          <label class="chip-label"><input type="radio" name="fSort" value="chrono" ${f.sort === "chrono" ? "checked" : ""} />CHRONOLOGICAL</label>
          <label class="chip-label"><input type="radio" name="fSort" value="score" ${f.sort === "score" ? "checked" : ""} />BY RANK SCORE</label>
        </div>
      </div>
    </details>

    <div class="brutal-workflow">
      SHOWING ${filtered.length} SIGNALS // BASIS: ${f.dateBasis === "pub" ? "PUBLICATION DATE" : "DISCOVERY DATE"} (${f.from} -&gt; ${f.to})${f.dateBasis === "pub" && f.incUndated ? " // UNDATED INCLUDED" : ""}
    </div>

    ${filtered.slice(0, 200).map(sg => {
      const pub = sg.happened_at || sg.published_at;
      const dtLbl = pub ? fmtDate(pub) : `DATE UNKNOWN (DISC ${fmtDate(sg.discovered_at)})`;
      const sVar = sg.signal_type === "threat" ? "red" : sg.signal_type === "opportunity" ? "blue" : "";
      return `
        <details class="brutal-acc">
          <summary>
            <span>
              ${tag(sg.signal_type.toUpperCase(), sVar)}
              ${tag(Math.round(sg.score) + "/100", "yellow")}
              ${tag(dtLbl)}
              ${tag(sg.category.toUpperCase())}
              ${sg.competitor_name ? tag(sg.competitor_name.toUpperCase(), "black") : ""}
              ${sg.sentiment && sg.sentiment !== "unknown" ? tag("SENT: " + sg.sentiment.toUpperCase()) : ""}
              -- ${esc(sg.what_happened.slice(0, 140))}
            </span>
          </summary>
          <div class="acc-body">
            <div class="grid-asym-a">
              <div class="box-evidence">
                <div class="mb-1">
                  ${tag("EVIDENCE // SOURCE FACT", "black")}
                  ${sg.evidence_verified ? tag("VERBATIM QUOTE VERIFIED", "yellow") : tag("RAW SOURCE SNIPPET")}
                </div>
                <div class="quote-block">"${esc(sg.evidence_quote)}"</div>
                <div class="mono-sm">
                  <strong>SOURCE:</strong> <a href="${esc(sg.url)}" target="_blank" rel="noopener">${esc(sg.source_name)}</a><br/>
                  <strong>PUBLISHED:</strong> ${sg.published_at ? fmtDate(sg.published_at) : "UNKNOWN"} // <strong>DISCOVERED:</strong> ${fmtDateTime(sg.discovered_at)}<br/>
                  <strong>CLASS:</strong> ${esc(sg.verification_status.replaceAll("_", " ").toUpperCase())}
                </div>
                ${sg.customer_language ? `<div class="mt-1 mono-sm"><strong>CUSTOMER LANGUAGE:</strong> "${esc(sg.customer_language)}"</div>` : ""}
                ${sg.alternatives_considered ? `<div class="mt-1 mono-sm"><strong>ALTERNATIVES CONSIDERED:</strong> ${esc(sg.alternatives_considered)}</div>` : ""}
              </div>

              <div class="box-interp">
                <div class="mb-1">
                  ${tag("INTERPRETATION // AI ANALYSIS", "blue")}
                  ${tag("SENTIMENT: " + (sg.sentiment || "unknown").toUpperCase())}
                </div>
                <div class="mb-1 mono-sm"><strong>WHY IT MATTERS:</strong> ${esc(sg.why_it_matters)}</div>
                <div class="mb-1 mono-sm"><strong>AREA:</strong> ${esc(sg.business_area || "GENERAL")}</div>
                <div class="mb-1 mono-sm"><strong>CONSIDER:</strong> ${esc(sg.suggested_action)}</div>
                <div style="border-top:2px solid #000;padding-top:6px;font-size:0.8rem;margin-top:8px;">
                  REL ${sg.relevance}/5 | IMP ${sg.impact}/5 | URG ${sg.urgency}/5<br/>
                  RELIABILITY ${sg.source_reliability.toFixed(2)} | EVIDENCE ${sg.evidence_strength.toFixed(2)} | RECENCY ${sg.recency.toFixed(2)} | NOVELTY ${sg.novelty.toFixed(2)}<br/>
                  <strong>WHY RANKED:</strong> ${esc(sg.why_ranked)}
                </div>
              </div>
            </div>
          </div>
        </details>`;
    }).join("") || `<div class="brutal-card">No signals match the active filters.</div>`}

    <details class="brutal-acc mt-2">
      <summary>ALL COLLECTED RAW RECORDS (${data.raw_items.length})</summary>
      <div class="acc-body">
        <div class="table-wrap" style="margin:0;"><table class="brutal-table">
          <thead><tr><th>ID</th><th>CAT</th><th>SOURCE</th><th>TITLE</th><th>PUBLISHED</th><th>DISCOVERED</th><th>DUP</th><th>VER</th><th>ANALYSED</th></tr></thead>
          <tbody>${data.raw_items.map(it => `
            <tr>
              <td>#${it.id}</td>
              <td>${esc(it.category.toUpperCase())}</td>
              <td>${esc(it.source)}</td>
              <td><a href="${esc(it.url)}" target="_blank" rel="noopener">${esc(it.title || it.url)}</a></td>
              <td>${it.published_at ? fmtDate(it.published_at) : "UNKNOWN"}</td>
              <td>${fmtDate(it.discovered_at)}</td>
              <td>${it.duplicate_of ? "#" + it.duplicate_of : "-"}</td>
              <td>v${it.version}</td>
              <td>${it.analyzed ? "YES" : "NO"}</td>
            </tr>`).join("")}</tbody>
        </table></div>
      </div>
    </details>
  `;

  // Wire filters (instant redraw, 0ms latency)
  root.querySelectorAll(".f-cat").forEach(cb => cb.onchange = () => { cb.checked ? f.cats.add(cb.value) : f.cats.delete(cb.value); drawFeed(root); });
  root.querySelectorAll(".f-type").forEach(cb => cb.onchange = () => { cb.checked ? f.types.add(cb.value) : f.types.delete(cb.value); drawFeed(root); });
  document.getElementById("fComp").onchange = (e) => { f.comps = e.target.value ? new Set([e.target.value]) : new Set(); drawFeed(root); };
  document.getElementById("fVer").onchange = (e) => { f.vers = e.target.value ? new Set([e.target.value]) : new Set(); drawFeed(root); };
  document.getElementById("fSent").onchange = (e) => { f.sents = e.target.value ? new Set([e.target.value]) : new Set(); drawFeed(root); };
  document.getElementById("fRel").onchange = (e) => { f.minRel = Number(e.target.value); drawFeed(root); };
  document.getElementById("fImp").onchange = (e) => { f.minImp = Number(e.target.value); drawFeed(root); };
  document.getElementById("fBasis").onchange = (e) => { f.dateBasis = e.target.value; drawFeed(root); };
  document.getElementById("fFrom").onchange = (e) => { f.from = e.target.value; drawFeed(root); };
  document.getElementById("fTo").onchange = (e) => { f.to = e.target.value; drawFeed(root); };
  document.getElementById("fUndated").onchange = (e) => { f.incUndated = e.target.checked; drawFeed(root); };
  document.getElementById("fMat").onchange = (e) => { f.materialOnly = e.target.checked; drawFeed(root); };
  root.querySelectorAll('input[name="fSort"]').forEach(r => r.onchange = () => { f.sort = r.value; drawFeed(root); });
}

// ============================================================================ 07 MONDAY BRIEF
async function renderBrief(root) {
  const data = await api(`/api/companies/${state.companyId}/briefs`);
  const comp = activeCompany();
  const briefs = data.briefs;
  if (briefs.length && (!state.selectedBriefId || !briefs.some(b => b.id === state.selectedBriefId))) {
    state.selectedBriefId = briefs[0].id;
  }
  const br = briefs.find(b => b.id === state.selectedBriefId) || null;

  root.innerHTML = `
    <h1 class="page-title">07 / MONDAY MORNING BRIEF -- ${esc(comp.name)}</h1>
    <div class="brutal-card">
      <div class="btn-row" style="margin:0;">
        <button id="runWeeklyBtn" class="btn btn-primary">RUN FULL WEEKLY PIPELINE</button>
        <button id="runAnalyzeBtn" class="btn">ANALYSE NEW ITEMS ONLY</button>
        <button id="runBriefOnlyBtn" class="btn">REGENERATE BRIEF ONLY</button>
        <select id="briefWinSel" class="input-select" style="width:auto;">
          ${[7, 14, 30, 60].map(d => `<option value="${d}" ${state.briefWindow === d ? "selected" : ""}>WINDOW: ${d} DAYS</option>`).join("")}
        </select>
      </div>
    </div>

    ${!br ? `<div class="brutal-card">No briefs generated yet. Approve sources and run the weekly pipeline above.</div>` : `
      <div class="form-row">
        <div style="grid-column:span 2;">
          <label class="field-label" for="briefHistSel">BRIEF HISTORY</label>
          <select id="briefHistSel" class="input-select">
            ${briefs.map(b => `<option value="${b.id}" ${b.id === br.id ? "selected" : ""}>BRIEF #${String(b.id).padStart(2, "0")} -- ${fmtDateTime(b.created_at)} (${fmtDate(b.period_start)} -> ${fmtDate(b.period_end)})</option>`).join("")}
          </select>
        </div>
        <div style="display:flex;align-items:flex-end;gap:0.5rem;">
          <a class="btn btn-sm" href="/api/briefs/${br.id}/download?fmt=md">DOWNLOAD .MD</a>
          <a class="btn btn-sm" href="/api/briefs/${br.id}/download?fmt=html">DOWNLOAD EMAIL .HTML</a>
        </div>
      </div>

      <div class="tabs">
        <button class="tab-btn ${state.briefTab === "report" ? "active" : ""}" data-tab="report">EXECUTIVE REPORT</button>
        <button class="tab-btn ${state.briefTab === "actions" ? "active" : ""}" data-tab="actions">ACTION TRACKING (${br.actions.length})</button>
      </div>

      ${state.briefTab === "report" ? `<div class="md-body">${br.html}</div>` : `
        <div class="table-wrap"><table class="brutal-table">
          <thead><tr><th>PRIORITY</th><th>ACTION</th><th>REASON</th><th>OWNER</th><th>STATUS</th></tr></thead>
          <tbody>
            ${br.actions.map(a => `
              <tr class="act-row" data-id="${a.id}">
                <td><input class="input-text a-prio" value="${esc(a.priority)}" style="width:72px;" /></td>
                <td><strong>${esc(a.text)}</strong></td>
                <td>${esc(a.reason)}</td>
                <td><input class="input-text a-owner" value="${esc(a.owner)}" /></td>
                <td>
                  <select class="input-select a-status">
                    ${["open", "in_progress", "done"].map(st => `<option value="${st}" ${a.status === st ? "selected" : ""}>${st.toUpperCase()}</option>`).join("")}
                  </select>
                </td>
              </tr>`).join("") || `<tr><td colspan="5">No actions in this brief.</td></tr>`}
          </tbody>
        </table></div>
        ${br.actions.length ? `<button id="saveActsBtn" class="btn btn-primary">SAVE ACTION STATUS</button>` : ""}
      `}
    `}
  `;

  document.getElementById("briefWinSel").onchange = (e) => { state.briefWindow = Number(e.target.value); };
  document.getElementById("runWeeklyBtn").onclick = async () => {
    setBusy(true, "Running full weekly pipeline (crawl -> analyse -> rank -> brief)...");
    try {
      const res = await api(`/api/companies/${state.companyId}/pipeline/weekly`, { method: "POST", body: { days: state.briefWindow } });
      showToast(`Weekly pipeline: ${res.status.toUpperCase()} (brief #${res.brief_id || "-"})`, res.status === "failed");
      state.selectedBriefId = res.brief_id || null;
      await loadOverview();
      await renderBrief(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };
  document.getElementById("runAnalyzeBtn").onclick = async () => {
    setBusy(true, "Analysing un-analysed items...");
    try {
      const res = await api(`/api/companies/${state.companyId}/pipeline/analyze`, { method: "POST" });
      showToast(`Analysed ${res.signals} items (${res.material} material).`);
      await loadOverview();
      await renderBrief(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };
  document.getElementById("runBriefOnlyBtn").onclick = async () => {
    setBusy(true, "Generating Monday Morning Brief...");
    try {
      const res = await api(`/api/companies/${state.companyId}/pipeline/brief`, { method: "POST", body: { days: state.briefWindow } });
      state.selectedBriefId = res.brief_id;
      showToast(`Generated Brief #${res.brief_id}.`);
      await loadOverview();
      await renderBrief(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };

  const bsel = document.getElementById("briefHistSel");
  if (bsel) bsel.onchange = (e) => { state.selectedBriefId = Number(e.target.value); renderBrief(root); };
  root.querySelectorAll(".tab-btn").forEach(b => b.onclick = () => { state.briefTab = b.dataset.tab; renderBrief(root); });

  const saveActs = document.getElementById("saveActsBtn");
  if (saveActs) saveActs.onclick = async () => {
    const actions = [...root.querySelectorAll(".act-row")].map(tr => ({
      id: Number(tr.dataset.id),
      priority: tr.querySelector(".a-prio").value,
      owner: tr.querySelector(".a-owner").value,
      status: tr.querySelector(".a-status").value,
    }));
    try {
      await api(`/api/briefs/${br.id}/actions`, { method: "PUT", body: { actions } });
      showToast("Saved action statuses.");
      await renderBrief(root);
    } catch (e) { showToast(e.message, true); }
  };
}

// ============================================================================ 08 SETTINGS
async function renderSettings(root) {
  const data = await api(`/api/companies/${state.companyId}/settings`);
  const c = data.company;
  const st = data.settings || {};

  root.innerHTML = `
    <h1 class="page-title">08 / SETTINGS &amp; AUTOMATION -- ${esc(c.name)}</h1>

    <div class="brutal-card">
      <h2 class="section-title" style="margin-top:0;">BRIEFING, REFRESH &amp; HEALTH-CHECK SCHEDULE</h2>
      <form id="settingsForm">
        <div class="form-row">
          <div>
            <label class="field-label" for="sDay">BRIEFING DAY</label>
            <select id="sDay" class="input-select">
              ${["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map(d => `<option value="${d}" ${(st.briefing_day || "mon") === d ? "selected" : ""}>${d.toUpperCase()}</option>`).join("")}
            </select>
          </div>
          <div><label class="field-label" for="sTime">BRIEFING TIME (HH:MM)</label><input id="sTime" class="input-text" value="${esc(st.briefing_time || "07:00")}" /></div>
          <div><label class="field-label" for="sTz">TIME ZONE</label><input id="sTz" class="input-text" value="${esc(st.timezone || "Asia/Kolkata")}" /></div>
        </div>
        <div class="form-row">
          <div>
            <label class="field-label" for="sFreq">MONITORING FREQUENCY</label>
            <select id="sFreq" class="input-select">
              <option value="weekly" ${(st.monitoring_frequency || "weekly") === "weekly" ? "selected" : ""}>WEEKLY</option>
              <option value="daily" ${st.monitoring_frequency === "daily" ? "selected" : ""}>DAILY</option>
            </select>
          </div>
          <div>
            <label class="field-label" for="sRefDays">SOURCE REFRESH COOLDOWN (DAYS)</label>
            <input id="sRefDays" type="number" min="0" max="90" class="input-text" value="${st.source_refresh_days ?? 0}" />
          </div>
          <div>
            <label class="field-label" for="sDisc">SOURCE DISCOVERY CADENCE</label>
            <select id="sDisc" class="input-select">
              <option value="monthly" ${(st.source_refresh_frequency || "monthly") === "monthly" ? "selected" : ""}>MONTHLY</option>
              <option value="quarterly" ${st.source_refresh_frequency === "quarterly" ? "selected" : ""}>QUARTERLY</option>
            </select>
          </div>
        </div>
        <div class="form-row">
          <div style="display:flex;align-items:flex-end;">
            <label class="chip-label" style="width:100%;padding:9px;"><input id="sAuditEn" type="checkbox" ${st.monthly_audit_enabled !== false ? "checked" : ""} />ENABLE MONTHLY SOURCE-HEALTH CHECK</label>
          </div>
          <div><label class="field-label" for="sAuditDay">MONTHLY AUDIT DAY (1-28)</label><input id="sAuditDay" type="number" min="1" max="28" class="input-text" value="${st.audit_day_of_month ?? 1}" /></div>
          <div><label class="field-label" for="sAuditTime">MONTHLY AUDIT TIME (HH:MM)</label><input id="sAuditTime" class="input-text" value="${esc(st.monthly_audit_time || st.briefing_time || "07:00")}" /></div>
        </div>
        <button type="submit" class="btn btn-primary">SAVE SETTINGS &amp; UPDATE SCHEDULER</button>
      </form>
    </div>

    <details class="brutal-acc">
      <summary>COMPANY PROFILE UPDATES (NAME, URL, INDUSTRY, GEOGRAPHY)</summary>
      <div class="acc-body">
        <form id="compDetailsForm">
          <div class="form-row">
            <div><label class="field-label" for="cdName">COMPANY NAME</label><input id="cdName" class="input-text" value="${esc(c.name)}" /></div>
            <div><label class="field-label" for="cdUrl">WEBSITE URL</label><input id="cdUrl" class="input-text" value="${esc(c.url)}" /></div>
          </div>
          <div class="mb-2"><label class="field-label" for="cdOne">ONE-LINE DESCRIPTION</label><input id="cdOne" class="input-text" value="${esc(c.one_line)}" /></div>
          <div class="form-row">
            <div><label class="field-label" for="cdInd">INDUSTRY</label><input id="cdInd" class="input-text" value="${esc(c.industry)}" /></div>
            <div><label class="field-label" for="cdGeo">PRIMARY GEOGRAPHY</label><input id="cdGeo" class="input-text" value="${esc(c.geography)}" /></div>
          </div>
          <button type="submit" class="btn btn-primary">UPDATE COMPANY PROFILE</button>
        </form>
      </div>
    </details>

    <h2 class="section-title">SCHEDULER &amp; MANUAL TRIGGERS</h2>
    ${data.scheduler_enabled ? `
      <div class="table-wrap"><table class="brutal-table">
        <thead><tr><th>JOB</th><th>NEXT SCHEDULED RUN</th></tr></thead>
        <tbody>${data.scheduler_jobs.map(j => `<tr><td><strong>${esc(j.name)}</strong></td><td>${esc(j.next_run)}</td></tr>`).join("")}</tbody>
      </table></div>
      <p class="muted">In-process APScheduler active (ENABLE_IN_PROCESS_SCHEDULER=true). Set ENABLE_IN_PROCESS_SCHEDULER=false when delegating solely to GitHub Actions cron; duplicate scheduled runs are blocked automatically via period-key locking.</p>`
      : `<div class="brutal-notice">In-process APScheduler disabled (ENABLE_IN_PROCESS_SCHEDULER=false). Scheduled jobs run exclusively via GitHub Actions cron (.github/workflows/weekly.yml, monthly.yml).</div>`}
    <div class="btn-row">
      <button id="trigWeeklyBtn" class="btn btn-primary">TRIGGER WEEKLY BRIEF NOW</button>
      <button id="trigAuditBtn" class="btn">RUN MONTHLY SOURCE AUDIT NOW</button>
    </div>

    <h2 class="section-title">MONTHLY SOURCE-HEALTH REPORTS (${data.audits.length})</h2>
    ${data.audits.map(a => `
      <details class="brutal-acc">
        <summary>MONTHLY AUDIT -- ${esc(fmtDateTime(a.created_at))}</summary>
        <div class="acc-body"><div class="md-body" style="border:none;box-shadow:none;padding:0;">${a.report_html}</div></div>
      </details>`).join("") || `<div class="brutal-card">No monthly audits recorded yet.</div>`}

    <h2 class="section-title">RUN HISTORY (${data.runs.length})</h2>
    <div class="table-wrap"><table class="brutal-table">
      <thead><tr><th>ID</th><th>JOB</th><th>TRIGGER</th><th>STATUS</th><th>STARTED</th><th>FINISHED</th><th>STATS</th><th>ERROR</th></tr></thead>
      <tbody>
        ${data.runs.map(r => `
          <tr>
            <td>#${r.id}</td>
            <td><strong>${esc(r.job_type)}</strong></td>
            <td>${esc(r.trigger.toUpperCase())}</td>
            <td>${tag(r.status.toUpperCase(), r.status === "failed" ? "red" : r.status === "success" ? "yellow" : "")}</td>
            <td>${fmtDateTime(r.started_at)}</td>
            <td>${fmtDateTime(r.finished_at)}</td>
            <td class="mono-sm">${esc(JSON.stringify(r.stats).slice(0, 160))}</td>
            <td class="mono-sm" style="color:var(--warning-red-brutal);">${esc(r.error)}</td>
          </tr>`).join("")}
      </tbody>
    </table></div>
    <p class="muted">SESSION LLM USAGE: ${esc(JSON.stringify(data.llm_usage))}</p>
  `;

  document.getElementById("settingsForm").onsubmit = async (ev) => {
    ev.preventDefault();
    try {
      await api(`/api/companies/${state.companyId}/settings`, {
        method: "PUT",
        body: {
          briefing_day: document.getElementById("sDay").value,
          briefing_time: document.getElementById("sTime").value,
          timezone: document.getElementById("sTz").value,
          monitoring_frequency: document.getElementById("sFreq").value,
          source_refresh_days: Number(document.getElementById("sRefDays").value) || 0,
          source_refresh_frequency: document.getElementById("sDisc").value,
          monthly_audit_enabled: document.getElementById("sAuditEn").checked,
          audit_day_of_month: Number(document.getElementById("sAuditDay").value) || 1,
          monthly_audit_time: document.getElementById("sAuditTime").value,
        },
      });
      showToast("Settings saved and scheduler updated.");
      await renderSettings(root);
    } catch (e) { showToast(e.message, true); }
  };

  document.getElementById("compDetailsForm").onsubmit = async (ev) => {
    ev.preventDefault();
    try {
      const res = await api(`/api/companies/${state.companyId}/details`, {
        method: "PUT",
        body: {
          name: document.getElementById("cdName").value,
          url: document.getElementById("cdUrl").value,
          one_line: document.getElementById("cdOne").value,
          industry: document.getElementById("cdInd").value,
          geography: document.getElementById("cdGeo").value,
        },
      });
      showToast(`Company profile updated (context v${res.context_version}).`);
      await loadOverview();
      await renderSettings(root);
    } catch (e) { showToast(e.message, true); }
  };

  document.getElementById("trigWeeklyBtn").onclick = async () => {
    setBusy(true, "Running full weekly intelligence pipeline...");
    try {
      const res = await api(`/api/companies/${state.companyId}/pipeline/weekly`, { method: "POST", body: { days: 30 } });
      showToast(`Weekly run: ${res.status.toUpperCase()}`, res.status === "failed");
      await loadOverview();
      await renderSettings(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };

  document.getElementById("trigAuditBtn").onclick = async () => {
    setBusy(true, "Running monthly source-health audit...");
    try {
      const res = await api(`/api/companies/${state.companyId}/audit/monthly`, { method: "POST" });
      showToast(`Monthly audit: ${res.status.toUpperCase()}`, res.status === "failed");
      await loadOverview();
      await renderSettings(root);
    } catch (e) { showToast(e.message, true); } finally { setBusy(false); }
  };
}

// ============================================================================ bootstrap
document.getElementById("companySelect").onchange = async (e) => {
  state.companyId = Number(e.target.value) || null;
  state.selectedBriefId = null;
  state.selectedSourceIds.clear();
  if (state.companyId) localStorage.setItem("ss_company_id", String(state.companyId));
  await loadOverview();
  await renderView();
};

document.querySelectorAll(".nav-btn").forEach(btn => {
  btn.onclick = () => {
    state.view = btn.dataset.view;
    document.getElementById("sidebar").classList.remove("open");
    renderView();
  };
});

document.getElementById("menuToggle").onclick = () => {
  document.getElementById("sidebar").classList.toggle("open");
};

document.getElementById("refreshViewBtn").onclick = async () => {
  await loadOverview();
  await renderView();
  showToast("Refreshed from database.");
};

(async function init() {
  try {
    await loadOverview();
    await renderView();
  } catch (e) {
    document.getElementById("mainContent").innerHTML = `<div class="brutal-card"><strong>[BOOT ERROR]</strong> ${esc(e.message)}</div>`;
  }
})();
