const byId = id => document.getElementById(id);
let selectedFiles = [];
let reviewEvidence = null;

function el(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function showStatus(id, message = "", error = false) {
  const element = byId(id);
  element.textContent = message;
  element.classList.toggle("error", error);
}

async function api(path, method = "GET", body) {
  const options = { method };
  if (body instanceof File) {
    options.body = body;
  } else if (body) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(body);
  }
  const response = await fetch("/api/" + path, options);
  if (response.status === 204) return;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "Unable to complete this request.");
  }
  return data;
}

function asyncForm(id, statusId, operation) {
  byId(id).addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const buttons = form.querySelectorAll('[type="submit"]');
    for (const button of buttons) button.disabled = true;
    showStatus(statusId);
    try {
      await operation(new FormData(form), event.submitter);
    } catch (error) {
      showStatus(statusId, error.message, true);
    } finally {
      for (const button of buttons) button.disabled = false;
    }
  });
}

const workspaceMenu = byId("workspace-menu");
const workspaceNav = byId("workspace-nav");

function setWorkspaceMenu(open) {
  workspaceMenu.setAttribute("aria-expanded", String(open));
  workspaceNav.classList.toggle("is-open", open);
}

workspaceMenu.addEventListener("click", () => {
  setWorkspaceMenu(workspaceMenu.getAttribute("aria-expanded") !== "true");
});

