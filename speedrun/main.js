import {
  categoryLabel,
  variantLabel,
  formatBudgetCell,
  formatClockCell,
  formatParallelCell,
  formatMeterCell,
  formatValueCell,
  boardFilters,
  matchRun,
  parseBoardHash,
  serializeBoardHash,
  qualificationOf,
  isLegacyEvidenceRun,
  safeHref,
} from "./board.js";

function el(id) {
  return document.getElementById(id);
}

async function loadJson(path) {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) throw new Error(`${path} ${res.status}`);
  return res.json();
}

async function loadJsonSoft(path) {
  try {
    return await loadJson(path);
  } catch (err) {
    console.warn("speedrun skip", path, err);
    return null;
  }
}

function escapeHtml(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function errorMessage(err) {
  return err && typeof err.message === "string" && err.message
    ? err.message
    : String(err);
}

function showPanelError(host, message) {
  if (!host) return;
  host.innerHTML = "";
  const p = document.createElement("p");
  p.className = "panel-error";
  p.setAttribute("role", "alert");
  p.textContent = String(message);
  host.appendChild(p);
}

function showDataWarning(messages) {
  const warning = el("data-warning");
  if (!warning) return;
  const list = (Array.isArray(messages) ? messages : [messages])
    .map((item) => String(item ?? "").trim())
    .filter(Boolean);
  if (!list.length) {
    warning.textContent = "";
    warning.hidden = true;
    return;
  }
  warning.textContent = list.join(" · ");
  warning.hidden = false;
}

function attachSourcePath(run, path) {
  try {
    Object.defineProperty(run, "_sourcePath", {
      value: path,
      enumerable: false,
      configurable: true,
      writable: true,
    });
  } catch {
    run._sourcePath = path;
  }
}

async function loadLedgerSoft(path) {
  try {
    const res = await fetch(path, { cache: "no-store" });
    if (!res.ok) return null;
    const text = await res.text();
    const entries = [];
    for (const line of text.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      const parsed = JSON.parse(trimmed);
      if (!isPlainObject(parsed)) return null;
      entries.push(parsed);
    }
    return entries.length ? entries : null;
  } catch (err) {
    console.warn("speedrun skip", path, err);
    return null;
  }
}

async function importReportModules() {
  const reportPromise = (async () => {
    try {
      return { mod: await import("./report.js"), error: null };
    } catch (err) {
      console.error("speedrun report.js import failed", err);
      return { mod: null, error: err };
    }
  })();
  const uiPromise = (async () => {
    try {
      return { mod: await import("./report-ui.js"), error: null };
    } catch (err) {
      console.error("speedrun report-ui.js import failed", err);
      return { mod: null, error: err };
    }
  })();
  const [reportResult, uiResult] = await Promise.all([reportPromise, uiPromise]);
  return {
    reportMod: reportResult.mod,
    reportError: reportResult.error,
    reportUi: uiResult.mod,
    uiError: uiResult.error,
  };
}

function mountReportAndRubric({ modules, runs, taxonomy, manifest, ledger }) {
  const reportHost = el("metrics-report-body");
  const rubricHost = el("rubric-body");
  const { reportMod, reportError, reportUi, uiError } = modules || {};
  const loadError = reportError
    ? `Report module failed to load: ${errorMessage(reportError)}`
    : uiError
      ? `Report UI module failed to load: ${errorMessage(uiError)}`
      : reportMod && reportUi
        ? ""
        : "Report modules unavailable";
  if (loadError) {
    showPanelError(reportHost, loadError);
    showPanelError(rubricHost, loadError);
    return;
  }
  let report = null;
  try {
    report = reportMod.buildReport(runs, taxonomy, manifest);
  } catch (err) {
    console.error("speedrun buildReport failed", err);
    showPanelError(reportHost, `Report failed: ${errorMessage(err)}`);
  }
  if (report) {
    try {
      reportUi.renderReportPanel({
        host: reportHost,
        report,
        taxonomy,
        runs,
        manifest,
      });
    } catch (err) {
      console.error("speedrun renderReportPanel failed", err);
      showPanelError(reportHost, `Report render failed: ${errorMessage(err)}`);
    }
  }
  let rubric = null;
  try {
    rubric = reportMod.scoreDataset(runs, taxonomy, manifest, reportMod.DEFAULT_WEIGHTS);
  } catch (err) {
    console.error("speedrun scoreDataset failed", err);
    showPanelError(rubricHost, `Rubric failed: ${errorMessage(err)}`);
  }
  if (rubric) {
    try {
      reportUi.renderRubricPanel({
        host: rubricHost,
        rubric,
        weights: reportMod.DEFAULT_WEIGHTS,
        ledger,
      });
    } catch (err) {
      console.error("speedrun renderRubricPanel failed", err);
      showPanelError(rubricHost, `Rubric render failed: ${errorMessage(err)}`);
    }
  }
}

/** Strip bc-/UUID/git-sha/cron-id noise from human-facing copy. */
function scrubIds(s) {
  return String(s ?? "")
    .replace(/\bbc-[a-f0-9-]{8,}\b/gi, "")
    .replace(/\bprompt[_\s-]?group\s*[a-f0-9-]{8,}\b/gi, "")
    .replace(/\b01[A-Z0-9]{20,}\b/g, "")
    .replace(/\btmp-[a-f0-9]+\b/gi, "tmp repo")
    .replace(/\b[0-9a-f]{7,40}\b/gi, "")
    .replace(/\s*[·•|]\s*(?=[·•|])/g, "")
    .replace(/\s{2,}/g, " ")
    .replace(/\s*[·•]\s*$/g, "")
    .replace(/^\s*[·•]\s*/g, "")
    .replace(/\s+,/g, ",")
    .trim()
    .replace(/^[\s·•|-]+|[\s·•|-]+$/g, "");
}

function humanVenue(run) {
  return scrubIds(run.display_venue || run.venue) || "—";
}

function fmtHours(h) {
  if (h == null || Number.isNaN(Number(h))) return "—";
  const n = Number(h);
  if (n >= 48 && n % 24 < 0.5) return `~${Math.round(n / 24)}d`;
  return n < 10 ? `~${n.toFixed(1)}h` : `~${Math.round(n)}h`;
}

function fmtUsd(n) {
  if (n == null || Number.isNaN(Number(n))) return "—";
  return `$${Math.round(Number(n)).toLocaleString("en-US")}`;
}

function totalSavedDisplay(run) {
  const ts = run.total_saved || {};
  return ts.display_usd ?? ts.api_savings_usd_complete_burn ?? run.metrics?.ultra_api_savings_usd_this_month;
}

function totalSavedLatest(run) {
  const ts = run.total_saved || {};
  return ts.api_savings_usd_latest ?? ts.api_savings_usd_at_close ?? run.metrics?.ultra_api_savings_usd_this_month;
}

function totalSavedLatestMult(run) {
  const ts = run.total_saved || {};
  return ts.multiple_vs_99_mint_latest ?? ts.multiple_vs_99_mint_at_close ?? run.metrics?.api_credit_multiple_vs_99;
}

function completeBurnHours(run) {
  const bc = run.burn_clock || {};
  return bc.complete_burn_hours ?? bc.monthly_included_burn_hours_display ?? bc.monthly_included_burn_hours_operator;
}

function renderTimeline(node, steps) {
  node.innerHTML = "";
  for (const step of steps || []) {
    const li = document.createElement("li");
    const label = scrubIds(step.label);
    const note = scrubIds(step.note);
    li.innerHTML = `<strong>${escapeHtml(label)}</strong>${note ? ` — ${escapeHtml(note)}` : ""}`;
    node.appendChild(li);
  }
}

function renderFeatured(run) {
  const m = run.metrics || {};
  el("run-title").textContent = `${run.runner} — $${run.budget_usd} · ${run.duration} · ${run.provider}`;
  el("run-summary").textContent = scrubIds(run.summary);
  renderTimeline(el("run-timeline"), run.timeline);
  el("run-metrics").innerHTML = `
    <dt>provider</dt><dd>${escapeHtml(run.provider)}</dd>
    <dt>product</dt><dd>${escapeHtml(run.product)}</dd>
    <dt>account</dt><dd><code>${escapeHtml(run.account_hint || "—")}</code></dd>
    <dt>budget</dt><dd>$${escapeHtml(m.budget_usd ?? run.budget_usd ?? "—")} USD paid — not a grant</dd>
    <dt>spent</dt><dd>$${escapeHtml(m.spent_usd_approx ?? "?")} USD</dd>
    <dt>wall clock</dt><dd>${escapeHtml(m.wall_clock_hours ?? "?")} hours</dd>
    <dt>mode</dt><dd>${escapeHtml(m.mode || "—")} · parallel: ${escapeHtml(m.parallelization || "—")}</dd>
    <dt>tokens</dt><dd>${escapeHtml(m.tokens_total ?? "—")} <span class="muted">${escapeHtml(m.tokens_note || "")}</span></dd>
    <dt>outcome</dt><dd>${escapeHtml(m.outcome || run.status)}</dd>
  `;
  const links = run.links || {};
  el("run-links").innerHTML = Object.entries(links)
    .map(([k, href]) => `<a href="${escapeHtml(safeHref(href))}" rel="noopener">${escapeHtml(k)}</a>`)
    .join(" · ");
}

function fmtTokens(n) {
  if (n == null) return "—";
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}k`;
  return String(n);
}


function renderCurve(curve, prefix = "curve") {
  const pts = curve.points || [];
  if (!pts.length) return;
  const t0 = new Date(curve.t0).getTime();
  const xs = pts.map((p) => (new Date(p.ts).getTime() - t0) / 60000);
  const ys = pts.map((p) => p.pct);
  const maxX = Math.max(xs[xs.length - 1], 1);
  const maxY = 100;
  const x0 = 36, y0 = 16, x1 = 624, y1 = 196;
  const X = (x) => x0 + (x / maxX) * (x1 - x0);
  const Y = (y) => y1 - (y / maxY) * (y1 - y0);
  const line = pts
    .map((p, i) => `${i ? "L" : "M"}${X(xs[i]).toFixed(1)},${Y(ys[i]).toFixed(1)}`)
    .join(" ");
  const lastX = X(xs[xs.length - 1]);
  const lastY = Y(ys[ys.length - 1]);
  el(`${prefix}-line`).setAttribute("d", line);
  el(`${prefix}-fill`).setAttribute(
    "d",
    `${line} L${lastX.toFixed(1)},${y1} L${X(xs[0]).toFixed(1)},${y1} Z`
  );
  el(`${prefix}-dot`).setAttribute("cx", lastX.toFixed(1));
  el(`${prefix}-dot`).setAttribute("cy", lastY.toFixed(1));
}

function renderCursorPanel(run, curve) {
  const m = run.metrics || {};
  const bc = run.burn_clock || {};
  const pace = run.pace || {};
  const pts = curve?.points || [];
  const pct = m.used_percent ?? (pts.length ? pts[pts.length - 1]?.pct : undefined) ?? 0;
  const completeH = completeBurnHours(run);
  el("cursor-title").textContent = `${run.runner} — ${run.title}`;
  el("cursor-summary").textContent = scrubIds(run.summary);
  el("cursor-pct").textContent = `${Number(pct).toFixed(1)}%`;
  el("cursor-fill").style.width = `${Math.min(100, Number(pct) || 0)}%`;
  const paceParts = [
    completeH != null ? `${fmtHours(completeH)} complete burn (mint→100% included monthly)` : null,
    bc.elapsed_hours_at_close != null
      ? `${fmtHours(bc.elapsed_hours_at_close)} measured at close (${bc.included_pct_at_close ?? pct}% included · 24h wall harvest)`
      : null,
    bc.complete_burn_hours_linear != null ? `${fmtHours(bc.complete_burn_hours_linear)} linear extrap` : null,
    pace.pct_per_min != null ? `${pace.pct_per_min}%/min` : null,
  ].filter(Boolean);
  el("cursor-pace").textContent = paceParts.length ? paceParts.join(" · ") : "—";
  const mintBurnEl = el("cursor-mint-burn");
  if (mintBurnEl && completeH != null) mintBurnEl.textContent = `${fmtHours(completeH)} complete burn`;
  const savedEl = el("cursor-total-saved");
  if (savedEl) {
    const savedComplete = totalSavedDisplay(run);
    const savedLatest = totalSavedLatest(run);
    const mult = run.total_saved?.multiple_vs_99_mint_complete_burn;
    const multLatest = totalSavedLatestMult(run);
    savedEl.textContent = savedComplete
      ? `${fmtUsd(savedComplete)} @ complete burn${mult ? ` (${mult}× $99)` : ""} · ${fmtUsd(savedLatest)} latest probe${multLatest ? ` (${multLatest}× $99)` : ""}`
      : fmtUsd(savedLatest);
  }
  el("cursor-metrics").innerHTML = `
    <dt>status</dt><dd class="status-closed">${escapeHtml(run.status)}</dd>
    <dt>plan</dt><dd>Ultra ${escapeHtml(m.plan_price || "$200/mo")} · included $${escapeHtml(((m.included_limit_cents || 40000) / 100).toFixed(0))}</dd>
    <dt>meter</dt><dd>included total ${escapeHtml(Number(pct).toFixed(1))}% · auto ${escapeHtml(m.auto_percent_used ?? "—")}% · API ${escapeHtml(m.api_percent_used ?? "—")}%</dd>
    <dt>spend</dt><dd>total $${escapeHtml(((m.total_spend_cents || 0) / 100).toFixed(2))} · included $${escapeHtml(((m.included_spend_cents || 0) / 100).toFixed(2))} · bonus $${escapeHtml(((m.bonus_spend_cents || 0) / 100).toFixed(2))}</dd>
    <dt>total saved</dt><dd>${escapeHtml(fmtUsd(totalSavedDisplay(run)))} projected @ complete burn (${escapeHtml(run.total_saved?.multiple_vs_99_mint_complete_burn ?? "—")}× $99) · ${escapeHtml(fmtUsd(totalSavedLatest(run)))} latest probe (${escapeHtml(totalSavedLatestMult(run) ?? "—")}× $99 · ${escapeHtml(run.total_saved?.probe_ts ?? "—")})</dd>
    <dt>swarm</dt><dd>${escapeHtml(m.swarm_running)} run · ${escapeHtml(m.swarm_finished)} fin · ${escapeHtml(m.swarm_error)} err · n=${escapeHtml(m.swarm_n)}</dd>
    <dt>churn</dt><dd>${escapeHtml(m.swarm_sum_lines_added ?? "—")} lines · ${escapeHtml(m.swarm_sum_files_changed ?? "—")} files (sum peers)</dd>
    <dt>mint</dt><dd>${escapeHtml(bc.mint_ts ?? run.session_start ?? "—")}</dd>
    <dt>complete burn</dt><dd>${escapeHtml(fmtHours(completeH))} mint→100% included monthly · projected ${escapeHtml(bc.complete_burn_ts ?? "—")} · linear ${escapeHtml(fmtHours(bc.complete_burn_hours_linear))}</dd>
    <dt>measured close</dt><dd>${escapeHtml(fmtHours(bc.elapsed_hours_at_close))} @ ${escapeHtml(bc.included_pct_at_close ?? "—")}% included (24h wall harvest)</dd>
    <dt>API pool</dt><dd>100% @ ${escapeHtml(fmtHours(bc.mint_to_api_100_hours))} from mint (${escapeHtml(bc.api_100_ts ?? "—")})</dd>
    <dt>wall</dt><dd>freeze ≥1440 min · close ${escapeHtml(m.elapsed_min_from_session ?? "—")} min</dd>
    <dt>model</dt><dd>${escapeHtml(m.model || m.linked_bc_model)}</dd>
    <dt>category</dt><dd>oneshot · /goal + mid-run steer · self-clone forking</dd>
    <dt>repo</dt><dd>${escapeHtml(m.repo || run.repository?.full_name || "—")}</dd>
    <dt>venue</dt><dd>${escapeHtml(humanVenue(run))}</dd>
    <dt>paid</dt><dd>$99 Ultra mint (gravy train) · $199 Cursor Ultra · SuperGrok Heavy ~$300 grant · Grok bot free · X Premium+</dd>
    <dt>snapshot</dt><dd>${escapeHtml(run.snapshot?.ts || "—")}</dd>
  `;
  const repoOut = el("cursor-repo-out");
  if (repoOut) {
    repoOut.href = safeHref(run.links?.origin_repo || run.links?.agent || "#");
    repoOut.textContent = "ufo-fsd-alpha · closed run";
  }
  const promptBtn = el("cursor-prompt-btn");
  if (promptBtn) {
    promptBtn.href = safeHref(
      run.links?.oneshot_prompt ||
        run.artifacts?.oneshot_prompt_html ||
        "data/artifacts/oneshot-prompt-cursor-ultra-ufo-core-2026-08-25.html"
    );
  }
  const artBtn = el("cursor-artifacts-btn");
  if (artBtn && run.artifacts?.final_telemetry) {
    artBtn.href = safeHref(run.artifacts.final_telemetry);
  }
  if (curve) renderCurve(curve, "cursor-curve");
}

function renderLiveStrip(run, curve) {
  const m = run.metrics || {};
  const pace = run.pace || {};
  const snap = run.snapshot || {};
  const pts = curve?.points || [];
  const pct = m.used_percent ?? m.tp_weekly_pct ?? (pts.length ? pts[pts.length - 1]?.pct : undefined) ?? 0;
  const bc = run.burn_clock || {};
  const completeH = completeBurnHours(run);
  const mintBurnH = completeH;
  const isCursor = run.id?.includes("cursor-ultra") || run.meter === "cursor_ultra_included_usage";
  const isTp = run.meter === "token_plan_weekly";
  const isSuperGrok = run.meter === "supergrok_weekly" || /supergrok/.test(run.id || "");
  const isSwe2 = run.meter === "devin_weekly";
  el("live-title").textContent = `${run.runner} — ${run.title}`;
  el("live-summary").textContent = scrubIds(run.summary);
  el("live-pct").textContent = `${Number(pct).toFixed(1)}%`;
  el("hero-live-pct").textContent = `${Math.round(Number(pct))}%`;
  el("live-fill").style.width = `${Math.min(100, Number(pct) || 0)}%`;
  const mintBurnEl = el("live-mint-burn");
  if (mintBurnEl && !isSuperGrok && !isSwe2 && mintBurnH != null) mintBurnEl.textContent = `${fmtHours(mintBurnH)} complete burn`;
  if (mintBurnEl && (isSuperGrok || isSwe2)) {
    mintBurnEl.textContent = `${m.l1_count ?? 8} L1 · ${m.l2_count ?? 0} L2`;
  }
  const fleetModelsEl = el("live-fleet-models");
  if (fleetModelsEl && isSwe2) fleetModelsEl.textContent = "up to 16 L2 per L1 · all seats devin/swe-2:max · Astra advisor";
  if (fleetModelsEl && isSuperGrok) fleetModelsEl.textContent = "up to 16 L2 per L1 · grok-4.6:high / grok-4.5:low";
  const savedEl = el("live-total-saved");
  if (savedEl && (isSuperGrok || isSwe2)) {
    savedEl.textContent = `${m.claim_ready_count ?? 0} · ${fmtUsd(m.claim_ready_expected_usd ?? 0)}`;
  } else if (savedEl) {
    const savedComplete = totalSavedDisplay(run);
    const savedLatest = totalSavedLatest(run);
    const mult = run.total_saved?.multiple_vs_99_mint_complete_burn;
    const multLatest = totalSavedLatestMult(run);
    savedEl.textContent = savedComplete
      ? `${fmtUsd(savedComplete)} @ complete burn${mult ? ` (${mult}× $99)` : ""} · ${fmtUsd(savedLatest)} latest probe${multLatest ? ` (${multLatest}× $99)` : ""}`
      : fmtUsd(savedLatest);
  }
  const eyebrow = el("live-eyebrow");
  if (eyebrow) {
    eyebrow.textContent = isSwe2
      ? `${run.status} · SWE-2 seats via Devin OAuth · ufo-fsd protocol`
      : isSuperGrok
        ? `${run.status} · SuperGrok weekly credits`
        : isCursor
        ? `${run.status} · cursor ultra included usage`
        : isTp
          ? `${run.status} · token plan weekly`
          : `${run.status} · oauth 20x oneshot`;
  }
  const meterLabel = el("live-meter-label");
  if (meterLabel) {
    meterLabel.textContent = isSwe2
      ? "of Devin weekly quota · SWE-2 UFO seats"
      : isSuperGrok
        ? "of SuperGrok weekly credits · xAI OAuth"
        : isCursor
        ? "of Ultra included total usage · monthly cycle"
        : isTp ? "of Token Plan weekly quota · waybar chip" : "of weekly 20x · window 10080 min";
  }
  const heroLiveLabel = el("hero-live-label");
  if (heroLiveLabel) {
    heroLiveLabel.textContent = isSwe2
      ? "Devin weekly @ close"
      : isSuperGrok
        ? "SuperGrok weekly"
        : isCursor ? "Cursor Ultra included" : isTp ? "Token Plan weekly" : "Codex 20x closed";
  }
  const closed = run.status !== "live";
  const pacePct = pace.pct_per_min ?? m.pct_per_min;
  const paceParts = (isSuperGrok || isSwe2)
    ? [
        `${m.l1_count ?? 8} L1 · ${m.l2_count ?? 0} L2`,
        pacePct != null ? `${pacePct}%/min weekly` : null,
        `${m.claim_ready_count ?? 0} claim-ready · ${fmtUsd(m.claim_ready_expected_usd ?? 0)}`,
      ].filter(Boolean)
    : [
        completeH != null ? `${fmtHours(completeH)} complete burn (mint→100% included monthly)` : null,
        bc.elapsed_hours_at_close != null
          ? `${fmtHours(bc.elapsed_hours_at_close)} measured at close (${bc.included_pct_at_close ?? pct}% included · 24h wall harvest)`
          : null,
        bc.complete_burn_hours_linear != null ? `${fmtHours(bc.complete_burn_hours_linear)} linear extrap` : null,
        pacePct != null ? `${pacePct}%/min` : null,
        isTp ? `${m.dispatches_disclosed ?? "—"} dispatches disclosed · ${m.seats ?? "—"} seats` : null,
      ].filter(Boolean);
  el("live-pace").textContent = paceParts.length ? paceParts.join(" · ") : "—";
  el("live-eta").textContent = (isSuperGrok || isSwe2)
    ? (closed
        ? `closed @ ${Number(pct).toFixed(1)}% weekly · final tally`
        : pacePct > 0 ? `~${Math.max(0, Math.round((100 - Number(pct)) / pacePct))} min to 100% weekly` : "live · weekly quota")
    : closed
      ? completeH != null && bc.complete_burn_ts
        ? `complete burn ${fmtHours(completeH)} · projected ${bc.complete_burn_ts.replace("T", " ").replace("Z", " UTC")} · closed early @ ${bc.included_pct_at_close ?? pct}%`
        : "n/a · run closed (24h wall)"
      : (pace.eta_100_min ?? m.eta_100_min) != null
        ? `${pace.eta_100_min ?? m.eta_100_min} min remaining`
        : isTp
          ? `offpeak window ~2h · closes ${m.window_close ?? "~00:56Z"}`
          : "—";
  const setRec = (id, ok) => {
    const rec = el(id);
    if (!rec) return;
    rec.textContent = ok ? "yes" : "no";
    rec.className = ok ? "yes" : "no";
  };
  setRec("live-record", pace.subhour_meter_ok ?? pace.subhour_ok ?? m.subhour_ok);
  setRec("live-record-session", pace.subhour_session_ok ?? m.subhour_session_ok);
  if (isTp || isSuperGrok || isSwe2) {
    for (const recId of ["live-record", "live-record-session"]) {
      const recEl = el(recId);
      if (recEl) { recEl.textContent = "n/a"; recEl.className = ""; }
    }
  }
  if (isTp) {
    const mintRow = el("live-mint-burn")?.closest(".pace-row");
    if (mintRow) mintRow.innerHTML = `offpeak window <strong>~2h</strong> <span class="muted">2026-08-27 22:56Z → ~00:56Z · Token Plan low-TPS lanes</span>`;
    const savedRow = el("live-total-saved")?.closest(".pace-row");
    if (savedRow) savedRow.innerHTML = `budget <strong><a href="https://www.alibabacloud.com/campaign/benefits?referral_code=A927SY" target="_blank" rel="noopener">Token Plan pro (paid)</a></strong> <span class="muted">fresh third key · no usage-limit 5h · L0 kimi dispatch tax only</span>`;
  }
  if (isSwe2) {
    el("live-metrics").innerHTML = `
      <dt>status</dt><dd class="${closed ? "status-closed" : "status-live"}">${escapeHtml(run.status)}</dd>
      <dt>meter</dt><dd>Devin weekly ${escapeHtml(Number(pct).toFixed(1))}% · SWE-2-only UFO seats via Devin OAuth</dd>
      <dt>L1</dt><dd>${escapeHtml(m.l1_model || "devin/swe-2:max")} · ${escapeHtml(m.l1_count ?? "—")} seats</dd>
      <dt>L2</dt><dd>${escapeHtml(m.l2_model || "devin/swe-2:max")} · ${escapeHtml(m.l2_count ?? "—")} workers · max 16/L1</dd>
      <dt>advisor</dt><dd>${escapeHtml(m.advisor_model || "—")}</dd>
      <dt>claim-ready</dt><dd>${escapeHtml(m.claim_ready_count ?? 0)} packages · expected ${escapeHtml(fmtUsd(m.claim_ready_expected_usd ?? 0))}</dd>
      <dt>companies</dt><dd>${escapeHtml((m.claim_ready_companies || []).join(", ") || "none yet")}</dd>
      <dt>venue</dt><dd>${escapeHtml(humanVenue(run))}</dd>
      <dt>paid</dt><dd>paid Devin/SWE-2 OAuth seats — not a grant · ufo-fsd protocol</dd>
      <dt>snapshot</dt><dd>${escapeHtml(snap.ts || "—")}</dd>
    `;
    const repoOut = el("codex-repo-out");
    if (repoOut) {
      repoOut.href = safeHref(run.links?.repo || "https://cursor.com/codebase/jo-o-veiga/ufo-fsd-alpha");
      repoOut.textContent = closed ? "ufo-fsd-alpha · closed bounty run" : "ufo-fsd-alpha · live bounty run";
    }
    const repoNote = el("live-repo-note");
    if (repoNote) repoNote.textContent = "Devin/SWE-2 seats · Astra advisor · 5-min telemetry · closed 2026-09-14";
    const authChip = el("live-chip-auth");
    if (authChip) authChip.textContent = "Devin OAuth";
  } else if (isSuperGrok) {
    el("live-metrics").innerHTML = `
      <dt>status</dt><dd class="status-live">${escapeHtml(run.status)}</dd>
      <dt>meter</dt><dd>SuperGrok weekly ${escapeHtml(Number(pct).toFixed(1))}% · xAI OAuth · not Cursor Ultra</dd>
      <dt>L1</dt><dd>${escapeHtml(m.l1_model || "xai-oauth/grok-4.6:low")} · ${escapeHtml(m.l1_count ?? "—")} seats</dd>
      <dt>L2</dt><dd>${escapeHtml(m.l2_model || "xai-oauth/grok-4.5:low")} · ${escapeHtml(m.l2_count ?? "—")} workers · max 16/L1</dd>
      <dt>claim-ready</dt><dd>${escapeHtml(m.claim_ready_count ?? 0)} packages · expected ${escapeHtml(fmtUsd(m.claim_ready_expected_usd ?? 0))}</dd>
      <dt>companies</dt><dd>${escapeHtml((m.claim_ready_companies || []).join(", ") || "none yet")}</dd>
      <dt>venue</dt><dd>${escapeHtml(humanVenue(run))}</dd>
      <dt>paid</dt><dd>paid SuperGrok Heavy OAuth — not a grant, not XAI_API_KEY</dd>
      <dt>snapshot</dt><dd>${escapeHtml(snap.ts || "—")}</dd>
    `;
    const repoOut = el("codex-repo-out");
    if (repoOut) {
      repoOut.href = safeHref(run.links?.repo || "https://cursor.com/codebase/jo-o-veiga/ufo-fsd-alpha");
      repoOut.textContent = "ufo-fsd-alpha · live groknight";
    }
  } else if (isCursor) {
    el("live-metrics").innerHTML = `
      <dt>status</dt><dd class="${run.status === "live" ? "status-live" : "status-closed"}">${escapeHtml(run.status)}</dd>
      <dt>plan</dt><dd>Ultra ${escapeHtml(m.plan_price || "$200/mo")} · included $${escapeHtml(((m.included_limit_cents || 40000) / 100).toFixed(0))}</dd>
      <dt>meter</dt><dd>included total ${escapeHtml(Number(pct).toFixed(1))}% · auto ${escapeHtml(m.auto_percent_used ?? "—")}% · API ${escapeHtml(m.api_percent_used ?? "—")}%</dd>
      <dt>spend</dt><dd>total $${escapeHtml(((m.total_spend_cents || 0) / 100).toFixed(2))} · included $${escapeHtml(((m.included_spend_cents || 0) / 100).toFixed(2))} · bonus $${escapeHtml(((m.bonus_spend_cents || 0) / 100).toFixed(2))}</dd>
      <dt>total saved</dt><dd>${escapeHtml(fmtUsd(totalSavedDisplay(run)))} projected @ complete burn (${escapeHtml(run.total_saved?.multiple_vs_99_mint_complete_burn ?? "—")}× $99) · ${escapeHtml(fmtUsd(totalSavedLatest(run)))} latest probe (${escapeHtml(totalSavedLatestMult(run) ?? "—")}× $99 · ${escapeHtml(run.total_saved?.probe_ts ?? "—")})</dd>
      <dt>swarm</dt><dd>${escapeHtml(m.swarm_running)} run · ${escapeHtml(m.swarm_finished)} fin · ${escapeHtml(m.swarm_error)} err · n=${escapeHtml(m.swarm_n)}</dd>
      <dt>churn</dt><dd>${escapeHtml(m.swarm_sum_lines_added ?? "—")} lines · ${escapeHtml(m.swarm_sum_files_changed ?? "—")} files (sum peers)</dd>
      <dt>mint</dt><dd>${escapeHtml(bc.mint_ts ?? run.session_start ?? "—")}</dd>
      <dt>complete burn</dt><dd>${escapeHtml(fmtHours(completeH))} mint→100% included monthly · projected ${escapeHtml(bc.complete_burn_ts ?? "—")} · linear ${escapeHtml(fmtHours(bc.complete_burn_hours_linear))}</dd>
      <dt>measured close</dt><dd>${escapeHtml(fmtHours(bc.elapsed_hours_at_close))} @ ${escapeHtml(bc.included_pct_at_close ?? "—")}% included (24h wall harvest)</dd>
      <dt>API pool</dt><dd>100% @ ${escapeHtml(fmtHours(bc.mint_to_api_100_hours))} from mint (${escapeHtml(bc.api_100_ts ?? "—")})</dd>
      <dt>wall</dt><dd>freeze ≥1440 min · close ${escapeHtml(m.elapsed_min_from_session ?? "—")} min</dd>
      <dt>model</dt><dd>${escapeHtml(m.model || m.linked_bc_model)}</dd>
      <dt>category</dt><dd>oneshot · /goal + mid-run steer · self-clone forking</dd>
      <dt>repo</dt><dd>${escapeHtml(m.repo || run.repository?.full_name || "—")}</dd>
      <dt>venue</dt><dd>${escapeHtml(humanVenue(run))}</dd>
      <dt>paid</dt><dd>$99 Ultra mint (gravy train) · $199 Cursor Ultra · SuperGrok Heavy ~$300 grant · Grok bot free · X Premium+</dd>
      <dt>snapshot</dt><dd>${escapeHtml(snap.ts || "—")}</dd>
    `;
    const repoOut = el("codex-repo-out");
    if (repoOut) {
      repoOut.href = safeHref(run.links?.origin_repo || run.links?.agent || "#");
      repoOut.textContent = closed ? "ufo-fsd-alpha · closed run" : "ufo-fsd-alpha · live agent";
    }
    const promptBtn = el("oneshot-prompt-btn");
    if (promptBtn) {
      const href = safeHref(
        run.links?.oneshot_prompt ||
          run.artifacts?.oneshot_prompt_html ||
          "data/artifacts/oneshot-prompt-cursor-ultra-ufo-core-2026-08-25.html"
      );
      promptBtn.href = href;
      promptBtn.textContent = "oneshot prompt + steer";
    }
  } else if (isTp) {
    el("live-metrics").innerHTML = `
      <dt>status</dt><dd class="status-live">${escapeHtml(run.status)}</dd>
      <dt>mode</dt><dd>${escapeHtml(m.mode || "—")}</dd>
      <dt>parallel</dt><dd>${escapeHtml(m.parallelization || "—")}</dd>
      <dt>L1</dt><dd>${escapeHtml(m.l1_model)} · ${escapeHtml(m.seats)} seats · ${escapeHtml(m.l1_waves || "—")}</dd>
      <dt>L2</dt><dd>${escapeHtml(m.l2_mix || m.l2_model || "—")}</dd>
      <dt>meter</dt><dd>Token Plan weekly ${escapeHtml(Number(m.tp_weekly_pct ?? pct).toFixed(1))}% · ${escapeHtml(m.tp_meter || "—")}</dd>
      <dt>ledger</dt><dd>${escapeHtml(m.dispatches_disclosed ?? "—")} disclosed · ${escapeHtml(m.ledger || m.dispatch_ledger || "—")}</dd>
      <dt>venue</dt><dd>${escapeHtml(humanVenue(run))}</dd>
      <dt>paid</dt><dd>paid Token Plan — not a grant</dd>
      <dt>snapshot</dt><dd>${escapeHtml(snap.ts || "—")}</dd>
    `;
  } else {
    el("live-metrics").innerHTML = `
      <dt>model</dt><dd>${escapeHtml(m.model)}</dd>
      <dt>category</dt><dd>oneshot</dd>
      <dt>meter</dt><dd>weekly ${escapeHtml(m.window_minutes)} min · not monthly 100%</dd>
      <dt>plan</dt><dd>${escapeHtml(m.plan_type)}</dd>
      <dt>tokens</dt><dd>${escapeHtml(fmtTokens(m.tokens_total))} <span class="muted">cached ${escapeHtml(fmtTokens(m.tokens_cached_input))}</span></dd>
      <dt>rollouts</dt><dd>${escapeHtml(m.n_rollouts)}</dd>
      <dt>host load</dt><dd>~${escapeHtml(m.approx_cores)} cores · ${escapeHtml(m.rss_gb)} GB RSS</dd>
      <dt>venue</dt><dd>${escapeHtml(humanVenue(run))}</dd>
      <dt>paid</dt><dd>paid Pro OAuth — not a grant</dd>
      <dt>snapshot</dt><dd>${escapeHtml(run.snapshot?.ts || "—")}</dd>
    `;
  }
  if (curve) renderCurve(curve);
}

const boardState = {
  runs: [],
  taxonomy: null,
  filter: { category: "", variant: "", status: "", qualification: "" },
};

const QUALIFICATION_LABELS = {
  "platform-granted": "platform-granted",
  "legacy-pre-grant": "legacy pre-grant",
};

function titleizeSlug(slug) {
  const words = String(slug || "").split("-").filter(Boolean);
  if (!words.length) return "";
  return [words[0].charAt(0).toUpperCase() + words[0].slice(1), ...words.slice(1)].join(" ");
}

function buildFallbackTaxonomy(runs, manifest) {
  const categories = {};
  let categoryOrder = 0;
  for (const run of runs) {
    const categorySlug = run?.category;
    if (!categorySlug) continue;
    if (!categories[categorySlug]) {
      categoryOrder += 10;
      categories[categorySlug] = {
        label: titleizeSlug(categorySlug),
        description: "",
        order: categoryOrder,
        status: "active",
        aliases: [],
        variants: {},
      };
    }
    const variantSlug = run?.category_variant;
    if (variantSlug && !categories[categorySlug].variants[variantSlug]) {
      const variantCount = Object.keys(categories[categorySlug].variants).length;
      categories[categorySlug].variants[variantSlug] = {
        label: titleizeSlug(variantSlug),
        description: "",
        order: (variantCount + 1) * 10,
        status: "active",
        aliases: [],
      };
    }
  }
  return {
    schema: "speedrun.categories/1",
    provider: "*",
    qualification: manifest?.rules?.qualification || "",
    categories,
  };
}

function isBoardHash(hash) {
  return hash === "#board" || String(hash || "").startsWith("#board?");
}

const CHIP_DATA_ATTRS = [
  "data-category",
  "data-variant",
  "data-status",
  "data-qualification",
];

function captureChipFocus(host) {
  const active = document.activeElement;
  if (!host || !active || !host.contains(active)) return null;
  for (const attr of CHIP_DATA_ATTRS) {
    if (active.hasAttribute(attr)) {
      return { attr, value: active.getAttribute(attr) ?? "" };
    }
  }
  return null;
}

function setHostChips(host, html) {
  if (!host) return;
  const focusInfo = captureChipFocus(host);
  host.innerHTML = html;
  if (!focusInfo) return;
  for (const button of host.querySelectorAll("button")) {
    if ((button.getAttribute(focusInfo.attr) ?? "") === focusInfo.value) {
      button.focus();
      return;
    }
  }
}

function chipHtml(kind, value, label, count, active) {
  const attrs = {
    category: "data-category",
    variant: "data-variant",
    status: "data-status",
    qualification: "data-qualification",
  };
  const attr = attrs[kind] || "data-value";
  return `<button type="button" class="filter-chip${active ? " active" : ""}" ${attr}="${escapeHtml(value)}" aria-pressed="${active ? "true" : "false"}">${escapeHtml(label)} (${escapeHtml(count)})</button>`;
}

function renderBoardChips() {
  const catHost = el("board-category-chips");
  const varHost = el("board-variant-chips");
  const statusHost = el("board-status-chips");
  const qualHost = el("board-qualification-chips");
  const filters = boardFilters(boardState.taxonomy, boardState.runs);
  const { category, variant, status, qualification } = boardState.filter;
  const total = boardState.runs.length;
  setHostChips(
    catHost,
    [
      chipHtml("category", "", "All", total, !category),
      ...filters.categories.map((cat) =>
        chipHtml("category", cat.slug, cat.label, cat.count, category === cat.slug)
      ),
    ].join("")
  );
  const scoped = category
    ? filters.variants.filter((v) => v.category === category)
    : filters.variants;
  const baseCount = boardState.runs.filter((run) =>
    matchRun(run, { category: category || "", variant: "", status, qualification })
  ).length;
  setHostChips(
    varHost,
    [
      chipHtml("variant", "", "All", baseCount, !variant),
      ...scoped.map((v) =>
        chipHtml("variant", v.slug, v.label, v.count, variant === v.slug)
      ),
    ].join("")
  );
  setHostChips(
    statusHost,
    [
      chipHtml("status", "", "All", total, !status),
      ...filters.statuses.map((item) =>
        chipHtml("status", item.slug, item.label, item.count, status === item.slug)
      ),
    ].join("")
  );
  setHostChips(
    qualHost,
    [
      chipHtml("qualification", "", "All", total, !qualification),
      ...filters.qualifications.map((item) =>
        chipHtml(
          "qualification",
          item.slug,
          item.label,
          item.count,
          qualification === item.slug
        )
      ),
    ].join("")
  );
}

function parseRawBoardParams(hash) {
  const text = String(hash ?? "");
  const hashIndex = text.indexOf("#");
  const raw = hashIndex >= 0 ? text.slice(hashIndex + 1) : text;
  if (raw !== "board" && !raw.startsWith("board?")) return null;
  const query = raw.startsWith("board?") ? raw.slice("board?".length) : "";
  const params = new URLSearchParams(query);
  return {
    category: params.get("category") || "",
    variant: params.get("variant") || "",
  };
}

function findInactiveCategory(taxonomy, slug) {
  if (!slug) return null;
  const cats = isPlainObject(taxonomy?.categories) ? taxonomy.categories : {};
  for (const [cslug, meta] of Object.entries(cats)) {
    if (!isPlainObject(meta)) continue;
    const status = taxonomyStatus(meta);
    if (status === "active") continue;
    const aliases = Array.isArray(meta.aliases) ? meta.aliases : [];
    if (cslug === slug || aliases.includes(slug)) {
      return { slug: cslug, meta, status };
    }
  }
  return null;
}

function findInactiveVariant(taxonomy, categorySlug, variantSlug) {
  if (!variantSlug) return null;
  const cats = isPlainObject(taxonomy?.categories) ? taxonomy.categories : {};
  const search = (entries) => {
    for (const [cslug, cmeta] of entries) {
      if (!isPlainObject(cmeta)) continue;
      const variants = isPlainObject(cmeta.variants) ? cmeta.variants : {};
      for (const [vslug, vmeta] of Object.entries(variants)) {
        if (!isPlainObject(vmeta)) continue;
        const status = taxonomyStatus(vmeta);
        if (status === "active") continue;
        const aliases = Array.isArray(vmeta.aliases) ? vmeta.aliases : [];
        if (vslug === variantSlug || aliases.includes(variantSlug)) {
          return {
            slug: vslug,
            meta: vmeta,
            status,
            categorySlug: cslug,
            categoryMeta: cmeta,
          };
        }
      }
    }
    return null;
  };
  if (categorySlug && isPlainObject(cats[categorySlug])) {
    const scoped = search([[categorySlug, cats[categorySlug]]]);
    if (scoped) return scoped;
  }
  return search(Object.entries(cats));
}

function replacementLabelFor(taxonomy, meta, kind, categorySlug) {
  const replacedBy = meta?.replaced_by;
  if (!replacedBy) return "";
  const slug = String(replacedBy);
  const cats = isPlainObject(taxonomy?.categories) ? taxonomy.categories : {};
  if (kind === "variant" && categorySlug && isPlainObject(cats[categorySlug])) {
    const local = cats[categorySlug]?.variants?.[slug];
    if (isPlainObject(local) && local.label) return String(local.label);
  }
  for (const [cslug, cmeta] of Object.entries(cats)) {
    if (!isPlainObject(cmeta)) continue;
    if (cslug === slug && cmeta.label) return String(cmeta.label);
    const variant = isPlainObject(cmeta.variants) ? cmeta.variants[slug] : null;
    if (isPlainObject(variant) && variant.label) return String(variant.label);
  }
  return slug;
}

function taxonomyMetaText(taxonomy, meta, kind, categorySlug) {
  const parts = [];
  if (taxonomyStatus(meta) === "deprecated") {
    const date = meta?.deprecated_at != null ? String(meta.deprecated_at) : "";
    const reason =
      meta?.deprecation_reason != null ? String(meta.deprecation_reason) : "";
    const retired = [date, reason].filter(Boolean).join(" — ");
    parts.push(retired ? `retired ${retired}` : "retired");
  }
  if (meta?.replaced_by) {
    const replacement =
      replacementLabelFor(taxonomy, meta, kind, categorySlug) ||
      String(meta.replaced_by);
    parts.push(`replaced by ${replacement}`);
  }
  const aliases = Array.isArray(meta?.aliases)
    ? meta.aliases.map((alias) => String(alias)).filter(Boolean)
    : [];
  if (aliases.length) parts.push(`formerly ${aliases.join(", ")}`);
  return parts.join(" · ");
}

function updateBoardArchiveNotice(rawHash, taxonomy = boardState.taxonomy) {
  const notice = el("board-archive-notice");
  if (!notice) return;
  const params = parseRawBoardParams(rawHash);
  const matches = [];
  if (params) {
    const inactiveCategory = findInactiveCategory(taxonomy, params.category);
    if (inactiveCategory) {
      const meta = inactiveCategory.meta;
      const label = meta?.label || inactiveCategory.slug;
      let text = `Category "${label}" is ${inactiveCategory.status}`;
      const details = [];
      const metaText = taxonomyMetaText(taxonomy, meta, "category");
      if (metaText) details.push(metaText);
      if (details.length) text += ` — ${details.join(" · ")}`;
      text += " — not shown in active board filters.";
      matches.push(text);
    }
    const inactiveVariant = findInactiveVariant(
      taxonomy,
      params.category,
      params.variant
    );
    if (inactiveVariant) {
      const meta = inactiveVariant.meta;
      const label = meta?.label || inactiveVariant.slug;
      const categoryLabelText =
        inactiveVariant.categoryMeta?.label || inactiveVariant.categorySlug || "";
      let text = `Variant "${label}"${categoryLabelText ? ` (${categoryLabelText})` : ""} is ${inactiveVariant.status}`;
      const metaText = taxonomyMetaText(
        taxonomy,
        meta,
        "variant",
        inactiveVariant.categorySlug
      );
      if (metaText) text += ` — ${metaText}`;
      text += " — not shown in active board filters.";
      matches.push(text);
    }
  }
  if (matches.length) {
    notice.textContent = matches.join(" ");
    notice.hidden = false;
  } else {
    notice.textContent = "";
    notice.hidden = true;
  }
}

function applyBoardFilter({ syncHash = true } = {}) {
  const rows = Array.from(document.querySelectorAll("#board-body tr"));
  let visible = 0;
  for (const row of rows) {
    const show = matchRun(
      {
        category: row.dataset.category || "",
        category_variant: row.dataset.variant || "",
        status: row.dataset.status || "",
        qualification: row.dataset.qualification || "",
      },
      boardState.filter
    );
    row.hidden = !show;
    if (show) visible += 1;
  }
  renderBoardChips();
  const statusEl = el("board-filter-status");
  if (statusEl) statusEl.textContent = `Showing ${visible} of ${boardState.runs.length} runs`;
  const emptyEl = el("board-empty");
  if (emptyEl) {
    if (boardState.runs.length === 0) {
      emptyEl.textContent = "No runs loaded.";
      emptyEl.hidden = false;
    } else {
      emptyEl.textContent = "No runs match these filters.";
      emptyEl.hidden = visible > 0;
    }
  }
  if (syncHash) {
    const nextHash = serializeBoardHash(boardState.filter);
    if (location.hash !== nextHash) history.replaceState(null, "", nextHash);
    updateBoardArchiveNotice(nextHash, boardState.taxonomy);
  }
}

function setupBoardFilters(runs, taxonomy) {
  boardState.runs = runs;
  boardState.taxonomy = taxonomy;
  const initialHash = location.hash || "";
  const parsed = parseBoardHash(initialHash, taxonomy);
  boardState.filter = parsed;
  updateBoardArchiveNotice(initialHash, taxonomy);
  if (isBoardHash(initialHash)) {
    const normalized = serializeBoardHash(parsed);
    if (normalized !== initialHash) history.replaceState(null, "", normalized);
  }
  const catHost = el("board-category-chips");
  if (catHost) {
    catHost.addEventListener("click", (event) => {
      const button = event.target.closest?.("button[data-category]");
      if (!button) return;
      const nextCategory = button.dataset.category || "";
      let nextVariant = boardState.filter.variant;
      if (nextCategory && nextVariant) {
        const filters = boardFilters(boardState.taxonomy, boardState.runs);
        const valid = filters.variants.some(
          (v) => v.slug === nextVariant && v.category === nextCategory
        );
        if (!valid) nextVariant = "";
      }
      boardState.filter = { ...boardState.filter, category: nextCategory, variant: nextVariant };
      applyBoardFilter();
    });
  }
  const varHost = el("board-variant-chips");
  if (varHost) {
    varHost.addEventListener("click", (event) => {
      const button = event.target.closest?.("button[data-variant]");
      if (!button) return;
      const slug = button.dataset.variant || "";
      const nextVariant = slug && slug === boardState.filter.variant ? "" : slug;
      boardState.filter = { ...boardState.filter, variant: nextVariant };
      applyBoardFilter();
    });
  }
  const statusHost = el("board-status-chips");
  if (statusHost) {
    statusHost.addEventListener("click", (event) => {
      const button = event.target.closest?.("button[data-status]");
      if (!button) return;
      boardState.filter = { ...boardState.filter, status: button.dataset.status || "" };
      applyBoardFilter();
    });
  }
  const qualHost = el("board-qualification-chips");
  if (qualHost) {
    qualHost.addEventListener("click", (event) => {
      const button = event.target.closest?.("button[data-qualification]");
      if (!button) return;
      boardState.filter = {
        ...boardState.filter,
        qualification: button.dataset.qualification || "",
      };
      applyBoardFilter();
    });
  }
  window.addEventListener("hashchange", () => {
    if (!isBoardHash(location.hash)) {
      updateBoardArchiveNotice(location.hash || "", boardState.taxonomy);
      return;
    }
    const rawHash = location.hash || "";
    const next = parseBoardHash(rawHash, boardState.taxonomy);
    boardState.filter = next;
    updateBoardArchiveNotice(rawHash, boardState.taxonomy);
    const normalized = serializeBoardHash(next);
    if (normalized !== location.hash) history.replaceState(null, "", normalized);
    applyBoardFilter({ syncHash: false });
    el("board")?.scrollIntoView?.();
  });
  applyBoardFilter({ syncHash: false });
}

function renderBoard(runs, taxonomy) {
  const heroRuns = el("hero-n-runs");
  if (heroRuns) heroRuns.textContent = runs.length ? String(runs.length) : "—";
  el("board-body").innerHTML = runs
    .map((run, i) => {
      const sm = run.standard_metrics || {};
      const status = run.status || "";
      const st =
        status === "live"
          ? "status-live"
          : status === "announced"
            ? "status-announced"
            : "status-closed";
      const qualification = qualificationOf(run);
      const qualificationText =
        QUALIFICATION_LABELS[qualification] || qualification;
      const categorySlug = run.category || "";
      const variantSlug = run.category_variant || "";
      const categoryText = categorySlug ? categoryLabel(taxonomy, categorySlug) : "—";
      const variantText = variantSlug ? variantLabel(taxonomy, categorySlug, variantSlug) : "";
      const sourceHref = safeHref(run._sourcePath);
      const runnerHtml = run.links?.operator
        ? `<a href="${escapeHtml(safeHref(run.links.operator))}" rel="noopener">${escapeHtml(run.runner)}</a>`
        : escapeHtml(run.runner ?? "");
      const liveHtml = run.links?.live_stream
        ? ` <a href="${escapeHtml(safeHref(run.links.live_stream))}" rel="noopener" title="live stream">🔴</a>`
        : "";
      return `<tr data-run-id="${escapeHtml(run.id || "")}" data-category="${escapeHtml(categorySlug)}" data-variant="${escapeHtml(variantSlug)}" data-status="${escapeHtml(status)}" data-qualification="${escapeHtml(qualification)}">
        <td data-label="#">${escapeHtml(i + 1)}</td>
        <td data-label="Runner">${runnerHtml}${liveHtml} <span class="board-qual" data-qualification="${escapeHtml(qualification)}">${escapeHtml(qualificationText)}</span> <a class="run-source" href="${escapeHtml(sourceHref)}">JSON</a></td>
        <td data-label="Provider">${escapeHtml(run.provider || "—")}</td>
        <td data-label="Category">${escapeHtml(categoryText)}${variantText ? `<span class="board-variant">${escapeHtml(variantText)}</span>` : ""}</td>
        <td data-label="Budget">${escapeHtml(formatBudgetCell(run))}</td>
        <td data-label="Clock">${escapeHtml(formatClockCell(run))}</td>
        <td data-label="Mode">${escapeHtml(sm.mode || "—")}</td>
        <td data-label="Parallel">${escapeHtml(formatParallelCell(run))}</td>
        <td data-label="Meter">${escapeHtml(formatMeterCell(run))}</td>
        <td data-label="Value">${escapeHtml(formatValueCell(run))}</td>
        <td data-label="Status" class="${escapeHtml(st)}">${escapeHtml(status || "—")}</td>
      </tr>`;
    })
    .join("");
}

function taxonomyStatus(meta) {
  const status = meta && meta.status != null ? String(meta.status) : "active";
  return status || "active";
}

function taxonomyBadge(status) {
  if (!status || status === "active") return "";
  return `<span class="taxonomy-badge" data-status="${escapeHtml(status)}">${escapeHtml(status)}</span>`;
}

function renderTaxonomy(taxonomy, manifest, runs = []) {
  const host = el("taxonomy-body");
  if (!host) return;
  const qualification = taxonomy?.qualification || manifest?.rules?.qualification || "";
  const runList = Array.isArray(runs) ? runs : [];
  const legacyCount = runList.filter(isLegacyEvidenceRun).length;
  const variantCounts = new Map();
  for (const run of runList) {
    if (!run) continue;
    const key = `${run.category ?? ""}\u0000${run.category_variant ?? ""}`;
    variantCounts.set(key, (variantCounts.get(key) || 0) + 1);
  }
  const categoryMap = isPlainObject(taxonomy?.categories) ? taxonomy.categories : {};
  const categories = Object.entries(categoryMap)
    .filter(([, meta]) => isPlainObject(meta))
    .sort((a, b) => (Number(a[1]?.order ?? 0) - Number(b[1]?.order ?? 0)) || a[0].localeCompare(b[0]));
  const parts = [];
  if (qualification) {
    parts.push(`<p class="taxonomy-qualification"><strong>Qualification:</strong> ${escapeHtml(qualification)}</p>`);
  }
  parts.push(
    `<p class="taxonomy-legacy-note" data-legacy-count="${escapeHtml(legacyCount)}"><strong>Legacy pre-rule evidence:</strong> ${escapeHtml(legacyCount)} run${legacyCount === 1 ? "" : "s"} with <code>legacy_pre_grant_rule</code> or a non-platform grant source — shown for reference without claiming platform-granted qualification. See the <a href="#metrics-glossary">metric definitions &amp; reading guide</a>.</p>`
  );
  if (!categories.length) {
    parts.push(`<p class="muted">No categories in the taxonomy.</p>`);
  } else {
    parts.push(
      `<div class="taxonomy-grid">${categories
        .map(([slug, meta]) => {
          const status = taxonomyStatus(meta);
          const categoryMetaText = taxonomyMetaText(taxonomy, meta, "category", slug);
          const variants = Object.entries(
            isPlainObject(meta.variants) ? meta.variants : {}
          )
            .filter(([, vmeta]) => isPlainObject(vmeta))
            .sort((a, b) => (Number(a[1]?.order ?? 0) - Number(b[1]?.order ?? 0)) || a[0].localeCompare(b[0]));
          const variantItems = variants.length
            ? variants
                .map(([vslug, vmeta]) => {
                  const vstatus = taxonomyStatus(vmeta);
                  const count = variantCounts.get(`${slug}\u0000${vslug}`) || 0;
                  const variantMetaText = taxonomyMetaText(
                    taxonomy,
                    vmeta,
                    "variant",
                    slug
                  );
                  const metaText = `${count} run${count === 1 ? "" : "s"}${vstatus !== "active" ? ` · ${vstatus}` : ""}`;
                  return `<li data-variant="${escapeHtml(vslug)}" data-variant-status="${escapeHtml(vstatus)}" data-variant-count="${escapeHtml(count)}"><strong>${escapeHtml(vmeta.label || vslug)}${taxonomyBadge(vstatus)}</strong><span class="taxonomy-variant-meta">${escapeHtml(metaText)}</span>${variantMetaText ? `<span class="taxonomy-meta">${escapeHtml(variantMetaText)}</span>` : ""}<span class="taxonomy-variant-desc">${escapeHtml(vmeta.description || "")}</span></li>`;
                })
                .join("")
            : `<li class="taxonomy-empty">No variants yet.</li>`;
          return `<article class="taxonomy-category" data-category="${escapeHtml(slug)}" data-category-status="${escapeHtml(status)}">
            <h3>${escapeHtml(meta.label || slug)}${taxonomyBadge(status)}</h3>
            ${categoryMetaText ? `<p class="taxonomy-meta">${escapeHtml(categoryMetaText)}</p>` : ""}
            <p class="taxonomy-desc">${escapeHtml(meta.description || "")}</p>
            <ul class="taxonomy-variants">${variantItems}</ul>
          </article>`;
        })
        .join("")}</div>`
    );
  }
  host.innerHTML = parts.join("");
}

const DEFAULT_LIVE_ID = "veigapunk-supergrok-oauth-groknight-2026-09-13";
const CURSOR_RUN_ID = "veigapunk-cursor-ultra-ufo-core-2026-08-25";
const LEDGER_PATH = "data/improvement-ledger.jsonl";

function mountFeatured(run) {
  if (!run) {
    const title = el("run-title");
    if (title) title.textContent = "No featured run";
    const summary = el("run-summary");
    if (summary) summary.textContent = "";
    return;
  }
  try {
    renderFeatured(run);
  } catch (err) {
    console.error("speedrun featured render failed", err);
    const title = el("run-title");
    if (title) title.textContent = "Featured run unavailable";
    const summary = el("run-summary");
    if (summary) {
      summary.textContent = `Featured run unavailable: ${errorMessage(err)}`;
      summary.setAttribute("role", "alert");
    }
  }
}

function updateHeroFromLive(liveRun) {
  const isLiveFleet =
    liveRun.meter === "supergrok_weekly" ||
    liveRun.meter === "devin_weekly" ||
    /supergrok|swe2/.test(liveRun.id || "");
  const heroMintBurn = el("hero-mint-burn");
  const heroCompleteLabel = el("hero-complete-burn-label");
  const heroSaved = el("hero-total-saved");
  const heroSavedLabel = el("hero-total-saved-label");
  if (isLiveFleet) {
    if (heroMintBurn) heroMintBurn.textContent = String(liveRun.metrics?.l1_count ?? 8);
    if (heroCompleteLabel) heroCompleteLabel.textContent = "bounty run L1s";
    if (heroSaved) heroSaved.textContent = String(liveRun.metrics?.claim_ready_expected_usd ?? 0);
    if (heroSavedLabel) heroSavedLabel.textContent = "claim-ready expected $";
  } else {
    const bc = liveRun.burn_clock;
    if (heroMintBurn && bc) {
      const h = bc.complete_burn_hours ?? bc.monthly_included_burn_hours_display;
      heroMintBurn.textContent = h != null ? String(Math.round(Number(h))) : "—";
    }
    if (heroCompleteLabel) heroCompleteLabel.textContent = "Ultra complete burn (h)";
    if (heroSaved) heroSaved.textContent = fmtUsd(totalSavedDisplay(liveRun)).replace("$", "");
    if (heroSavedLabel) {
      const mult = liveRun.total_saved?.multiple_vs_99_mint_complete_burn;
      heroSavedLabel.textContent = mult ? `total saved @ complete burn (${mult}× $99)` : "total saved @ complete burn";
    }
  }
}

function mountLive(liveRun, liveCurve) {
  if (!liveRun) {
    const title = el("live-title");
    if (title) title.textContent = "No live strip run";
    const summary = el("live-summary");
    if (summary) summary.textContent = "";
    return;
  }
  try {
    renderLiveStrip(liveRun, liveCurve);
    updateHeroFromLive(liveRun);
  } catch (err) {
    console.error("speedrun live strip render failed", err);
    const title = el("live-title");
    if (title) title.textContent = "Live strip unavailable";
    const summary = el("live-summary");
    if (summary) {
      summary.textContent = `Live strip unavailable: ${errorMessage(err)}`;
      summary.setAttribute("role", "alert");
    }
  }
}

function mountCursor(cursorRun, cursorCurve) {
  if (!cursorRun || !el("cursor-run")) return;
  try {
    renderCursorPanel(cursorRun, cursorCurve);
  } catch (err) {
    console.error("speedrun cursor render failed", err);
    const title = el("cursor-title");
    if (title) title.textContent = "Cursor run unavailable";
    const summary = el("cursor-summary");
    if (summary) {
      summary.textContent = `Cursor run unavailable: ${errorMessage(err)}`;
      summary.setAttribute("role", "alert");
    }
  }
}

function renderFatalError(err) {
  const message = errorMessage(err);
  console.error("speedrun fatal error", err);
  const warning = el("data-warning");
  if (warning && (warning.hidden || !warning.textContent)) {
    showDataWarning([`page data unavailable — ${message}`]);
  }
  const runTitle = el("run-title");
  if (runTitle) runTitle.textContent = "Board unavailable";
  const runSummary = el("run-summary");
  if (runSummary) {
    runSummary.textContent = `Failed to load board: ${message}`;
    runSummary.setAttribute("role", "alert");
  }
  const liveTitle = el("live-title");
  if (liveTitle) liveTitle.textContent = "Live strip unavailable";
  const liveSummary = el("live-summary");
  if (liveSummary) liveSummary.textContent = "";
  const cursorTitle = el("cursor-title");
  if (cursorTitle) cursorTitle.textContent = "Cursor run unavailable";
  const cursorSummary = el("cursor-summary");
  if (cursorSummary) cursorSummary.textContent = "";
  const boardStatus = el("board-filter-status");
  if (boardStatus) boardStatus.textContent = "Board unavailable";
  const boardEmpty = el("board-empty");
  if (boardEmpty) {
    boardEmpty.textContent = `Board unavailable: ${message}`;
    boardEmpty.hidden = false;
  }
  for (const id of ["hero-n-runs", "hero-mint-burn", "hero-total-saved", "hero-live-pct"]) {
    const node = el(id);
    if (node) node.textContent = "—";
  }
  showPanelError(el("metrics-report-body"), `Report unavailable: ${message}`);
  showPanelError(el("rubric-body"), `Rubric unavailable: ${message}`);
  const taxonomyBody = el("taxonomy-body");
  if (taxonomyBody) showPanelError(taxonomyBody, `Taxonomy unavailable: ${message}`);
}

async function main() {
  let manifest;
  try {
    const manifestRaw = await loadJson("data/manifest.json");
    if (!isPlainObject(manifestRaw) || !Array.isArray(manifestRaw.runs)) {
      throw new Error("manifest must be an object with a runs array");
    }
    manifest = manifestRaw;
  } catch (err) {
    showDataWarning([`manifest unavailable — ${errorMessage(err)}`]);
    throw err;
  }
  const taxonomyPath = manifest.taxonomy || "data/categories.json";
  const [taxonomyRaw, runResults, ledger] = await Promise.all([
    loadJsonSoft(taxonomyPath),
    Promise.all(
      manifest.runs.map(async (path) => {
        if (typeof path !== "string" || !path) {
          return { path, run: null };
        }
        return { path, run: await loadJsonSoft(path) };
      })
    ),
    loadLedgerSoft(LEDGER_PATH),
  ]);
  const warnings = [];
  const runs = [];
  for (const entry of runResults) {
    const run = entry.run;
    if (
      isPlainObject(run) &&
      typeof run.id === "string" &&
      run.id.trim() !== ""
    ) {
      attachSourcePath(run, entry.path);
      runs.push(run);
    } else {
      const path = typeof entry.path === "string" ? entry.path : String(entry.path);
      warnings.push(
        run == null
          ? `skipped run ${path} (load failed)`
          : `skipped run ${path} (invalid shape)`
      );
    }
  }
  let taxonomy;
  if (isPlainObject(taxonomyRaw) && isPlainObject(taxonomyRaw.categories)) {
    taxonomy = taxonomyRaw;
  } else {
    taxonomy = buildFallbackTaxonomy(runs, manifest);
    warnings.push("taxonomy unavailable — derived from runs");
  }
  showDataWarning(warnings);

  renderBoard(runs, taxonomy);
  setupBoardFilters(runs, taxonomy);
  renderTaxonomy(taxonomy, manifest, runs);

  const byId = Object.fromEntries(runs.map((run) => [run.id, run]));
  const featured = manifest.featured_run_id
    ? byId[manifest.featured_run_id] || null
    : null;
  const liveId = manifest.live_strip_run_id || DEFAULT_LIVE_ID;
  const liveRun = byId[liveId] || null;
  const liveCurvePath =
    liveRun?.curve ||
    (liveId.includes("supergrok")
      ? "data/supergrok-groknight-curve.json"
      : liveId.includes("cursor-ultra")
        ? "data/cursor-ultra-curve.json"
        : liveId.includes("codex-ultra")
          ? "data/codex-curve.json"
          : null);
  const cursorRun = byId[CURSOR_RUN_ID] || null;
  const cursorCurvePath = cursorRun
    ? cursorRun.curve || "data/cursor-ultra-curve.json"
    : null;
  const [modules, liveCurve, cursorCurve] = await Promise.all([
    importReportModules(),
    liveRun && liveCurvePath ? loadJsonSoft(liveCurvePath) : Promise.resolve(null),
    cursorRun && cursorCurvePath
      ? loadJsonSoft(cursorCurvePath)
      : Promise.resolve(null),
  ]);

  mountReportAndRubric({ modules, runs, taxonomy, manifest, ledger });
  mountFeatured(featured);
  mountLive(liveRun, liveCurve);
  mountCursor(cursorRun, cursorCurve);
  if (isBoardHash(location.hash || "")) {
    const scrollToBoard = () => el("board")?.scrollIntoView?.();
    if (typeof requestAnimationFrame === "function") {
      requestAnimationFrame(scrollToBoard);
    } else {
      scrollToBoard();
    }
  }
}

main().catch(renderFatalError);
