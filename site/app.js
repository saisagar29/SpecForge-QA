/* SpecForge QA — interactive, dependency-free site behaviour. */
(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  const SAMPLES = {
    order: `## ORD-004 — Quantity boundary values
**Requirement:** Quantities of 0 and 1001 must be rejected.
**Request:** POST /api/v1/orders {"sku":"SKU-1","quantity":0,"currency":"USD"}
**Expect:** 422
**Headers:** X-Role: buyer
**Severity:** high
**Tags:** boundary, edge, validation
**Depends:** ORD-001`,
    sla: `## SLA-002 — P1 breach escalation
**Requirement:** Breached P1 policies must escalate within 15 minutes.
**Request:** GET /api/v1/sla/policies/P1?elapsed_minutes=20
**Expect:** 200
**Headers:** X-Timezone: UTC
**Severity:** critical
**Tags:** sla, edge, timezone
**Depends:** SLA-001`,
    fsm: `## FSM-003 — Invalid ticket transition
**Requirement:** Closed tickets must reject transitions.
**Request:** POST /api/v1/tickets/TKT-1/transitions {"from":"closed","to":"new"}
**Expect:** 409
**Headers:** X-Role: agent
**Severity:** high
**Tags:** state, edge, validation
**Depends:** FSM-001`,
  };

  /* ---------- Repository links ---------- */
  const repo = (window.SPECFORGE_REPO || "").replace(/\/$/, "");
  if (repo) {
    const targets = ["#github-link", "#docs-link", "#source-link", "#footer-github"];
    targets.forEach((selector) => {
      const link = $(selector);
      if (!link) return;
      link.href = selector === "#docs-link" ? `${repo}/blob/main/docs/architecture.md` : repo;
      link.textContent = selector === "#docs-link" ? "Architecture guide ↗" : "GitHub ↗";
    });
  }

  /* ---------- Theme ---------- */
  const root = document.documentElement;
  const saved = localStorage.getItem("specforge-theme");
  if (saved) root.dataset.theme = saved;
  $("#theme-toggle").addEventListener("click", () => {
    const next = root.dataset.theme === "light" ? "dark" : "light";
    root.dataset.theme = next;
    localStorage.setItem("specforge-theme", next);
  });

  /* ---------- Mobile menu ---------- */
  const menu = $("#menu-toggle");
  const nav = $("#nav");
  menu.addEventListener("click", () => {
    const open = nav.classList.toggle("open");
    menu.setAttribute("aria-expanded", String(open));
  });
  nav.addEventListener("click", (event) => {
    if (event.target.closest("a")) {
      nav.classList.remove("open");
      menu.setAttribute("aria-expanded", "false");
    }
  });

  /* ---------- Scroll-aware nav and to-top ---------- */
  const sections = $$("main section[id]");
  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        $$(".nav a").forEach((link) => link.classList.toggle("active", link.hash === `#${entry.target.id}`));
      });
    },
    { rootMargin: "-30% 0px -60% 0px" }
  );
  sections.forEach((section) => observer.observe(section));
  const toTop = $("#to-top");
  window.addEventListener("scroll", () => toTop.classList.toggle("visible", window.scrollY > 500), { passive: true });
  toTop.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));

  /* ---------- Animated counters ---------- */
  const counters = $$("[data-count]");
  const counterObserver = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const target = Number(entry.target.dataset.count);
        const started = performance.now();
        const tick = (now) => {
          const progress = Math.min(1, (now - started) / 900);
          entry.target.textContent = String(Math.round(target * (1 - (1 - progress) ** 3)));
          if (progress < 1) requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
        counterObserver.unobserve(entry.target);
      });
    },
    { threshold: 0.5 }
  );
  counters.forEach((counter) => counterObserver.observe(counter));

  /* ---------- Documentation tabs and copy buttons ---------- */
  $$(".doc-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      $$(".doc-tab").forEach((other) => other.classList.toggle("active", other === tab));
      $$(".doc-panel").forEach((panel) => panel.classList.toggle("active", panel.id === `doc-${tab.dataset.doc}`));
    });
  });
  $$(".copy").forEach((button) => {
    button.addEventListener("click", async () => {
      const code = button.parentElement.querySelector("code").textContent;
      try {
        await navigator.clipboard.writeText(code);
        button.textContent = "Copied ✓";
      } catch {
        button.textContent = "Select + copy";
      }
      setTimeout(() => { button.textContent = "Copy"; }, 1600);
    });
  });

  /* ---------- Playground simulation ---------- */
  const clauseInput = $("#clause-input");
  const modeSelect = $("#mode-select");
  const aiToggle = $("#ai-toggle");
  const runButton = $("#run-button");
  const clearButton = $("#clear-button");
  const terminal = $("#terminal");
  const results = $("#results");
  const progressBar = $("#progress-bar");
  const runStatus = $("#run-status");

  $$(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      clauseInput.value = SAMPLES[chip.dataset.sample];
      $$(".chip").forEach((other) => other.classList.toggle("active", other === chip));
    });
  });

  function hash(text) {
    let value = 2166136261;
    for (let i = 0; i < text.length; i += 1) {
      value ^= text.charCodeAt(i);
      value = Math.imul(value, 16777619);
    }
    return Math.abs(value >>> 0);
  }

  function line(text, kind = "dim") {
    const element = document.createElement("div");
    element.className = `line ${kind}`;
    element.textContent = text;
    terminal.appendChild(element);
    terminal.scrollTop = terminal.scrollHeight;
  }

  function parsed() {
    const text = clauseInput.value;
    const heading = text.match(/^##\s+([A-Z]{2,8}-\d{3})[^\n]*—\s*(.+)$/m);
    const expect = text.match(/\*\*Expect:\*\*\s*(\d{3})/);
    const tags = text.match(/\*\*Tags:\*\*\s*(.+)/);
    const depends = text.match(/\*\*Depends:\*\*\s*(.+)/);
    const request = text.match(/\*\*Request:\*\*\s*([A-Z]+)\s+(\S+)/);
    return {
      clause: heading ? heading[1] : "SPEC-000",
      title: heading ? heading[2].trim() : "Untitled clause",
      expect: expect ? Number(expect[1]) : 200,
      tags: tags ? tags[1].split(",").map((tag) => tag.trim().toLowerCase()) : [],
      depends: depends ? depends[1].trim() : "",
      method: request ? request[1] : "GET",
      path: request ? request[2] : "/api/v1/demo",
      valid: Boolean(heading && expect && request),
    };
  }

  function scenarioPlan(clause, tags, useAI) {
    const plan = [{ kind: "happy", title: "Baseline clause verification" }];
    const rules = [
      ["boundary", "edge", "Boundary values and invalid payloads"],
      ["validation", "edge", "Malformed input rejected with 4xx"],
      ["idempotency", "edge", "Replayed idempotency key returns cached result"],
      ["auth|rbac", "edge", "RBAC: viewer cannot perform write"],
      ["sla", "sla", "SLA breach triggers escalation"],
      ["timezone", "edge", "Clock paused timezone keeps SLA intact"],
      ["state|fsm", "state", "Forbidden transition returns 409"],
      ["webhook", "edge", "Out-of-order webhook returns 409"],
    ];
    rules.forEach(([match, kind, title]) => {
      const regex = new RegExp(match);
      if (tags.some((tag) => regex.test(tag))) plan.push({ kind, title });
    });
    if (!plan.some((item) => item.kind === "edge")) plan.push({ kind: "edge", title: "Unexpected payload rejected" });
    if (useAI) plan.push({ kind: "llm", title: "AI-synthesised adversarial probe (opt-in)" });
    return plan.slice(0, 8);
  }

  function renderScenarioList(plan, clause) {
    const list = $("#scenario-list");
    list.replaceChildren();
    plan.forEach((scenario, index) => {
      const row = document.createElement("div");
      row.className = "scenario";
      const kind = document.createElement("span");
      kind.className = "kind";
      kind.textContent = scenario.kind;
      const title = document.createElement("span");
      title.className = "title";
      title.textContent = scenario.title;
      const verdict = document.createElement("span");
      verdict.className = "verdict";
      verdict.textContent = "✓ pass";
      row.append(kind, title, verdict);
      list.appendChild(row);
      row.style.opacity = "0";
      setTimeout(() => { row.style.transition = "opacity .3s"; row.style.opacity = "1"; }, 40 * index);
    });
    $("#plan-id").textContent = `sf-demo-${clause.toLowerCase().replace(/-/g, "")}`;
  }

  function renderGates(seed) {
    const grid = $("#gate-grid");
    grid.replaceChildren();
    const gates = [
      ["p95_latency_ms", (0.8 + (seed % 40) / 10).toFixed(2), "≤ 350 ms"],
      ["p99_latency_ms", (2 + (seed % 90) / 10).toFixed(2), "≤ 800 ms"],
      ["error_rate", "0.000", "≤ 0.01"],
      ["throughput_rps", (8 + (seed % 70) / 10).toFixed(1), "≥ 5 rps"],
    ];
    gates.forEach(([name, actual, limit]) => {
      const cell = document.createElement("div");
      cell.className = "gate";
      const title = document.createElement("b");
      title.textContent = name;
      const detail = document.createElement("span");
      detail.textContent = `${actual} ${limit}`;
      cell.append(title, detail);
      grid.appendChild(cell);
    });
  }

  async function run() {
    const text = clauseInput.value;
    const seed = hash(text + modeSelect.value);
    const clause = parsed();
    const mode = modeSelect.value;
    const useAI = aiToggle.checked;

    runButton.disabled = true;
    terminal.replaceChildren();
    results.hidden = true;
    progressBar.style.width = "0%";

    if (!clause.valid) {
      progressBar.style.width = "100%";
      runStatus.textContent = "invalid spec";
      line("specforge parse --spec-path specs", "info");
      line("parse error: clause must define a '## <ID> — Title' heading, **Request:** and **Expect:** fields", "warn");
      line("nothing executed; fix the clause and forge again", "dim");
      runButton.disabled = false;
      return;
    }

    runStatus.textContent = "running";

    const plan = scenarioPlan(clause.clause, clause.tags, useAI);
    if (mode === "load" || mode === "all") plan.push({ kind: "load", title: `k6 ${mode === "all" ? "load" : "ramp"} profile with threshold gates` });

    const steps = [
      [`specforge parse --spec-path specs`, "info"],
      [`parsed 1 clause from 1 file: ${clause.clause}`, "ok"],
      [clause.depends ? `impact: ${clause.clause} + dependents (${clause.depends})` : `impact: ${clause.clause} (no dependents)`, "dim"],
      [`planner: mode=${mode}, ai_synthesis=${useAI ? "mock" : "off"}`, "info"],
      [`generated ${plan.length} scenarios -> generated/tests/`, "ok"],
      [`pytest: collected ${plan.length} tests`, "dim"],
      ["k6: staging script in native temp dir (UNC-safe)", "dim"],
      ["gates: p95 ✓  p99 ✓  error_rate ✓  throughput ✓", "ok"],
      ["report -> artifacts/report.json | summary.md | github-comment.md", "ok"],
    ];
    if (mode === "load" || mode === "all") {
      steps.splice(6, 0, ["guardrail: load opt-in satisfied; target_env=mock; VU ≤ 50", "warn"]);
    }

    for (let i = 0; i < steps.length; i += 1) {
      progressBar.style.width = `${Math.round(((i + 1) / steps.length) * 100)}%`;
      line(`> ${steps[i][0]}`, steps[i][1]);
      await sleep(160);
    }

    renderScenarioList(plan, clause.clause);
    renderGates(seed);
    results.hidden = false;
    runStatus.textContent = "passed";
    $("#result-badge").textContent = "passed";
    runButton.disabled = false;
  }

  runButton.addEventListener("click", run);
  clearButton.addEventListener("click", () => {
    clauseInput.value = SAMPLES.order;
    modeSelect.value = "full";
    aiToggle.checked = true;
    terminal.replaceChildren();
    results.hidden = true;
    progressBar.style.width = "0%";
    runStatus.textContent = "idle";
    $$(".chip").forEach((chip) => chip.classList.toggle("active", chip.dataset.sample === "order"));
  }, { once: false });
  $$(".chip").forEach((chip) => chip.classList.toggle("active", chip.dataset.sample === "order"));
})();
