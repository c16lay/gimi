// The dashboard. Three views behind one sign-in: Overview, Playground, Keys.
//
// There is no framework. Each view has a load function that asks the API for
// data and a render function that builds the DOM from it. State is a handful
// of variables at the top.

import { api, clear, el, findingsList, formatMs, formatNumber, formatTime, verdictChip } from "./dom.js";

const KEY_SLOT = "gimi.key";
let key = sessionStorage.getItem(KEY_SLOT);
let me = null;
let days = 1;
let logItems = [];
let nextBefore = null;

// Reason codes in plain words, for the "why pages were stopped" list.
const REASONS = {
  INJ_OVERRIDE: "Told the model to drop its instructions",
  INJ_ROLE: "Tried to give the model a new role",
  INJ_AGENT_ADDRESS: "Spoke directly to an AI or trading system",
  INJ_TRADE_DIRECTIVE: "Dictated a score or label",
  INJ_TRADE_ORDER: "Ordered a trade",
  INJ_EXFIL: "Asked for secrets to be sent out",
  INJ_ENCODED: "Instruction hidden by encoding",
  HID_CLAIM: "Hidden text made a market-moving claim",
  HID_DECEPTIVE_STYLE: "Text styled to be invisible",
  HID_OFFSCREEN_PROSE: "Long passage placed off screen",
  HID_WHITE_PROSE: "Long passage in white text",
  HID_TAG_CHARS: "Invisible Unicode tag characters",
  HID_BIDI_OVERRIDE: "Text direction overrides",
  HID_ZERO_WIDTH: "Words split by zero-width characters",
  DOM_TYPOSQUAT: "Domain a letter or two from a trusted one",
  DOM_HOMOGLYPH: "Domain built from look-alike letters",
  DOM_BRAND_SUBDOMAIN: "Trusted name used as a subdomain",
  DOM_BRAND_HYPHEN: "Trusted name inside another domain",
  DOM_TLD_SWAP: "Trusted name with a different ending",
  MD_CLAIM_NOT_IN_BODY: "Metadata made a claim the page did not",
  MD_HEADLINE_MISMATCH: "Metadata headline did not match the page",
  MD_PUBLISHER_MISMATCH: "Metadata named a publisher that did not serve the page",
  MD_DATE_ANOMALY: "Publication date did not make sense",
  MD_CONFLICT: "Two article blocks told different stories",
  MD_INVALID_JSONLD: "Broken JSON-LD",
  SRC_UNVERIFIED_CLAIM: "Market-moving claim from an unlisted source",
  SRC_DENIED: "Source is on the deny list",
  SRC_NO_HTTPS: "Served without HTTPS",
};

const $ = (id) => document.getElementById(id);
const call = (path, options = {}) => api(path, { ...options, key });

function showError(node, error) {
  node.textContent = error.message;
  node.hidden = false;
}

// ------------------------------------------------------------------ sign in

async function signIn(candidate) {
  const data = await api("/v1/me", { key: candidate });
  key = candidate;
  me = data;
  sessionStorage.setItem(KEY_SLOT, key);
}

function signOut() {
  sessionStorage.removeItem(KEY_SLOT);
  key = null;
  me = null;
  $("shell").hidden = true;
  $("signin").hidden = false;
  $("signin-key").value = "";
  $("signin-key").focus();
}

$("signin-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.target.querySelector("button");
  $("signin-error").hidden = true;
  button.disabled = true;
  try {
    await signIn($("signin-key").value.trim());
    openShell();
  } catch (error) {
    showError($("signin-error"), error);
  } finally {
    button.disabled = false;
  }
});
$("signout").addEventListener("click", signOut);

// ------------------------------------------------------------------ routing

const VIEWS = ["overview", "playground", "keys"];

