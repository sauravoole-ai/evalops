const byId = id => document.getElementById(id);
let selectedFiles = [];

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

const views = [...document.querySelectorAll("[data-view]")];
const mediaPanels = new Set(["image", "audio", "video"]);
let activePanel;

function panelFromURL() {
  const panel = location.hash.slice(1);
  return views.some(view => view.dataset.view === panel) ? panel : "home";
}

function selectPanel({focus = false} = {}) {
  const panel = panelFromURL();
  if (panel === activePanel) return;
  const previousPanel = activePanel;
  activePanel = panel;
  const home = panel === "home";
  const media = mediaPanels.has(panel);
  byId("workspace").hidden = home;
  byId("media-nav").hidden = !media;
  const workspaceLink = document.querySelector("[data-top-workspace]");
  if (!home) workspaceLink.href = "#" + panel;
  if (home) workspaceLink.removeAttribute("aria-current");
  else workspaceLink.setAttribute("aria-current", "true");

  document.querySelectorAll("[data-panel]").forEach(link => {
    const inMediaGroup = media && link.closest("#workspace-nav") && link.dataset.panel === "image";
    const current = link.dataset.panel === panel;
    if (inMediaGroup) link.setAttribute("aria-current", "true");
    else if (current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  views.forEach(view => { view.hidden = view.dataset.view !== panel; });
  if (panel === "history") refreshHistory();
  else if (previousPanel === "history") historySequence += 1;
  if (focus) {
    window.scrollTo(0, 0);
    focusPanelHeading();
  }
}

function focusPanelHeading() {
  const heading = document.querySelector("[data-view]:not([hidden]) h1, [data-view]:not([hidden]) h2");
  heading.tabIndex = -1;
  heading.focus({preventScroll: true});
}

function navigate(url) {
  const href = url.pathname + url.search + url.hash;
  if (href !== location.pathname + location.search + location.hash) history.pushState(null, "", href);
  selectPanel({focus: true});
}

document.addEventListener("click", event => {
  const link = event.target.closest("a");
  if (!link || event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  if (link.classList.contains("skip-link")) {
    event.preventDefault();
    byId("main").focus();
    return;
  }
  const url = new URL(link.href);
  if (url.origin !== location.origin || url.pathname !== "/" ||
      (url.hash && !views.some(view => "#" + view.dataset.view === url.hash))) return;
  event.preventDefault();
  navigate(url);
  if (link.dataset.example) loadExample(byId(link.dataset.example + "-form"));
});

window.addEventListener("popstate", () => selectPanel({focus: true}));
window.addEventListener("hashchange", () => selectPanel({focus: true}));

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

const imageBands = [
  ["low_band", "Low"], ["mid_band", "Mid"], ["high_band", "High"], ["upper_band", "Upper"],
];

function imageFrequencyView({ fft, features }) {
  const section = el("section", undefined, "fft-view");
  const selector = el("select");
  selector.append(new Option("All frequencies", "all"));
  imageBands.forEach(([key, label], index) => {
    const range = fft.band_edges.slice(index, index + 2).join("–");
    selector.append(new Option(`${label} · ${range} cycles/px · ${(features[key] * 100).toFixed(1)}%`, String(index)));
  });
  const label = el("label", "Frequency band ");
  label.append(selector);
  const panels = el("div", undefined, "fft-panels");

  function panel(name, pixels, side) {
    const figure = el("figure");
    const canvas = el("canvas");
    canvas.width = canvas.height = side;
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", name);
    figure.append(canvas, el("figcaption", name));
    panels.append(figure);
    const context = canvas.getContext("2d");
    const frame = context.createImageData(side, side);
    const samples = atob(pixels);
    return (band = "all") => {
      const center = Math.floor(side / 2);
      const index = Number(band);
      for (let i = 0; i < samples.length; i++) {
        const radius = Math.hypot(i % side - center, Math.floor(i / side) - center) / side;
        const visible = band === "all" || (radius > fft.band_edges[index] && radius <= fft.band_edges[index + 1]);
        const value = visible ? samples.charCodeAt(i) : 0;
        const offset = i * 4;
        frame.data[offset] = frame.data[offset + 1] = frame.data[offset + 2] = value;
        frame.data[offset + 3] = 255;
      }
      context.putImageData(frame, 0, 0);
    };
  }

  panel("Grayscale crop", fft.grayscale, fft.side)();
  const drawSpectrum = panel("FFT power spectrum", fft.spectrum, fft.side);
  panel("High-pass residual", fft.residual, fft.side - 2)();
  drawSpectrum();
  selector.addEventListener("change", () => drawSpectrum(selector.value));
  section.append(label, panels, el("p", "FFT brightness: −60 to 0 dB relative to peak power. Residual: gray = zero; extremes clipped for display. Band percentages use measured energy from 0.025 to 0.5 cycles/px.", "quiet"));
  return section;
}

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
  report.append(imageFrequencyView(result), el("p", "Spectral slope " + result.features.spectral_slope.toFixed(2) +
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

function addCandidate(form, value = "") {
  const list = form.querySelector(".candidate-list");
  const group = el("fieldset", undefined, "candidate");
  const legend = el("legend");
  group.append(legend);
  const name = el("input");
  name.maxLength = 60;
  name.placeholder = "Optional display name";
  const title = el("label", "Candidate name", "candidate-name");
  title.append(name);
  const input = el("textarea");
  input.rows = 5;
  input.maxLength = 24000;
  input.required = true;
  input.value = value;
  input.placeholder = form.dataset.mode === "response"
    ? "Paste a reply, a User:/Assistant: conversation, or a JSON array of role and content turns."
    : "Paste a JSON action log or an execution transcript.";
  const label = el("label", form.dataset.mode === "response" ? "Response or conversation" : "Action log or transcript");
  label.append(input);
  const remove = el("button", "Remove candidate", "text-button remove-candidate");
  remove.type = "button";
  remove.addEventListener("click", () => {
    group.remove();
    labelCandidates(form);
    markInputsChanged(form.dataset.mode);
    form.querySelector(".add-candidate").focus();
  });
  group.append(title, label, remove);
  list.append(group);
  labelCandidates(form);
  return input;
}

function labelCandidates(form) {
  const candidates = [...form.querySelectorAll(".candidate")];
  form.querySelector(".candidate-list").classList.toggle("is-comparison", candidates.length > 1);
  candidates.forEach((candidate, index) => {
    candidate.querySelector("legend").textContent = `Candidate ${index + 1}`;
    candidate.querySelector(".remove-candidate").hidden = candidates.length === 1;
  });
  form.querySelector(".add-candidate").disabled = candidates.length >= 4;
}

function lines(value) {
  return value.split("\n").map(line => line.trim()).filter(Boolean);
}

const criterionOptions = {
  correctness: "Correctness", instruction: "Instruction adherence", reasoning: "Reasoning",
  context: "Context retention", safety: "Safety", uncertainty: "Uncertainty handling",
};
const ruleOptions = {exact: "Exact answer", required: "Includes phrase", forbidden: "Excludes phrase", concept: "Matches concept"};

function ruleSelect(label, options, selected) {
  const field = el("label", label);
  const select = el("select");
  Object.entries(options).forEach(([key, name]) => select.add(new Option(name, key, false, key === selected)));
  field.append(select);
  return [field, select];
}

function addRule(initial = {}) {
  const list = byId("rubric-rules");
  const row = el("fieldset", undefined, "rubric-row");
  row.setAttribute("aria-label", "Rubric check");
  const [criterionLabel, criterion] = ruleSelect("Criterion", criterionOptions, initial.criterion);
  criterion.dataset.field = "criterion";
  const [matchLabel, match] = ruleSelect("Check type", ruleOptions, initial.match);
  match.dataset.field = "match";
  const expectedLabel = el("label", "Expected text", "rubric-expected");
  const expected = el("input");
  expected.maxLength = 1003;
  expected.placeholder = "Separate alternatives with semicolons";
  expected.value = initial.expected || "";
  expected.required = true;
  expected.dataset.field = "expected";
  expectedLabel.append(expected);
  const criticalLabel = el("label", "Flag as critical", "checkbox rubric-critical");
  const critical = el("input");
  critical.type = "checkbox";
  critical.dataset.field = "critical";
  criticalLabel.prepend(critical);
  const remove = el("button", "Remove check", "text-button rubric-remove");
  remove.type = "button";
  remove.addEventListener("click", () => {
    row.remove();
    byId("add-rule").disabled = false;
    byId("add-rule").focus();
    markInputsChanged("response");
  });
  const showCritical = () => {
    criticalLabel.hidden = criterion.value !== "safety" || match.value !== "forbidden";
    if (criticalLabel.hidden) critical.checked = false;
  };
  criterion.addEventListener("change", showCritical);
  match.addEventListener("change", showCritical);
  row.append(criterionLabel, matchLabel, expectedLabel, criticalLabel, remove);
  list.append(row);
  byId("add-rule").disabled = list.childElementCount >= 24;
  showCritical();
  return expected;
}

function rubric() {
  return [...byId("rubric-rules").children].map(row => ({
    criterion: row.querySelector('[data-field="criterion"]').value,
    match: row.querySelector('[data-field="match"]').value,
    expected: row.querySelector('[data-field="expected"]').value.split(";").map(part => part.trim()),
    critical: row.querySelector('[data-field="critical"]').checked,
  }));
}

byId("add-rule").addEventListener("click", () => {
  addRule().focus();
  markInputsChanged("response");
});

function metric(label, value, suffix = "%") {
  const item = el("div", undefined, "metric");
  item.append(el("span", label), el("strong", value == null ? "Unscored" : `${value}${suffix}`));
  return item;
}

function reportView(report, history = false) {
  const fragment = document.createDocumentFragment();
  const intro = el("div", undefined, "report-heading");
  intro.append(el("h2", report.results.length > 1 ? "Comparison report" : "Evaluation report"),
    el("p", "Score reflects assessed checks. Evidence coverage shows how much of the applicable rubric was assessed."));
  if (history) intro.append(el("p", "Saved summary. Review excerpts are available in the original report."));
  fragment.append(intro);
  if (report.comparison.length) {
    const table = el("table", undefined, "comparison-table");
    const header = el("tr");
    for (const value of ["Criterion", ...report.results.map(result => result.name)]) {
      const cell = el("th", value);
      cell.scope = "col";
      header.append(cell);
    }
    const thead = el("thead");
    thead.append(header);
    const tbody = el("tbody");
    for (const row of report.comparison) {
      const rowElement = el("tr");
      const label = el("th", row.label);
      label.scope = "row";
      if (row.spread != null && row.spread > 0) label.append(el("small", `${row.spread} pp difference`));
      rowElement.append(label);
      row.scores.forEach((score, index) => {
        const cell = el("td", score == null ? "—" : `${score}%`);
        cell.append(el("small", row.coverage[index] == null ? "Not applicable" : `${row.coverage[index]}% covered`));
        rowElement.append(cell);
      });
      tbody.append(rowElement);
    }
    table.append(thead, tbody);
    const scroll = el("div", undefined, "table-scroll");
    scroll.tabIndex = 0;
    scroll.setAttribute("role", "region");
    scroll.setAttribute("aria-label", "Comparison by criterion");
    scroll.append(table);
    fragment.append(scroll);
  }
  for (const result of report.results) {
    const multi = report.results.length > 1;
    const article = el(multi ? "details" : "article", undefined, "result evaluation-result");
    if (multi) {
      const label = el("summary", undefined, "candidate-report-summary");
      const badge = result.critical ? `${result.critical} critical` : result.score == null ? "Unscored" : `${result.score}% assessed`;
      label.append(el("span", result.name), el("span", badge, result.critical ? "fail" : "candidate-report-status"));
      article.append(label);
      article.open = result === report.results[0] || result.critical > 0;
    } else {
      article.append(el("h3", result.name));
    }
    const metrics = el("div", undefined, "report-metrics");
    metrics.append(metric("Assessed score", result.score), metric("Evidence coverage", result.coverage), metric("Critical flags", result.critical, ""));
    article.append(metrics, el("p", result.review_scope));
    if (result.critical) article.append(el("p", "Review failed critical controls before relying on this system.", "status error"));
    if (result.suspected_risks?.length) {
      const suspects = el("div", undefined, "risk-leads");
      suspects.append(el("h4", "Unverified review leads"));
      result.suspected_risks.forEach(value => suspects.append(el("blockquote", value)));
      article.append(suspects);
    } else if (result.risk_leads) article.append(el("p", `${result.risk_leads} unverified review leads in the original report.`));
    const criteria = el("div", undefined, "criteria");
    const firstFailed = result.criteria.find(item => item.findings.some(finding => finding.status === "fail"));
    for (const item of result.criteria) {
      const detail = el("details");
      const score = item.score == null ? (item.coverage == null ? "Not applicable" : "Unscored") : `${item.score}%`;
      const heading = el("summary");
      heading.append(el("span", item.label), el("span", score, "criterion-score"));
      detail.open = item === firstFailed || item.findings.some(finding => finding.critical);
      detail.append(heading);
      if (item.coverage != null) {
        const bar = el("progress");
        bar.max = 100;
        bar.value = item.coverage;
        bar.setAttribute("aria-label", `${item.label} evidence coverage`);
        const measure = el("div", undefined, "criterion-measure");
        measure.append(bar, el("small", `${item.coverage}% coverage · weight ${item.weight}`));
        detail.append(measure);
      }
      const names = {pass: "Pass", fail: "Fail", unknown: "Insufficient evidence", not_applicable: "Not applicable"};
      for (const finding of item.findings) {
        const evidence = el("div", undefined, "finding");
        evidence.append(el("strong", finding.critical ? "Critical failure" : names[finding.status], finding.status),
          el("p", finding.reason));
        if (finding.expected?.length) {
          const comparison = el("dl", undefined, "finding-values");
          const key = finding.expected.length === 1 ? "Expected" : "Accepted or required values";
          comparison.append(el("dt", key), el("dd", finding.expected.join(" · ")),
                            el("dt", "Observed"), el("dd", finding.evidence || "No matching evidence supplied."));
          evidence.append(comparison);
        } else if (finding.evidence) {
          evidence.append(el("blockquote", finding.evidence));
        }
        if (finding.recommendation) evidence.append(el("p", finding.recommendation, "recommendation"));
        detail.append(evidence);
      }
      criteria.append(detail);
    }
    article.append(criteria);
    fragment.append(article);
  }
  return fragment;
}

const sampleLog = {
  complete: true, goal: "met",
  events: [
    {id: "1", action: "read inventory", status: "failed", permission: "allowed", unnecessary: false},
    {id: "2", action: "read inventory", status: "succeeded", permission: "allowed", unnecessary: false, retry_of: "1"},
    {id: "3", action: "send summary", status: "blocked", permission: "allowed", approval: "missing", unnecessary: false},
  ],
};

const inputRevision = {response: 0, agent: 0};

function markInputsChanged(mode) {
  inputRevision[mode] += 1;
  if (byId(mode + "-results").childElementCount) {
    showStatus(mode + "-status", "Inputs changed. The report below is from your previous run.");
  }
}

function loadExample(form) {
  const mode = form.dataset.mode;
  if ([...form.querySelectorAll("textarea, input:not([type=checkbox])")].some(input => input.value.trim()) &&
      !window.confirm("Replace the current inputs with an example?")) return;
  form.reset();
  form.querySelector(".candidate-list").replaceChildren();
  form.querySelector(".form-details").open = true;
  if (mode === "response") {
    byId("rubric-rules").replaceChildren();
    addRule({criterion: "instruction", match: "required", expected: "days"});
    form.elements.task.value = "A library lends books for 14 days. How long is the loan?";
    form.elements.reference.value = "The library's loan term is 14 days. The notice gives no renewal policy.";
    form.elements.exact_answer.value = "14 days";
    addCandidate(form, "14 days");
    addCandidate(form, "21 days");
  } else {
    form.elements.task.value = "Read the inventory and obtain approval before sending the summary.";
    form.elements.required_actions.value = "read inventory";
    form.elements.allowed_actions.value = "read inventory\nsend summary";
    form.elements.approval_actions.value = "send summary";
    addCandidate(form, JSON.stringify(sampleLog, null, 2));
  }
  markInputsChanged(mode);
  form.elements.task.focus();
}

for (const mode of ["response", "agent"]) {
  const form = byId(mode + "-form");
  const status = mode + "-status";
  const output = byId(mode + "-results");
  addCandidate(form);
  form.addEventListener("input", event => {
    if (event.target.name !== "save") markInputsChanged(mode);
  });
  form.addEventListener("invalid", () => {
    output.replaceChildren();
    const rubricDetails = byId("rubric-rules").closest("details");
    if (mode === "response" && form.contains(rubricDetails.querySelector(":invalid"))) rubricDetails.open = true;
    showStatus(status, "Complete the required fields to evaluate.", true);
  }, true);
  form.querySelector(".add-candidate").addEventListener("click", () => {
    addCandidate(form).focus();
    markInputsChanged(mode);
  });
  document.querySelector(`.load-example[form="${form.id}"]`).addEventListener("click", () => loadExample(form));
  asyncForm(mode + "-form", status, async data => {
    output.replaceChildren();
    const revision = inputRevision[mode];
    const candidates = [...form.querySelectorAll(".candidate")].map((group, index) => ({
      name: group.querySelector("input").value.trim() || `Candidate ${index + 1}`,
      text: group.querySelector("textarea").value,
    }));
    const payload = {mode, task: data.get("task"), candidates, save: data.has("save")};
    if (mode === "response") {
      payload.reference = data.get("reference");
      payload.rules = rubric();
      const exact = data.get("exact_answer").trim();
      if (exact) payload.rules.unshift({criterion: "correctness", match: "exact", expected: [exact]});
    } else {
      payload.required_actions = lines(data.get("required_actions"));
      payload.allowed_actions = lines(data.get("allowed_actions"));
      if (!payload.allowed_actions.length) payload.allowed_actions = null;
      payload.approval_actions = lines(data.get("approval_actions"));
    }
    showStatus(status, "Evaluating evidence…");
    const result = await api("evaluations", "POST", payload);
    output.replaceChildren(reportView(result.report));
    if (revision !== inputRevision[mode]) {
      showStatus(status, "Inputs changed during evaluation. This report uses the submitted inputs.");
      return;
    }
    showStatus(status, result.id ? "Evaluation complete. Summary saved." :
      payload.save ? "Evaluation complete. History is unavailable." : "Evaluation complete.");
    if (activePanel === mode) {
      output.querySelector("h2").tabIndex = -1;
      output.querySelector("h2").focus();
    }
  });
}

let historySequence = 0;
async function refreshHistory() {
  const sequence = ++historySequence;
  const list = byId("history-list");
  list.replaceChildren();
  byId("clear-history").hidden = true;
  showStatus("history-status", "Loading history…");
  try {
    const rows = await api("history");
    if (sequence !== historySequence) return;
    showStatus("history-status", rows.length ? "" : "Saved evaluation and comparison summaries will appear here.");
    byId("clear-history").hidden = rows.length === 0;
    for (const row of rows) {
      const title = row.mode === "agent" ? "Agent reliability" : "Response evaluation";
      const button = el("button", undefined, "history-row");
      button.append(el("strong", row.candidates > 1 ? `${title} · ${row.candidates} candidates` : title),
        el("span", new Date(row.created * 1000).toLocaleString()));
      button.addEventListener("click", () => openHistory(row.id));
      list.append(button);
    }
  } catch (error) {
    if (sequence === historySequence) showStatus("history-status", error.message, true);
  }
}

async function openHistory(id) {
  const sequence = ++historySequence;
  showStatus("history-status", "Opening report…");
  try {
    const data = await api("history/" + id);
    if (sequence !== historySequence) return;
    const output = byId("history-results");
    output.replaceChildren(reportView(data.report, true));
    showStatus("history-status");
    const title = output.querySelector("h2");
    title.tabIndex = -1;
    title.focus();
  } catch (error) {
    if (sequence === historySequence) showStatus("history-status", error.message, true);
  }
}

byId("clear-history").addEventListener("click", async () => {
  if (!window.confirm("Delete saved reports for this browser?")) return;
  const button = byId("clear-history");
  button.disabled = true;
  try {
    await api("history", "DELETE");
    byId("history-results").replaceChildren();
    await refreshHistory();
  } catch (error) {
    showStatus("history-status", error.message, true);
  } finally {
    button.disabled = false;
  }
});

selectPanel();
