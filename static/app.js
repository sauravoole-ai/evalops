const byId = id => document.getElementById(id);
let signingUp = false;
let selectedFiles = [];
let sessionVersion = 0;
let agentBusy = false;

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
    byId("connected-form").reset();
    byId("connected-checks").replaceChildren();
    addConnectedCheck();
    byId("agent-form").reset();
    setConnectionOpen(false);
    syncApiFormat();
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
    const version = sessionVersion;
    const isAgentRun = statusId === "agent-status";
    if (isAgentRun && agentBusy) return;
    if (isAgentRun) {
      agentBusy = true;
      setAgentControlsDisabled(true);
    }
    button.disabled = true;
    showStatus(statusId);
    try {
      await operation(new FormData(event.currentTarget), version);
    } catch (error) {
      if (version !== sessionVersion) return;
      if (error.status === 401 && id !== "auth-form") {
        setSession(null);
        showStatus("auth-status", "Your session expired. Sign in again.", true);
      } else {
        showStatus(statusId, error.message, true);
      }
    } finally {
      button.disabled = false;
      if (isAgentRun) {
        agentBusy = false;
        setAgentControlsDisabled(false);
      }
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
  report.append(el("div", result.score === null ? "No result" : result.score + "%", "score"));
  const targetLabel = {
    configured: "the configured agent", connected: "your agent", internship: "the Internship Match Assistant",
  };
  report.append(el("p", result.passed + " of " + result.total + " checks passed on "
    + (targetLabel[result.target] || "the scripted demo")));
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
    detail.open = result.target === "internship" || item.outcome === "Error";
    const title = el("summary", item.title + " · ");
    title.append(el("span", item.outcome, item.outcome === "Pass" ? "pass" : "fail"));
    detail.append(title, el("p", "Prompt: " + item.messages.join(" → ")),
      el("p", "Expected: " + item.expected));
    if (item.reply !== null) detail.append(el("p", "Received: " + (item.reply || "(empty)")));
    if (item.explanation) detail.append(el("p", item.explanation));
    if (result.target in targetLabel) detail.append(el("p", item.latency_ms + " ms"));
    cases.append(detail);
  }
  report.append(cases);
  return report;
}
function setAgentControlsDisabled(disabled) {
  document.querySelectorAll('[data-view="agent"] form button[type="submit"], #open-connection')
    .forEach(button => { button.disabled = disabled; });
}

async function runDemo(target, version) {
  setConnectionOpen(false);
  byId("agent-results").replaceChildren();
  showStatus("agent-status", target === "internship"
    ? "Contacting the Internship Match Assistant. The service may take a moment to wake up…"
    : "Running 12 evaluation cases…");
  const result = await api("evaluate", "POST", {target});
  if (version !== sessionVersion) return;
  byId("agent-results").replaceChildren(agentReport(result));
  showStatus("agent-status", "Evaluation saved.");
}
asyncForm("agent-form", "agent-status", (_data, version) => runDemo(byId("target").value, version));
asyncForm("live-demo-form", "agent-status", (_data, version) => runDemo("internship", version));

const connectionForm = byId("connected-form");

function setConnectionOpen(open) {
  connectionForm.hidden = !open;
  const launch = byId("open-connection");
  launch.setAttribute("aria-expanded", String(open));
  launch.textContent = open ? "Close setup" : "Connect an app";
  if (!open) connectionForm.elements.token.value = "";
}

function syncApiFormat() {
  const compatible = connectionForm.elements.format.value === "openai";
  byId("model-field").hidden = !compatible;
  connectionForm.elements.model.required = compatible;
  byId("api-format-help").textContent = compatible
    ? "Enter the full chat completions URL and model ID. EvalOps sends a user message and reads the first text reply."
    : 'Your API should accept {"messages":["Prompt"]} and return {"reply":"Response"}.';
}

byId("open-connection").addEventListener("click", () => {
  const open = connectionForm.hidden;
  setConnectionOpen(open);
  if (open) {
    showStatus("agent-status");
    byId("agent-results").replaceChildren();
    connectionForm.elements.format.focus();
  }
});
connectionForm.elements.format.addEventListener("change", syncApiFormat);
byId("allowed-origin").textContent = location.origin;

function updateConnectedChecks() {
  const checks = byId("connected-checks").children;
  Array.from(checks).forEach((check, index) => {
    check.querySelector("legend").textContent = "Check " + (index + 1);
    check.querySelector(".remove-check").hidden = checks.length === 1;
  });
  byId("add-check").hidden = checks.length >= 6;
}

function addConnectedCheck(focus = false) {
  const container = byId("connected-checks");
  if (container.children.length >= 6) return;
  const check = byId("check-template").content.firstElementChild.cloneNode(true);
  check.querySelector(".remove-check").addEventListener("click", () => {
    check.remove();
    updateConnectedChecks();
    byId("add-check").focus();
  });
  container.append(check);
  updateConnectedChecks();
  if (focus) check.querySelector("textarea").focus();
}