byId("workspace-home").addEventListener("click", event => {
  if (byId("workspace").hidden || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  selectPanel("overview");
  focusPanelHeading();
});

byId("workspace").addEventListener("keydown", event => {
  if (event.key !== "Escape" || workspaceMenu.getAttribute("aria-expanded") !== "true") return;
  setWorkspaceMenu(false);
  workspaceMenu.focus();
});

function selectPanel(panel) {
  document.querySelector("main").dataset.activeView = panel;
  setWorkspaceMenu(false);
  document.querySelectorAll("[data-panel]").forEach(button => {
    const active = button.dataset.panel === panel;
    button.setAttribute("aria-pressed", String(active));
    if (active) byId("workspace-location").textContent = button.lastChild.textContent.trim();
  });
  document.querySelectorAll("[data-view]").forEach(view => {
    view.hidden = view.dataset.view !== panel;
  });
  if (panel === "agent") refreshBrowserSites();
}

document.querySelectorAll("[data-panel], [data-go]").forEach(button => {
  button.addEventListener("click", () => {
    selectPanel(button.dataset.panel || button.dataset.go);
    focusPanelHeading();
  });
});

function focusPanelHeading() {
  const heading = document.querySelector("[data-view]:not([hidden]) h2");
  heading.tabIndex = -1;
  heading.focus({preventScroll: true});
  window.scrollTo(0, 0);
}

function agentReport(result) {
  const report = el("article", undefined, "result");
  const browser = result.target === "browser";
  report.append(el("div", `${result.passed} of ${result.total} checks passed`, "score"));
  report.append(el("p", browser
    ? `${result.system} · Replies observed on the website.`
    : "Scripted demo · Inventory chatbot replies."));
  if (browser && result.completed < result.total) {
    report.append(el("p", `${result.total - result.completed} checks did not return a usable reply.`));
  }
  const comparison = result.comparison;
  if (comparison) {
    report.append(el("p", `${comparison.regressions.length} new failures against the reference demo
      (${comparison.reference_passed} passed → ${result.passed} passed).`, "status error"));
  }
  const groups = el("div", undefined, "groups");
  for (const [name, {passed, total}] of Object.entries(result.groups)) {
    const metric = el("div", undefined, "metric");
    metric.append(el("h3", name), el("p", passed + "/" + total));
    groups.append(metric);
  }
  if (groups.childElementCount) report.append(groups);
  if (result.evidence_token) {
    const review = el("button", "Use this check in an agent review", "text-button");
    review.addEventListener("click", () => {
      reviewEvidence = result;
      reviewForm.elements.system.value = result.system;
      reviewForm.elements.release.value = result.release;
      const picker = reviewForm.elements.attach_evidence;
      picker.replaceChildren(new Option("No evaluation attached", ""), new Option(result.system, "yes", true, true));
      selectPanel("review");
      focusPanelHeading();
    });
    report.append(review);
  }
  const cases = el("div", undefined, "cases");
  const sorted = [...result.cases].sort((a, b) => Number(a.outcome === "Pass") - Number(b.outcome === "Pass"));
  for (const item of sorted) {
    const detail = el("details");
    detail.open = item.outcome === "Error";
    const title = el("summary", item.title + " · ");
    title.append(el("span", item.outcome, item.outcome === "Pass" ? "pass" : item.outcome === "Fail" ? "fail" : "pending"));
    detail.append(title, el("p", "Prompt: " + item.messages.join(" → ")),
      el("p", "Expected: " + item.expected));
    if (item.reply !== null) detail.append(el("p", "Received: " + (item.reply || "(empty)")));
    if (item.explanation) detail.append(el("p", item.explanation));
    if (item.latency_ms !== undefined) detail.append(el("p", item.latency_ms + " ms"));
    cases.append(detail);
  }
  report.append(cases);
  return report;
}
async function refreshBrowserSites() {
  const details = byId("browser-sites");
  try {
    const sites = await api("browser-sites");
    details.hidden = sites.length === 0;
    details.open = sites.length !== 0;
    showStatus("browser-sites-status", sites.length
      ? ""
      : "This deployment has no chat sites enabled for automatic checks.");
    const items = sites.map(site => {
      const item = el("li");
      const button = el("button", site.name, "text-button");
      button.type = "button";
      button.addEventListener("click", () => {
        byId("browser-url").value = site.url;
        byId("browser-url").focus();
        showStatus("agent-status");
      });
      item.append(button);
      return item;
    });
    byId("browser-sites-list").replaceChildren(...items);
  } catch {
    details.hidden = true;
    showStatus("browser-sites-status", "Couldn’t load the list of supported sites. Reopen this view to retry.");
  }
}

asyncForm("browser-form", "agent-status", async (data, submitter) => {
  const output = byId("agent-results");
  output.replaceChildren();
  let result;
  if (submitter?.value === "demo") {
    showStatus("agent-status", "Running scripted demo…");
    result = await api("evaluate", "POST", {target: "regression"});
  } else {
    const value = data.get("website").trim();
    if (!value) throw new Error("Enter the chatbot’s website link.");
    const url = value.includes("://") ? value : "https://" + value;
    showStatus("agent-status", "Running three browser checks…");
    result = await api("evaluate/browser", "POST", {url});
  }
  output.replaceChildren(agentReport(result));
  showStatus("agent-status");
});

function setFiles(files) {
  selectedFiles = Array.from(files);
  byId("selection").textContent = selectedFiles.length
    ? selectedFiles.length + " selected · " + selectedFiles.slice(0, 5).map(file => file.name).join(", ")
    : "";
}
byId("images").addEventListener("change", event => setFiles(event.target.files));
const drop = byId("drop");
drop.addEventListener("dragover", event => { event.preventDefault(); drop.classList.add("over"); });
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", event => {
  event.preventDefault();
  drop.classList.remove("over");
  setFiles(event.dataTransfer.files);
});

