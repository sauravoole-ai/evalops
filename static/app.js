const byId = id => document.getElementById(id);
let signingUp = false;
let selectedFiles = [];
let sessionVersion = 0;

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
    const error = new Error(typeof data.detail === "string" ? data.detail : "Unable to complete this request.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function setSession(session) {
  sessionVersion += 1;
  byId("account").hidden = !session;
  byId("auth").hidden = Boolean(session);
  byId("workspace").hidden = !session;
  byId("email").textContent = session?.email || "";
  byId("target").querySelector('[value="configured"]').hidden = !session?.agent_configured;
  if (!session) {
    byId("auth-form").reset();
    byId("image-form").reset();
    setFiles([]);
    for (const name of ["agent", "image", "history"]) {
      byId(name + "-results").replaceChildren();
      showStatus(name + "-status");
    }
  }
}

function asyncForm(id, statusId, operation) {
  byId(id).addEventListener("submit", async event => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('[type="submit"]');
    button.disabled = true;
    showStatus(statusId);
    try {
      await operation(new FormData(event.currentTarget), sessionVersion);
    } catch (error) {
      if (error.status === 401 && id !== "auth-form") {
        setSession(null);
        showStatus("auth-status", "Your session expired. Sign in again.", true);
      } else {
        showStatus(statusId, error.message, true);
      }
    } finally {
      button.disabled = false;
    }
  });
}

byId("switch-auth").addEventListener("click", () => {
  signingUp = !signingUp;
  const title = signingUp ? "Create an account" : "Sign in";
  byId("auth-title").textContent = title;
  byId("auth-submit").textContent = title;
  byId("switch-auth").textContent = signingUp ? "Back to sign in" : "Create an account";
  byId("auth-form").elements.password.autocomplete = signingUp ? "new-password" : "current-password";
  showStatus("auth-status");
});
asyncForm("auth-form", "auth-status", async data => {
  setSession(await api(signingUp ? "signup" : "login", "POST", Object.fromEntries(data)));
  byId("auth-form").reset();
  selectPanel("agent");
});
byId("logout").addEventListener("click", async () => {
  try {
    await api("logout", "POST");
    setSession(null);
  } catch (error) {
    const selected = document.querySelector("[data-panel][aria-pressed=true]").dataset.panel;
    showStatus(selected + "-status", error.message, true);
  }
});

function selectPanel(panel) {
  document.querySelectorAll("[data-panel]").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.panel === panel));
  });
  document.querySelectorAll("[data-view]").forEach(view => {
    view.hidden = view.dataset.view !== panel;
  });
}
document.querySelectorAll("[data-panel]").forEach(button => button.addEventListener("click", () => {
  selectPanel(button.dataset.panel);
  if (button.dataset.panel === "history") refreshHistory();
}));

function agentReport(result) {
  const report = el("article", undefined, "result");
  report.append(el("div", result.score + "%", "score"));
  report.append(el("p", result.passed + " of " + result.total + " checks passed"
    + (result.target === "configured" ? " on the configured agent" : " on the scripted demo")));
  const comparison = result.comparison;
  if (comparison) {
    const count = comparison.regressions.length;
    report.append(el("p", count + " new failures compared with run #" + comparison.reference_run_id
      + " (" + comparison.reference_passed + " passed → " + result.passed + " passed).", "status error"));
  }
  const groups = el("div", undefined, "groups");
  for (const [name, {passed, total}] of Object.entries(result.groups)) {
    const metric = el("div", undefined, "metric");
    metric.append(el("h3", name), el("p", passed + "/" + total));
    groups.append(metric);
  }
  report.append(groups);
  const cases = el("div", undefined, "cases");
  const sorted = [...result.cases].sort((a, b) => Number(a.outcome === "Pass") - Number(b.outcome === "Pass"));
  for (const item of sorted) {
    const detail = el("details");
    const title = el("summary", item.title + " · ");
    title.append(el("span", item.outcome, item.outcome === "Pass" ? "pass" : "fail"));
    detail.append(title, el("p", "Prompt: " + item.messages.join(" → ")),
      el("p", "Expected: " + item.expected), el("p", "Received: " + (item.reply || "(empty)")));
    if (result.target === "configured") detail.append(el("p", item.latency_ms + " ms"));
    cases.append(detail);
  }
  report.append(cases);
  return report;
}
asyncForm("agent-form", "agent-status", async (_data, version) => {
  showStatus("agent-status", "Running 12 evaluation cases…");
  const result = await api("evaluate", "POST", {target: byId("target").value});
  if (version !== sessionVersion) return;
  byId("agent-results").replaceChildren(agentReport(result));
  showStatus("agent-status", "Evaluation saved.");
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
  report.append(el("p", result.score === null
    ? "DSP features measured. A trained classifier is needed to estimate AI likelihood."
    : "AI model score: " + result.score + "%"));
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
  return report;
}
asyncForm("image-form", "image-status", async (_data, version) => {
  const files = [...selectedFiles];
  if (!files.length || files.length > 5) throw new Error("Choose between one and five images.");
  const output = byId("image-results");
  output.replaceChildren();
  let saved = 0;
  for (const [index, file] of files.entries()) {
    showStatus("image-status", "Analyzing image " + (index + 1) + " of " + files.length + "…");
    try {
      if (file.size > 8 * 1024 * 1024) throw new Error("Each image must be under 8 MB.");
      const result = await api("image?name=" + encodeURIComponent(file.name), "POST", file);
      if (version !== sessionVersion) return;
      output.append(imageReport(result));
      saved += 1;
    } catch (error) {
      if (version !== sessionVersion) return;
      if (error.status === 401) throw error;
      output.append(el("p", file.name + " · " + error.message, "status error"));
    }
  }
  showStatus("image-status", saved + " of " + files.length + " analyses saved.");
});

async function refreshHistory() {
  const version = sessionVersion;
  const output = byId("history-results");
  output.replaceChildren();
  showStatus("history-status", "Loading saved runs…");
  try {
    const runs = await api("runs");
    if (version !== sessionVersion) return;
    showStatus("history-status", runs.length ? "" : "Your completed diagnostics will appear here.");
    for (const run of runs) {
      const button = el("button", undefined, "quiet history-item");
      button.append(el("span", run.title), el("small", new Date(run.created_at).toLocaleString()));
      button.addEventListener("click", async () => {
        try {
          const {kind, result} = await api("runs/" + run.id);
          if (version !== sessionVersion) return;
          byId(kind + "-results").replaceChildren(kind === "agent" ? agentReport(result) : imageReport(result));
          showStatus(kind + "-status", "Viewing a saved run.");
          selectPanel(kind);
        } catch (error) {
          if (version === sessionVersion) showStatus("history-status", error.message, true);
        }
      });
      output.append(button);
    }
  } catch (error) {
    if (version === sessionVersion) showStatus("history-status", error.message, true);
  }
}

api("session").then(setSession).catch(error => {
  if (error.status !== 401) showStatus("auth-status", error.message, true);
});
