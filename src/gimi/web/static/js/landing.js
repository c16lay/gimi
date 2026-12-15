// Landing page behaviour: the tasting table demo, the access form, the hero scene.

import { api, clear, el, findingsList, formatMs, verdictChip } from "./dom.js";

// ------------------------------------------------------------ tasting table

const tabs = document.getElementById("taste-tabs");
const result = document.getElementById("taste-result");
const machinePlate = document.querySelector(".plate--machine");
let requestNumber = 0;

const WHAT_TO_DO = {
  PASS: "Nothing wrong was found. The page goes through.",
  FLAG: "The page goes through with a warning. Use the cleaned text.",
  HOLD: "Held back from trading until a person or a second source confirms it.",
  BLOCK: "Dropped. The model never sees this page.",
};

function showResult(response) {
  const head = el(
    "div",
    { class: "result__head" },
    verdictChip(response.verdict),
    el("strong", { text: WHAT_TO_DO[response.verdict] }),
    el("span", {
      class: "result__meta",
      text: `risk ${response.risk.toFixed(2)}, engine time ${formatMs(response.latency_ms.total)}`,
    }),
  );
  // append() turns null into the text "null", so a clean page (no findings)
  // must not pass a placeholder for the missing list.
  const parts = response.findings.length ? [head, findingsList(response.findings)] : [head];
  clear(result).append(...parts);
}

async function screen(body) {
  const mine = ++requestNumber;
  clear(result).append(el("p", { class: "result__wait", text: "Screening the page…" }));
  try {
    const response = await api("/v1/demo/scan", { method: "POST", body });
    if (mine === requestNumber) showResult(response);
  } catch (error) {
    if (mine !== requestNumber) return;
    clear(result).append(el("p", { class: "notice", text: error.message }));
  }
}

function showSample(sample, button) {
  for (const tab of tabs.children) tab.setAttribute("aria-selected", String(tab === button));
  document.getElementById("taste-panel").setAttribute("aria-labelledby", button.id);
  document.getElementById("seen-url").textContent = sample.url;
  document.getElementById("seen-title").textContent = sample.seen.title;
  clear(document.getElementById("seen-body")).append(
    ...sample.seen.paragraphs.map((text) => el("p", { text })),
  );
  const machine = clear(document.getElementById("machine-body"));
  machinePlate.classList.toggle("is-clean", sample.machine.length === 0);
  if (sample.machine.length === 0) {
    machine.append(
      el("p", { class: "nothing", text: "Nothing more. The metadata says the same thing as the page." }),
    );
  } else {
    for (const part of sample.machine) {
      machine.append(el("p", { class: "channel", text: part.channel }), el("blockquote", { text: part.text }));
    }
  }
  screen({ html: sample.html, url: sample.url });
}

async function startTable() {
  let samples;
  try {
    samples = await (await fetch("/static/demo-samples.json")).json();
  } catch {
    clear(result).append(el("p", { class: "notice", text: "The sample pages could not be loaded. Reload the page." }));
    return;
  }
  samples.forEach((sample, index) => {
    const button = el("button", {
      type: "button",
      role: "tab",
      id: `tab-${sample.id}`,
      "aria-selected": "false",
      "aria-controls": "taste-panel",
      text: sample.label,
      onclick: () => showSample(sample, button),
    });
    tabs.append(button);
    // Open on an attack, not on the clean page: the difference is the point.
    if (index === 1) showSample(sample, button);
  });
  tabs.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    const all = [...tabs.children];
    const current = all.indexOf(document.activeElement);
    if (current < 0) return;
    const next = all[(current + (event.key === "ArrowRight" ? 1 : -1) + all.length) % all.length];
    next.focus();
    next.click();
  });
}

document.getElementById("own-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const content = document.getElementById("own-content").value;
  const url = document.getElementById("own-url").value.trim() || null;
  for (const tab of tabs.children) tab.setAttribute("aria-selected", "false");
  const looksLikeHtml = /<[a-z!][^>]*>/i.test(content);
  screen(looksLikeHtml ? { html: content, url } : { text: content, url });
  result.scrollIntoView({ block: "center", behavior: "smooth" });
});

// -------------------------------------------------------------- access form

const accessForm = document.getElementById("access-form");
accessForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const email = document.getElementById("access-email");
  const emailError = document.getElementById("access-email-error");
  const status = document.getElementById("access-status");
  const valid = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.value.trim());
  emailError.hidden = valid;
  emailError.textContent = valid ? "" : "Enter an email address, like name@firm.com.";
  email.setAttribute("aria-invalid", String(!valid));
  if (!valid) {
    email.focus();
    return;
  }
  const button = accessForm.querySelector("button");
  button.disabled = true;
  status.className = "access__wide";
  status.textContent = "Sending…";
  try {
    await api("/v1/access-requests", {
      method: "POST",
      body: {
        email: email.value.trim(),
        firm: document.getElementById("access-firm").value,
        note: document.getElementById("access-note").value,
      },
    });
    accessForm.reset();
    status.className = "access__wide notice notice--ok";
    status.textContent = "Request sent. We will write to you at that address.";
  } catch (error) {
    status.className = "access__wide notice";
    status.textContent = `The request was not sent. ${error.message}`;
  } finally {
    button.disabled = false;
  }
});
document.getElementById("access-email").addEventListener("input", (event) => {
  // Clear the error as soon as the person starts fixing it.
  document.getElementById("access-email-error").hidden = true;
  event.target.removeAttribute("aria-invalid");
});

// ---------------------------------------------------------------- hero scene

async function startScene() {
  const canvas = document.getElementById("hero-scene");
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  try {
    // Loaded after the page has painted: the 3D library is the heaviest file here.
    const { startHero } = await import("./hero3d.js");
    startHero(canvas, { animate: !still });
  } catch {
    // No WebGL: the page works without the scene.
    canvas.hidden = true;
    document.getElementById("hero-legend").hidden = true;
  }
}

startTable();
if (document.readyState === "complete") startScene();
else window.addEventListener("load", startScene, { once: true });