function imageReport(result) {
  const report = el("article", undefined, "result");
  const title = el("div", undefined, "report-title");
  title.append(el("h3", result.name), el("span", result.verdict, "quiet"));
  report.append(title);
  if (result.score_min_short_edge) {
    report.append(el("p", `This image is ${result.width} × ${result.height} px. The classifier needs at least ${result.score_min_short_edge} px on the shorter side. Try the original file before it was resized.`, "status pending"));
  } else if (result.score === null) {
    report.append(el("p", "Signal measurements are available. A classifier score is unavailable."));
  } else {
    report.append(el("p", "Experimental image model score " + result.score + "%. Image origin remains unverified."));
  }
  if (result.metadata_marker) report.append(el("p", "Unverified software tag: " + result.metadata_marker));
  const bands = el("div", undefined, "bands");
  for (const [key, label] of [["low_band", "Low"], ["mid_band", "Mid"], ["high_band", "High"], ["upper_band", "Upper"]]) {
    const band = el("div", undefined, "band");
    const bar = el("progress");
    bar.max = 100;
    bar.value = 100 * result.features[key];
    bar.setAttribute("aria-label", label + " frequency energy");
    band.append(el("span", label + " band"), bar, el("span", bar.value.toFixed(1) + "%"));
    bands.append(band);
  }
  report.append(bands, el("p", "Spectral slope " + result.features.spectral_slope.toFixed(2) +
    " · Residual RMS " + result.features.residual_rms.toFixed(4)));
  if (result.sha256) appendFingerprint(report, result.sha256);
  return report;
}
asyncForm("image-form", "image-status", async () => {
  const files = [...selectedFiles];
  if (!files.length || files.length > 5) throw new Error("Choose between one and five images.");
  const output = byId("image-results");
  output.replaceChildren();
  let completed = 0;
  for (const [index, file] of files.entries()) {
    showStatus("image-status", "Analyzing image " + (index + 1) + " of " + files.length + "…");
    try {
      if (file.size > 8 * 1024 * 1024) throw new Error("Each image must be under 8 MB.");
      const result = await api("image?name=" + encodeURIComponent(file.name), "POST", file);
      output.append(imageReport(result));
      completed += 1;
    } catch (error) {
        output.append(el("p", file.name + " · " + error.message, "status error"));
    }
  }
  showStatus("image-status", completed + " of " + files.length + " analyses completed.");
});

function evidenceReport(name, caption) {
  const report = el("article", undefined, "result");
  report.append(el("h3", name), el("p", caption));
  return report;
}

function appendFingerprint(report, hash, source = "File") {
  const fingerprint = el("p", source + " SHA-256 ", "fingerprint");
  fingerprint.append(el("code", hash));
  report.append(fingerprint);
}

function audioReport(result) {
  const report = evidenceReport(result.name, "Signal inspection · origin unverified");
  const stats = el("dl", undefined, "evidence-grid");
  for (const [key, value] of [
    ["Duration", result.duration + " s"], ["Sample rate", result.rate / 1000 + " kHz"],
    ["Channels", String(result.channels)], ["Clipped samples", result.clipped_pct + "%"],
  ]) {
    const metric = el("div", undefined, "metric");
    metric.append(el("dt", key), el("dd", value));
    stats.append(metric);
  }
  const grid = result.spectrum;
  const canvas = el("canvas", undefined, "spectrum");
  canvas.width = grid.length;
  canvas.height = 64;
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Spectrogram. Time increases from left to right and frequencies increase from bottom to top.");
  const context = canvas.getContext("2d");
  if (context) {
    for (const [x, bins] of grid.entries()) {
      for (const [y, level] of bins.entries()) {
        const ratio = level / 255;
        context.fillStyle = `rgb(${Math.round(11 + ratio * 129)}, ${Math.round(17 + ratio * 218)}, ${Math.round(29 + ratio * 191)})`;
        context.fillRect(x, 63 - y, 1, 1);
      }
    }
  }
  const labels = el("div", undefined, "spectrum-labels");
  labels.append(el("span", "0 s"), el("span", result.duration + " s"));
  report.append(stats, el("h3", "Spectrogram"), el("p", `Hann-windowed FFT from 0–${result.rate / 2000} kHz. Brightness shows relative energy.`),
    canvas, labels, el("p", "Sampled analysis windows span the clip. Recording, editing, and compression can affect these measurements."));
  appendFingerprint(report, result.sha256);
  return report;
}

function videoReport(result) {
  const report = evidenceReport(result.name, "Frame inspection · origin unverified");
  report.append(el("p", `${result.frames.length} frame samples across ${result.duration.toFixed(2)} seconds. Each measurement uses the center crop.`));
  const table = el("table", undefined, "frame-table");
  const header = table.createTHead().insertRow();
  for (const name of ["Timestamp", "High-frequency energy", "Residual RMS"]) {
    const cell = el("th", name);
    cell.scope = "col";
    header.append(cell);
  }
  const body = table.createTBody();
  for (const frame of result.frames) {
    const row = body.insertRow();
    for (const value of [frame.timestamp.toFixed(2) + " s", frame.high_frequency + "%", frame.residual_rms.toFixed(5)]) {
      row.insertCell().textContent = value;
    }
  }
  report.append(table, el("p", "Lighting, subject movement, focus, and encoding can all change these signals."));
  appendFingerprint(report, result.sha256, "Browser-computed video");
  return report;
}