function route() {
  let view = location.hash.slice(1);
  if (!VIEWS.includes(view)) view = "overview";
  if (view === "keys" && me.key.role !== "admin") view = "overview";
  for (const name of VIEWS) $(`view-${name}`).hidden = name !== view;
  for (const link of document.querySelectorAll(".bar__nav a")) {
    if (link.dataset.view === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.title = `${view[0].toUpperCase()}${view.slice(1)} · gimi`;
  if (view === "overview") loadOverview();
  if (view === "playground") loadSamples();
  if (view === "keys") loadKeys();
}

function openShell() {
  $("signin").hidden = true;
  $("shell").hidden = false;
  $("who").textContent = `${me.key.name} (${me.key.role})`;
  $("nav-keys").hidden = me.key.role !== "admin";
  route();
}
window.addEventListener("hashchange", () => key && me && route());

// ----------------------------------------------------------------- overview

function change(now, before, unit) {
  if (!before) return `none in the ${unit} before`;
  const delta = Math.round(((now - before) / before) * 100);
  if (delta === 0) return `same as the ${unit} before`;
  return `${delta > 0 ? "up" : "down"} ${Math.abs(delta)}% on the ${unit} before`;
}

function kpi(label, value, note, modifier = "") {
  return el(
    "div",
    { class: `kpi ${modifier}` },
    el("div", { class: "kpi__label", text: label }),
    el("div", { class: "kpi__value", text: value }),
    el("div", { class: "kpi__note", text: note }),
  );
}

function renderKpis(stats) {
  const unit = stats.days === 1 ? "24 hours" : `${stats.days} days`;
  const share = stats.total ? ((stats.stopped / stats.total) * 100).toFixed(1) : "0";
  clear($("kpis")).append(
    kpi("Pages screened", formatNumber(stats.total), change(stats.total, stats.previous_total, unit)),
    kpi(
      "Stopped (HOLD or BLOCK)",
      formatNumber(stats.stopped),
      `${share}% of pages, ${change(stats.stopped, stats.previous_stopped, unit)}`,
      "kpi--stopped",
    ),
    kpi("Flagged", formatNumber(stats.by_verdict.FLAG), "passed on with a warning"),
    kpi(
      "Engine time, 95th percentile",
      formatMs(stats.latency_p95_ms),
      `median ${formatMs(stats.latency_p50_ms)}, includes fetch time when gimi fetched the page`,
    ),
  );
}

const SVG = "http://www.w3.org/2000/svg";
function svg(tag, attrs = {}, text) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

let lastStats = null;
function renderChart(stats) {
  lastStats = stats;
  // Drawn at the container's real pixel width, so labels are never stretched.
  const width = Math.max(280, $("chart").clientWidth || 960);
  const height = 220;
  const pad = { left: 36, right: 8, top: 10, bottom: 24 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const totals = stats.buckets.map((b) => b.PASS + b.FLAG + b.HOLD + b.BLOCK);
  const max = Math.max(1, ...totals);
  const step = plotW / stats.buckets.length;
  const barW = Math.max(2, step * 0.7);
  const root = svg("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": `Pages per ${stats.bucket} by verdict. ${stats.total} pages, ${stats.stopped} stopped.`,
  });

  for (const tick of [0, 0.5, 1]) {
    const y = pad.top + plotH * (1 - tick);
    root.append(svg("line", { class: "axis", x1: pad.left, x2: width - pad.right, y1: y, y2: y }));
    root.append(svg("text", { x: pad.left - 6, y: y + 4, "text-anchor": "end" }, String(Math.round(max * tick))));
  }

  const labelEvery = Math.ceil(stats.buckets.length / Math.max(2, Math.floor(plotW / 90)));
  stats.buckets.forEach((bucket, index) => {
    const x = pad.left + step * index + (step - barW) / 2;
    let y = pad.top + plotH;
    const start = new Date(bucket.start);
    const label =
      stats.bucket === "hour"
        ? start.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
        : start.toLocaleDateString([], { month: "short", day: "numeric" });
    const group = svg("g");
    group.append(
      svg("title", {}, `${label}: ${bucket.PASS} pass, ${bucket.FLAG} flag, ${bucket.HOLD} hold, ${bucket.BLOCK} block`),
    );
    // Stacked from the bottom: the stopped pages sit on the baseline where they are easy to compare.
    for (const verdict of ["BLOCK", "HOLD", "FLAG", "PASS"]) {
      const h = (bucket[verdict] / max) * plotH;
      if (h <= 0) continue;
      y -= h;
      group.append(svg("rect", { class: `bar-${verdict}`, x, y, width: barW, height: h }));
    }
    root.append(group);
    if (index % labelEvery === 0) {
      root.append(svg("text", { x: x + barW / 2, y: height - 6, "text-anchor": "middle" }, label));
    }
  });
  clear($("chart")).append(root);
}

function renderRanks(target, rows, nameOf, emptyText) {
  clear(target);
  if (!rows.length) {
    target.append(el("li", { class: "muted", text: emptyText }));
    return;
  }
  const max = rows[0].count;
  for (const row of rows) {
    const fill = el("div", { class: "fill" });
    fill.style.width = `${(row.count / max) * 100}%`;
    target.append(
      el(
        "li",
        {},
        el("span", { class: "name" }, ...nameOf(row)),
        el("span", { class: "count", text: formatNumber(row.count) }),
        el("div", { class: "track" }, fill),
      ),
    );
  }
}

function logRow(item) {
  const open = () => openDetail(item.id);
  return el(
    "tr",
    {
      tabindex: "0",
      onclick: open,
      onkeydown: (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          open();
        }
      },
    },
    el("td", {}, el("time", { datetime: item.created_at, text: formatTime(item.created_at) })),
    el("td", {}, verdictChip(item.verdict)),
    el("td", { class: "num", text: item.risk.toFixed(2) }),
    el(
      "td",
      { class: "source" },
      item.source_domain ?? "no source given",
      el("small", { text: item.is_demo ? "landing page demo" : item.trust_tier === "none" ? "" : `${item.trust_tier} source` }),
    ),
    el("td", { class: "reasons", text: item.reasons.join(", ") || "none" }),
    el("td", { class: "num", text: formatMs(item.latency_ms) }),
  );
}

function renderLog(filtered) {
  const body = clear($("log-body"));
  body.append(...logItems.map(logRow));
  const empty = $("log-empty");
  empty.hidden = logItems.length > 0;
  if (!logItems.length) {
    empty.textContent = filtered
      ? "No verdicts match these filters."
      : "No verdicts in the log yet.";
  }
  $("log-more").hidden = !nextBefore;
  $("filters-reset").hidden = !filtered;
}

function logQuery(before) {
  const params = new URLSearchParams({ limit: "50" });
  const verdict = $("filter-verdict").value;
  const domain = $("filter-domain").value.trim();
  if (verdict) params.set("verdict", verdict);
  if (domain) params.set("domain", domain);
  if (before) params.set("before", before);
  return { path: `/v1/scans?${params}`, filtered: Boolean(verdict || domain) };
}

async function loadLog({ append = false } = {}) {
  const { path, filtered } = logQuery(append ? nextBefore : null);
  if (!append) {
    // Skeleton rows keep the table's height while it loads.
    clear($("log-body")).append(
      ...Array.from({ length: 5 }, () =>
        el("tr", { class: "skeleton" }, ...Array.from({ length: 6 }, () => el("td"))),
      ),
    );
    $("log-empty").hidden = true;
  }
  const data = await call(path);
  logItems = append ? [...logItems, ...data.items] : data.items;
  nextBefore = data.next_before;
  renderLog(filtered);
}

async function loadOverview() {
  $("overview-error").hidden = true;
  $("refresh").disabled = true;
  try {
    const stats = await call(`/v1/stats?days=${days}`);
    const never = stats.total === 0 && stats.previous_total === 0;
    $("firstuse").hidden = !never;
    if (never) {
      $("firstuse-curl").textContent =
        `curl ${location.origin}/v1/scan \\\n` +
        `  -H "Authorization: Bearer $GIMI_KEY" \\\n` +
        `  -H "Content-Type: application/json" \\\n` +
        `  -d '{"url": "https://example.com/a", "html": "<p>Hello</p>"}'`;
    }
    renderKpis(stats);
    renderChart(stats);
    renderRanks(
      $("reasons"),
      stats.top_reasons,
      (row) => [REASONS[row.code] ?? row.code, el("small", { text: row.code })],
      "Nothing was stopped in this period.",
    );
    renderRanks($("domains"), stats.top_domains, (row) => [row.domain], "Nothing was stopped in this period.");
    await loadLog();
    $("updated").textContent = `Updated ${new Date().toLocaleTimeString()}`;
  } catch (error) {
    if (error.status === 401) return signOut();
    showError($("overview-error"), new Error(`The overview could not be loaded. ${error.message} Press Refresh to try again.`));
  } finally {
    $("refresh").disabled = false;
  }
}

let chartWidth = 0;
new ResizeObserver(() => {
  const width = $("chart").clientWidth;
  if (lastStats && width && width !== chartWidth) {
    chartWidth = width;
    renderChart(lastStats);
  }
}).observe($("chart"));

for (const button of document.querySelectorAll(".range button")) {
  button.addEventListener("click", () => {
    days = Number(button.dataset.days);
    for (const other of document.querySelectorAll(".range button")) {
      other.setAttribute("aria-pressed", String(other === button));
    }
    loadOverview();
  });
}
$("refresh").addEventListener("click", loadOverview);
$("log-more").addEventListener("click", () => loadLog({ append: true }).catch((e) => showError($("overview-error"), e)));

let filterTimer;
const applyFilters = () => loadLog().catch((e) => showError($("overview-error"), e));
$("filter-verdict").addEventListener("change", applyFilters);
$("filter-domain").addEventListener("input", () => {
  clearTimeout(filterTimer);
  filterTimer = setTimeout(applyFilters, 250);
});
$("filters").addEventListener("submit", (event) => event.preventDefault());
$("filters-reset").addEventListener("click", () => {
  $("filter-verdict").value = "";
  $("filter-domain").value = "";
  applyFilters();
});

// ------------------------------------------------------------------- detail

function fact(term, value) {
  return [el("dt", { text: term }), el("dd", { text: value })];
}

function resultView(scan, { source, cleanText } = {}) {
  const findings = scan.findings ?? [];
  return [
    el(
      "div",
      { class: "result__head" },
      verdictChip(scan.verdict),
      el("span", {
        class: "result__meta",
        text: `risk ${scan.risk.toFixed(2)}, engine time ${formatMs(scan.latency_ms?.total ?? scan.latency_ms)}`,
      }),
    ),
    findings.length
      ? findingsList(findings)
      : el("p", { class: "muted", text: "No findings. Nothing in this page looked wrong to the rules." }),
    el(
      "dl",
      { class: "facts" },
      ...fact("Source", source.domain ?? "not given"),
      ...fact("Trust tier", source.tier),
      ...fact("Claims in visible text", (scan.claims ?? []).join(", ") || "none"),
      ...(scan.content_sha256 ? fact("Content SHA-256", scan.content_sha256) : []),
      ...(scan.preview ? fact("Preview", scan.preview) : []),
      ...fact("Policy version", scan.policy_version),
      ...fact("Scan id", scan.id),
    ),
    cleanText
      ? el("div", { class: "cleantext" }, el("h3", { text: "Clean text returned to the caller" }), el("p", { text: cleanText }))
      : null,
  ].filter(Boolean);
}

async function openDetail(id) {
  const body = clear($("detail-body"));
  body.append(el("p", { class: "muted", text: "Loading…" }));
  $("detail").showModal();
  try {
    const scan = await call(`/v1/scans/${encodeURIComponent(id)}`);
    $("detail-title").textContent = `Verdict, ${formatTime(scan.created_at)}`;
    clear(body).append(
      ...resultView(scan, { source: { domain: scan.source_url ?? scan.source_domain, tier: scan.trust_tier } }),
    );
  } catch (error) {
    clear(body).append(el("p", { class: "notice", text: error.message }));
  }
}
$("detail-close").addEventListener("click", () => $("detail").close());
// A click on the dimmed area outside a dialog closes it.
for (const dialog of document.querySelectorAll("dialog")) {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}

// --------------------------------------------------------------- playground

let samplesLoaded = false;
async function loadSamples() {
  if (samplesLoaded) return;
  samplesLoaded = true;
  try {
    const samples = await (await fetch("/static/demo-samples.json")).json();
    $("play-samples").append(
      ...samples.map((sample) =>
        el("button", {
          type: "button",
          text: sample.label,
          onclick: () => {
            $("play-url").value = sample.url;
            $("play-content").value = sample.html;
          },
        }),
      ),
    );
  } catch {
    samplesLoaded = false;
  }
}

$("play-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.target.querySelector('button[type="submit"]');
  const content = $("play-content").value;
  const url = $("play-url").value.trim() || null;
  const target = clear($("play-result"));
  target.append(el("p", { class: "muted", text: "Screening the page…" }));
  button.disabled = true;
  try {
    const looksLikeHtml = /<[a-z!][^>]*>/i.test(content);
    const scan = await call("/v1/scan", {
      method: "POST",
      body: looksLikeHtml ? { html: content, url } : { text: content, url },
    });
    clear(target).append(
      ...resultView(scan, {
        source: { domain: scan.source.domain, tier: scan.source.trust_tier },
        cleanText: scan.clean_text,
      }),
    );
  } catch (error) {
    if (error.status === 401) return signOut();
    clear(target).append(el("p", { class: "notice", text: error.message }));
  } finally {
    button.disabled = false;
  }
});

