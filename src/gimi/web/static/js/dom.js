// Small helpers for building the page.
//
// Security rule for this whole front end: text that came from a scanned page
// (evidence, previews, domains) is attacker-controlled. It is only ever put on
// screen through textContent, never through innerHTML. el() below does that.

/** Create an element. Strings in `children` become text nodes, never markup. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") node.className = value;
    else if (name === "text") node.textContent = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (value === true) node.setAttribute(name, "");
    else node.setAttribute(name, value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export function clear(node) {
  node.replaceChildren();
  return node;
}

export function verdictChip(verdict) {
  return el("span", { class: `verdict verdict--${verdict}`, text: verdict });
}

const numberFormat = new Intl.NumberFormat("en-US");
export const formatNumber = (n) => numberFormat.format(n);

export function formatMs(ms) {
  if (ms === null || ms === undefined) return "n/a";
  return ms < 10 ? `${ms.toFixed(1)} ms` : `${Math.round(ms)} ms`;
}

const timeFormat = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
export const formatTime = (iso) => timeFormat.format(new Date(iso));

/** Call the API. Throws an Error whose message is safe to show the user. */
export async function api(path, { method = "GET", body, key } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers.Authorization = `Bearer ${key}`;
  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    /* an empty or non-JSON body is handled below */
  }
  if (!response.ok) {
    const error = new Error(data?.error?.message ?? `The server answered with status ${response.status}.`);
    error.status = response.status;
    error.code = data?.error?.code;
    throw error;
  }
  return data;
}

/** The list of findings, shared by the landing demo and the dashboard. */
export function findingsList(findings) {
  return el(
    "ul",
    { class: "result__findings" },
    findings.map((finding) =>
      el(
        "li",
        {},
        el(
          "div",
          {},
          el("div", { class: "code-name", text: finding.code }),
          el("div", { class: "where", text: `${finding.location}, score ${finding.score.toFixed(2)}` }),
        ),
        el(
          "div",
          {},
          el("div", { text: finding.message }),
          finding.evidence ? el("div", { class: "evidence", text: finding.evidence }) : null,
        ),
      ),
    ),
  );
}