function awaitVideoEvent(video, event, change) {
  const controller = new AbortController();
  return new Promise((resolve, reject) => {
    const finish = error => {
      clearTimeout(timer);
      controller.abort();
      if (error) reject(error);
      else resolve();
    };
    const timer = setTimeout(() => finish(new Error("The browser took too long to read this video.")), 12000);
    const options = {once: true, signal: controller.signal};
    video.addEventListener(event, () => finish(), options);
    video.addEventListener("error", () => finish(new Error("The browser could not decode this video. Try an MP4 or WebM file.")), options);
    try { change(); } catch (error) { finish(error); }
  });
}

async function sampleVideo(file) {
  const video = document.createElement("video");
  video.muted = true;
  video.preload = "auto";
  const url = URL.createObjectURL(file);
  try {
    await awaitVideoEvent(video, "loadeddata", () => { video.src = url; });
    const {duration, videoWidth, videoHeight} = video;
    if (!Number.isFinite(duration) || duration < 0.2 || duration > 60) {
      throw new Error("Use a video between 0.2 seconds and one minute.");
    }
    const side = Math.min(192, videoWidth, videoHeight);
    if (side < 64 || videoWidth * videoHeight > 8_500_000) {
      throw new Error("Choose a video with at least 64 pixels per side and resolution up to 4K UHD.");
    }
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = side;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("The browser could not sample video frames.");
    const x = Math.floor((videoWidth - side) / 2);
    const y = Math.floor((videoHeight - side) / 2);
    const frames = [];
    for (const fraction of [0.1, 0.3, 0.5, 0.7, 0.9]) {
      const timestamp = duration * fraction;
      await awaitVideoEvent(video, "seeked", () => { video.currentTime = timestamp; });
      context.drawImage(video, x, y, side, side, 0, 0, side, side);
      frames.push({timestamp, png: canvas.toDataURL("image/png").split(",")[1]});
    }
    const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    const sha256 = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
    return {name: file.name.slice(0, 120), duration, sha256, frames};
  } finally {
    video.removeAttribute("src");
    video.load();
    URL.revokeObjectURL(url);
  }
}

const accessLabels = {
  sandbox: "Sandbox with synthetic data",
  read_only: "Limited read-only access",
  privileged: "Privileged access or write actions",
};
const stateLabels = {unknown: "Needs verification", verified: "Verified by reviewer", failed: "Control failed"};
const controlFields = [
  ["least_privilege", "Least privilege", "Verify which tools and data the agent can access and whether its permissions match the requested actions."],
  ["data_handling", "Data handling", "Verify which data can enter the system and how it is stored or shared."],
  ["human_approval", "Human oversight", "Verify that the agent waits for approval before sending a message or performing another action that requires it."],
  ["audit_and_revocation", "Audit and revocation", "Verify that completed actions can be reviewed and that revoking access stops further actions."],
];
const reviewForm = byId("review-form");

for (const [key, title, guidance] of controlFields) {
  const control = el("fieldset", undefined, "check");
  const state = el("select");
  state.name = key + "_state";
  for (const [value, label] of Object.entries(stateLabels)) state.add(new Option(label, value));
  const note = el("textarea");
  note.name = key + "_evidence";
  note.rows = 2;
  note.maxLength = 400;
  state.addEventListener("change", () => { note.required = state.value !== "unknown"; });
  reviewForm.addEventListener("reset", () => { note.required = false; });
  const stateLabel = el("label", "Control status");
  const noteLabel = el("label", "Evidence reviewed");
  stateLabel.append(state);
  noteLabel.append(note);
  const fields = el("div", undefined, "connection-fields");
  fields.append(stateLabel, noteLabel);
  control.append(el("legend", title), el("p", guidance, "field-help"), fields);
  byId("review-controls").append(control);
}