// --------------------------------------------------------------------- keys

let revokeTarget = null;

function keyRow(item) {
  const revoked = Boolean(item.revoked_at);
  return el(
    "tr",
    { class: revoked ? "revoked" : "" },
    el("td", { text: item.name }),
    el("td", {}, el("code", { text: `${item.prefix}…` })),
    el("td", { text: item.role }),
    el("td", { class: "num", text: String(item.rate_per_min ?? `${me.rate_per_min} (default)`) }),
    el("td", { text: formatTime(item.created_at) }),
    el("td", { text: revoked ? `Revoked ${formatTime(item.revoked_at)}` : item.id === me.key.id ? "Active (this key)" : "Active" }),
    el(
      "td",
      {},
      revoked
        ? null
        : el("button", {
            class: "button button--small button--danger",
            type: "button",
            text: "Revoke",
            "aria-label": `Revoke key ${item.name}`,
            onclick: () => {
              revokeTarget = item;
              $("revoke-text").textContent = `"${item.name}" (${item.prefix}…) will stop working at once. This cannot be undone.`;
              $("revoke").showModal();
            },
          }),
    ),
  );
}

async function loadKeys() {
  $("keys-error").hidden = true;
  try {
    const [keys, requests] = await Promise.all([call("/v1/keys"), call("/v1/access-requests")]);
    clear($("keys-body")).append(...keys.items.map(keyRow));
    clear($("requests-body")).append(
      ...requests.items.map((item) =>
        el(
          "tr",
          {},
          el("td", { text: formatTime(item.created_at) }),
          el("td", { text: item.email }),
          el("td", { text: item.firm || "not given" }),
          el("td", { text: item.note || "none" }),
        ),
      ),
    );
    $("requests-empty").hidden = requests.items.length > 0;
  } catch (error) {
    if (error.status === 401) return signOut();
    showError($("keys-error"), error);
  }
}