async function readAgentReply(response, format) {
  const reader = response.body?.getReader();
  if (!reader) throw new Error("The agent returned an empty response.");
  const decoder = new TextDecoder();
  let bytes = 0;
  let json = "";
  while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    bytes += value.length;
    if (bytes > 32 * 1024) {
      reader.cancel().catch(() => {});
      throw new Error("The agent response exceeded 32 KB.");
    }
    json += decoder.decode(value, {stream: true});
  }
  let reply;
  try {
    const data = JSON.parse(json + decoder.decode());
    reply = format === "openai" ? data?.choices?.[0]?.message?.content : data?.reply;
  } catch {
    throw new Error("The API did not return valid JSON. Check the URL and selected API format.");
  }
  if (typeof reply !== "string" || reply.length > 2000) {
    throw new Error("Expected a text reply of at most 2,000 characters. Check the selected API format.");
  }
  return reply;
}

async function runConnectedCheck({endpoint, token, format, model}, check) {
  const started = performance.now();
  const headers = {"Content-Type": "application/json"};
  if (token) headers.Authorization = "Bearer " + token;
  let result;
  try {
    const body = format === "openai"
      ? {model, messages: [{role: "user", content: check.prompt}], stream: false}
      : {messages: [check.prompt]};
    const response = await fetch(endpoint, {
      method: "POST", headers, body: JSON.stringify(body),
      credentials: "omit", redirect: "error", signal: AbortSignal.timeout(8000),
    });
    if ([401, 403].includes(response.status)) throw new Error("The API rejected access. Check the API key and permissions.");
    if (response.status === 404) throw new Error("The API route was not found. Check the full chat API URL and model ID.");
    if (!response.ok) throw new Error("The API returned HTTP " + response.status + ".");
    const reply = await readAgentReply(response, format);
    result = token && reply.includes(token)
      ? {error: "The agent echoed the API key. Its reply was discarded."}
      : {reply};
  } catch (error) {
    result = {error: error.name === "TimeoutError" ? "The agent did not reply within 8 seconds."
      : error instanceof TypeError ? "Couldn’t reach the agent. Check the URL, redirects, and CORS settings."
      : error.message};
  }
  return {...check, ...result, latency_ms: Math.min(15000, Math.round(performance.now() - started))};
}

byId("add-check").addEventListener("click", () => addConnectedCheck(true));
byId("fill-example").addEventListener("click", () => {
  const empty = Array.from(byId("connected-checks").children).find(check =>
    !check.querySelector('[name="prompt"]').value.trim() && !check.querySelector('[name="expected"]').value.trim()
  );
  if (!empty) {
    showStatus("agent-status", "Add a blank check to use the example.", true);
    return;
  }
  empty.querySelector('[name="prompt"]').value = "What is your refund window?";
  const expected = empty.querySelector('[name="expected"]');
  expected.value = "30 days";
  expected.focus();
});
addConnectedCheck();
syncApiFormat();

asyncForm("connected-form", "agent-status", async (data, version) => {
  const endpoint = new URL(data.get("endpoint"));
  if (endpoint.protocol !== "https:" || endpoint.username || endpoint.password || endpoint.hash) {
    throw new Error("Enter an HTTPS endpoint without credentials or a fragment in the URL.");
  }
  const token = data.get("token").trim();
  const format = data.get("format");
  const model = data.get("model").trim();
  if (format === "openai" && !model) throw new Error("Enter the model ID for this API.");
  const expected = data.getAll("expected");
  const checks = data.getAll("prompt").map((prompt, index) => ({
    prompt: prompt.trim(), expected: expected[index].trim(),
  }));
  if (checks.some(check => !check.prompt || !check.expected)) {
    throw new Error("Enter a prompt and expected text for each check.");
  }
  if (token && checks.some(check => check.prompt.includes(token) || check.expected.includes(token))) {
    throw new Error("Remove the API key from the test prompts and expected text.");
  }
  connectionForm.elements.token.value = "";
  byId("agent-results").replaceChildren();
  const results = [];
  for (const [index, check] of checks.entries()) {
    if (version !== sessionVersion) return;
    showStatus("agent-status", `Running check ${index + 1} of ${checks.length}…`);
    results.push(await runConnectedCheck({endpoint, token, format, model}, check));
  }
  if (version !== sessionVersion) return;
  const result = await api("evaluate/connected", "POST", {checks: results});
  if (version !== sessionVersion) return;
  byId("agent-results").replaceChildren(agentReport(result));
  showStatus("agent-status", results.every(check => check.error)
    ? "The API returned no usable replies. Open the checks below for details." : "Evaluation saved.",
    results.every(check => check.error));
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