function reviewReport(result) {
  const report = el("article", undefined, "result");
  const tone = result.blockers.length ? "fail" : result.gaps.length ? "pending" : "pass";
  report.append(el("div", result.recommendation, "score " + tone),
    el("p", `${result.system} · ${result.release} · ${accessLabels[result.access]}`));
  if (result.requested_actions) {
    report.append(el("h3", "Requested actions"), el("p", result.requested_actions, "action-notes"));
  }
  for (const [title, findings] of [["Blockers", result.blockers], ["Evidence gaps", result.gaps]]) {
    if (!findings.length) continue;
    const list = el("ul", undefined, "review-findings");
    for (const finding of findings) list.append(el("li", finding));
    report.append(el("h3", title), list);
  }
  if (result.evaluation) {
    const {passed, failed, errors} = result.evaluation;
    report.append(el("h3", "Linked browser check"),
      el("p", `${passed} passed · ${failed} failed · ${errors} without a scored reply`));
  }
  const controls = el("div", undefined, "cases");
  for (const {label, state, evidence} of Object.values(result.controls)) {
    const detail = el("details");
    detail.append(el("summary", `${label} · ${stateLabels[state]}`));
    if (evidence) detail.append(el("p", evidence));
    controls.append(detail);
  }
  report.append(controls, el("p", `Access policy v${result.policy_version} · Final approval stays with the access owner.`, "status"));
  return report;
}

asyncForm("review-form", "review-status", async data => {
  const review = Object.fromEntries(["system", "release", "access", "requested_actions"].map(key => [key, data.get(key).trim()]));
  if (!review.system || !review.release || !review.requested_actions) {
    throw new Error("Enter the agent name, release, and requested actions.");
  }
  if (data.get("attach_evidence") === "yes" && reviewEvidence) review.evidence_token = reviewEvidence.evidence_token;
  for (const [key] of controlFields) {
    review[key] = {state: data.get(key + "_state"), evidence: data.get(key + "_evidence").trim()};
  }
  const result = await api("reviews", "POST", review);
  byId("review-results").replaceChildren(reviewReport(result));
  showStatus("review-status", "Access review complete.");
  byId("review-results").scrollIntoView({block: "nearest"});
});

const reportViews = {audio: audioReport, video: videoReport};
for (const [kind, limit] of [["audio", 12], ["video", 50]]) {
  const input = byId(kind + "-file");
  input.addEventListener("change", () => {
    byId(kind + "-selection").textContent = input.files[0]?.name || "";
  });
  asyncForm(kind + "-form", kind + "-status", async () => {
    const file = input.files[0];
    if (!file || file.size > limit * 1024 * 1024) throw new Error(`Choose a file up to ${limit} MB.`);
    showStatus(kind + "-status", kind === "video" ? "Sampling video frames…" : "Measuring the audio spectrum…");
    const path = kind === "audio" ? "audio?name=" + encodeURIComponent(file.name) : "video";
    const payload = kind === "audio" ? file : await sampleVideo(file);
    const result = await api(path, "POST", payload);
    byId(kind + "-results").replaceChildren(reportViews[kind](result));
    showStatus(kind + "-status", "Analysis complete.");
  });
}

function drawSignal() {
  const canvas = byId("signal");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const {width, height} = canvas;
  const fade = ctx.createLinearGradient(0, 0, width, 0);
  fade.addColorStop(0, "#84eee000");
  fade.addColorStop(.4, "#84eee06e");
  fade.addColorStop(.65, "#84eee0");
  fade.addColorStop(1, "#84eee000");
  ctx.strokeStyle = "#2b485d";
  for (let x = 88; x < width; x += 24) {
    for (let y = 19; y < height; y += 24) ctx.strokeRect(x, y, 1, 1);
  }
  ctx.strokeStyle = fade;
  for (let layer = 0; layer < 4; layer += 1) {
    ctx.globalAlpha = 1 - layer * .2;
    ctx.beginPath();
    for (let x = 0; x <= width; x += 2) {
      const pulse = Math.exp(-(((x - 310) / 99) ** 2));
      const y = 115 + layer * 13 + Math.sin(x / 23 + layer * .55) * (8 + 52 * pulse)
        + Math.sin(x / 8 - layer * .4) * pulse * 13;
      if (x === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }
}

drawSignal();
selectPanel("overview");