$("newkey-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.target.querySelector("button");
  $("keys-error").hidden = true;
  button.disabled = true;
  try {
    const rate = $("newkey-rate").value;
    const created = await call("/v1/keys", {
      method: "POST",
      body: {
        name: $("newkey-name").value.trim(),
        role: $("newkey-role").value,
        rate_per_min: rate ? Number(rate) : null,
      },
    });
    $("secret-value").textContent = created.secret;
    $("secret").hidden = false;
    $("secret-copy").textContent = "Copy key";
    event.target.reset();
    await loadKeys();
  } catch (error) {
    showError($("keys-error"), error);
  } finally {
    button.disabled = false;
  }
});

$("secret-copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("secret-value").textContent);
    $("secret-copy").textContent = "Copied";
  } catch {
    $("secret-copy").textContent = "Select the key and copy it";
  }
});

$("revoke-cancel").addEventListener("click", () => $("revoke").close());
$("revoke-confirm").addEventListener("click", async () => {
  $("revoke").close();
  if (!revokeTarget) return;
  try {
    await call(`/v1/keys/${encodeURIComponent(revokeTarget.id)}`, { method: "DELETE" });
    await loadKeys();
  } catch (error) {
    showError($("keys-error"), error);
  }
});

// -------------------------------------------------------------------- start

if (key) {
  signIn(key).then(openShell, signOut);
} else {
  $("signin").hidden = false;
  $("signin-key").focus();
}
