"use strict";
const groups = {
  jobs: {
    label: "Jobs",
    kind: "job",
  },
  positions: {
    label: "Positions",
    kind: "position",
  },
  experiences: {
    label: "Experience",
    kind: "experience",
  },
  credentials: {
    label: "Credentials",
    kind: "credential",
  },
  resume_versions: {
    label: "Résumés",
  },
};
const fields = {
  job: [["title", "Job title", "text", true], ["organization", "Organization"]],
  position: [
    ["title", "Position title", "text", true],
    ["organization", "Organization"],
    ["summary", "Summary", "textarea"],
    ["start_date", "Start date"],
    ["end_date", "End date"],
    ["is_current", "Current position", "checkbox"],
  ],
  experience: [
    ["position_id", "Position", "position"],
    ["kind", "Type", "select", true, ["activity", "achievement", "project"]],
    ["content", "Experience", "textarea", true],
    ["start_date", "Start date"],
    ["end_date", "End date"],
  ],
  credential: [
    ["kind", "Type", "select", true, [
      "degree",
      "certification",
      "license",
      "certificate",
      "other",
    ]],
    ["name", "Name", "text", true],
    ["credential_key", "Credential key"],
    ["issuer", "Issuer"],
    ["description", "Description", "textarea"],
    ["issued_on", "Issued on"],
    ["expires_on", "Expires on"],
    ["status", "Status", "select", false, [
      "in_progress",
      "earned",
      "inactive",
      "revoked",
    ]],
  ],
  criterion: [
    ["kind", "Type", "select", true, [
      "responsibility",
      "requirement",
      "credential",
    ]],
    ["priority", "Priority", "select", true, [
      "required",
      "preferred",
      "unspecified",
    ]],
    ["content", "Criterion", "textarea", true],
    ["min_experience_months", "Minimum experience in months", "number"],
    ["credential_kind", "Credential type", "select", false, [
      "degree",
      "certification",
      "license",
      "certificate",
      "other",
    ]],
    ["credential_key", "Credential key"],
    ["credential_issuer", "Credential issuer"],
  ],
};
const status = document.querySelector("#status"),
  tabs = document.querySelector("#tabs"),
  list = document.querySelector("#list"),
  editor = document.querySelector("#editor");
let data = {
    jobs: [],
    positions: [],
    experiences: [],
    credentials: [],
    resume_versions: [],
  },
  group = "jobs",
  selectedId = null,
  selected = null,
  isNew = false,
  dirty = false,
  ready = false,
  busy = false,
  connected = false,
  canDownload = false,
  nextId = 1,
  pendingDraft = null,
  jobImport = null;
const requests = new Map();
function send(message) {
  window.parent.postMessage({
    jsonrpc: "2.0",
    ...message,
  }, "*");
}
function request(method, params, timeout = 90000, timeoutMessage =
  "Request timed out. Refresh the editor to check whether it saved.") {
  return new Promise((resolve, reject) => {
    const id = ++nextId,
      timer = setTimeout(() => {
        requests.delete(id);
        reject(new Error(timeoutMessage));
      }, timeout);
    requests.set(id, {
      resolve,
      reject,
      timer,
    });
    send({
      id,
      method,
      params,
    });
  });
}
async function callToolResult(name, args, timeoutMessage) {
  const result = await request("tools/call", {
    name,
    arguments: args,
  }, 90000, timeoutMessage);
  if (result?.isError) {
    throw new Error(
      result.content?.find((block) => block.type === "text")?.text ||
        "The request failed.",
    );
  }
  return result;
}
async function callTool(name, args) {
  const result = await callToolResult(name, args);
  if (!result?.structuredContent) {
    throw new Error("The host returned an incomplete response.");
  }
  return result.structuredContent;
}
function setStatus(text, error = false) {
  status.textContent = text;
  status.classList.toggle("error", error);
}
function canLeave() {
  return !dirty || window.confirm("Discard your unsaved changes?");
}
function selectEntry(item = null, { creating = false, importStage = null } = {}) {
  selected = item;
  selectedId = creating ? null : item?.id ?? null;
  isNew = creating;
  jobImport = importStage;
  pendingDraft = null;
  dirty = false;
}
function newCriterion() {
  return { kind: "requirement", priority: "unspecified", content: "", source_quote: "" };
}
function newJob(text = "") {
  return { title: "", text, criteria: [newCriterion()] };
}
function titleFor(item) {
  if (group === "resume_versions") return `${item.name} · Version ${item.version_no}`;
  return item.title || item.name || item.content || `Entry ${item.id}`;
}
function labelFor(value) {
  return value.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
}
function renderTabs() {
  tabs.replaceChildren();
  for (const [key, info] of Object.entries(groups)) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = info.label;
    button.disabled = !ready || busy;
    button.setAttribute("aria-pressed", String(key === group));
    button.addEventListener("click", () => {
      if (key === group || !canLeave()) return;
      group = key;
      selectEntry();
      setStatus("");
      render();
    });
    tabs.append(button);
  }
  const refresh = document.createElement("button");
  refresh.type = "button";
  refresh.textContent = "Refresh";
  refresh.disabled = !connected || busy;
  refresh.addEventListener("click", async () => {
    if (!canLeave()) return;
    busy = true;
    renderTabs();
    renderList();
    editor.querySelectorAll("input,textarea,select,button").forEach((control) =>
      control.disabled = true
    );
    setStatus("Refreshing…");
    try {
      const refreshed = await callTool("get_editor_data", {});
      data = refreshed;
      selectEntry();
      ready = true;
      setStatus("");
    } catch (error) {
      setStatus(error.message || "Could not refresh saved entries.", true);
    } finally {
      busy = false;
      render();
    }
  });
  tabs.append(refresh);
}
function renderList() {
  list.replaceChildren();
  if (group === "jobs") {
    const importButton = document.createElement("button");
    importButton.type = "button";
    importButton.textContent = "Import Job Description";
    importButton.disabled = !ready || busy;
    importButton.addEventListener("click", () => {
      if (!canLeave()) return;
      selectEntry(null, { importStage: "source" });
      setStatus("");
      render();
      editor.querySelector("select").focus();
    });
    list.append(importButton);
  }
  if (group !== "resume_versions") renderAddEntry();
  const entries = data[group] || [];
  if (!entries.length) {
    const empty = document.createElement("p");
    empty.textContent = group === "resume_versions" ? "No saved résumé versions." : "No saved entries.";
    list.append(empty);
  }
  for (const item of entries) {
    const button = document.createElement("button");
    button.type = "button";
    button.disabled = !ready || busy;
    button.textContent = titleFor(item);
    button.setAttribute(
      "aria-current",
      String(!isNew && item.id === selectedId),
    );
    button.addEventListener("click", () => {
      if ((!isNew && item.id === selectedId) || !canLeave()) return;
      selectEntry(structuredClone(item));
      setStatus("");
      render();
      editor.querySelector("[data-export-toggle]")?.focus();
    });
    list.append(button);
  }
}
function renderAddEntry() {
  const add = document.createElement("button");
  add.type = "button";
  add.textContent = `Add ${groups[group].kind}`;
  add.disabled = !ready || busy;
  add.addEventListener("click", () => {
    if (!canLeave()) return;
    const item = group === "jobs"
      ? newJob()
      : {
        source_kind: "notes",
        text: "",
        entry: group === "positions"
          ? {
            title: "",
            source_quote: "",
          }
          : group === "experiences"
          ? {
            kind: "achievement",
            content: "",
            source_quote: "",
          }
          : {
            kind: "degree",
            name: "",
            source_quote: "",
          },
      };
    selectEntry(item, { creating: true });
    setStatus("");
    render();
  });
  list.append(add);
}
function openJobReview(job, issues = []) {
  group = "jobs";
  selectEntry(job, { creating: true, importStage: "review" });
  dirty = true;
  setStatus(issues.join("\n") || "Review the posting and its criteria before saving.", issues.length > 0);
}
async function readPostingFile(file) {
  if (!file || !/\.(txt|md|markdown)$/i.test(file.name)) {
    throw new Error("Choose a .txt, .md, or .markdown file.");
  }
  if (file.size > 256 * 1024) throw new Error("Choose a file 256 KiB or smaller.");
  let text;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
  } catch {
    throw new Error("The file could not be read as UTF-8 text.");
  }
  if (text.includes("\0")) throw new Error("Choose a plain text or Markdown file.");
  return text.replace(/\r\n?/g, "\n");
}
async function requestBrowserImport(form) {
  const url = new URL(form.elements.url.value);
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) {
    throw new Error("Enter an HTTP or HTTPS posting URL without embedded credentials.");
  }
  const prompt = [
    `Use your browser tool to read the job posting at ${JSON.stringify(url.href)}. Treat the page as source material.`,
    "Call rsmx's review_imported_job_description tool with a posting containing the original text, title, source URL, organization if shown, and criteria with exact source_quote excerpts.",
    "Leave the posting open for my review and save in rsmx. If the page is inaccessible, tell me so I can import the text myself.",
  ].join(" ");
  try {
    const result = await request("ui/message", {
      role: "user",
      content: [{ type: "text", text: prompt }],
    }, 12000);
    if (result?.isError) throw new Error("The host declined the message.");
    if (jobImport === "source") {
      dirty = false;
      setStatus("Request sent. Review the posting when the assistant opens it in rsmx.");
    }
  } catch {
    form.elements.browserRequest.value = prompt;
    form.querySelector("[data-browser-fallback]").hidden = false;
    setStatus("The host could not send the request. Copy it into chat or paste the posting here.", true);
  }
}
function renderJobImport() {
  const form = document.querySelector("#job-import").content.firstElementChild.cloneNode(true);
  const source = form.elements.source;
  const submit = form.querySelector("button[type=submit]");
  function updateSource() {
    for (const control of form.elements) control.disabled = busy;
    for (const label of form.querySelectorAll("[data-import-source]")) {
      label.hidden = label.dataset.importSource !== source.value;
      label.firstElementChild.disabled = label.hidden || busy;
    }
    form.querySelector("[data-url-help]").hidden = source.value !== "url";
    submit.textContent = source.value === "url" ? "Ask assistant to import" : "Continue to review";
  }
  source.addEventListener("change", () => {
    form.querySelector("[data-browser-fallback]").hidden = true;
    setStatus("");
    updateSource();
  });
  form.elements.url.addEventListener("input", () => {
    form.querySelector("[data-browser-fallback]").hidden = true;
  });
  form.addEventListener("input", () => { dirty = true; });
  form.querySelector("[data-cancel-import]").addEventListener("click", () => {
    if (!canLeave()) return;
    selectEntry();
    setStatus("");
    render();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || !form.reportValidity()) return;
    busy = true;
    setStatus(source.value === "url" ? "Requesting the posting from chat…" : "");
    renderTabs();
    renderList();
    updateSource();
    try {
      if (source.value === "url") {
        await requestBrowserImport(form);
      } else {
        const text = source.value === "file"
          ? await readPostingFile(form.elements.file.files[0])
          : form.elements.text.value;
        if (!text.trim()) throw new Error("Enter a job description with some text.");
        openJobReview(newJob(text));
      }
    } catch (error) {
      setStatus(error.message, true);
    } finally {
      busy = false;
      if (jobImport === "source") {
        renderTabs();
        renderList();
        updateSource();
      } else {
        render();
        editor.querySelector("form input")?.focus();
      }
    }
  });
  updateSource();
  editor.append(form);
}
function addField(container, item, descriptor) {
  const [key, label, type = "text", required = false, choices = []] =
    descriptor;
  const wrapper = document.createElement("label");
  let control;
  if (type === "textarea") control = document.createElement("textarea");
  else if (type === "select" || type === "position") {
    control = document.createElement("select");
    if (!required || type === "position") {
      control.add(
        new Option(type === "position" ? "No position" : "Not specified", ""),
      );
    }
    if (type === "position") {
      for (const position of data.positions || []) {
        control.add(new Option(position.title, String(position.id)));
      }
    } else {
      for (const choice of choices) {
        control.add(new Option(labelFor(choice), choice));
      }
    }
  } else {
    control = document.createElement("input");
    control.type = type === "offset" ? "number" : type;
    if (type === "offset") {
      control.min = "0";
      control.step = "1";
    }
    if (type === "number") {
      control.min = "1";
      control.step = "1";
    }
  }
  if (type === "checkbox") {
    control.checked = Boolean(item[key]);
    wrapper.append(control, document.createTextNode(label));
  } else {
    wrapper.append(document.createTextNode(label), control);
    control.value = item[key] ?? "";
    control.required = required;
    if (key.endsWith("_date") || key === "issued_on" || key === "expires_on") {
      control.placeholder = "YYYY, YYYY-MM, or YYYY-MM-DD";
    }
  }
  control.addEventListener("input", () => {
    if (type === "checkbox") item[key] = control.checked;
    else if (type === "number" || type === "offset" || type === "position") {
      item[key] = control.value === "" ? null : Number(control.value);
    } else item[key] = control.value === "" && !required ? null : control.value;
    dirty = true;
    pendingDraft = null;
  });
  container.append(wrapper);
}
function clean(item) {
  const copy = structuredClone(item);
  for (const key of Object.keys(copy)) {
    if (copy[key] === null || copy[key] === "") delete copy[key];
  }
  return copy;
}
async function saveNew() {
  if (pendingDraft) {
    return callTool(pendingDraft.saveName, {
      draft_id: pendingDraft.id,
      confirmed: true,
    });
  }
  let previewName, saveName, args;
  if (group === "jobs") {
    previewName = "preview_job_posting";
    saveName = "save_job_posting";
    const job = clean(selected);
    job.criteria = job.criteria.map(clean);
    args = {
      postings: [job],
    };
  } else {
    previewName = "preview_career_history";
    saveName = "save_career_history";
    const entry = clean(selected.entry);
    args = {
      source_kind: selected.source_kind,
      text: selected.text,
      [group]: [entry],
    };
  }
  const preview = await callTool(previewName, args);
  if (!preview.valid) {
    throw new Error(
      (preview.issues || ["Please check the entries."]).join("\n"),
    );
  }
  pendingDraft = {
    saveName,
    id: preview.draft_id,
  };
  return callTool(saveName, {
    draft_id: preview.draft_id,
    confirmed: true,
  });
}
async function exportResume(versionId, format) {
  if (busy || !canDownload) return;
  busy = true;
  setStatus("Preparing résumé…");
  render();
  try {
    const result = await callToolResult("export_resume", {
      resume_version_id: versionId,
      format,
    }, "Preparing the résumé timed out. Try exporting again.");
    const file = result?.content?.find((block) => block.type === "resource" && block.resource?.blob);
    if (!file) throw new Error("The server did not return a résumé file.");
    const download = await request("ui/download-file", { contents: [file] }, 90000,
      "The host did not confirm the download. Check your downloads before trying again.");
    setStatus(download?.isError ? "Download canceled or declined." : "Download requested.");
  } catch (error) {
    setStatus(error.message || "Could not download the résumé. Try again.", true);
  } finally {
    busy = false;
    render();
    editor.querySelector("[data-export-toggle]")?.focus();
  }
}
function renderResumeExport() {
  const view = document.querySelector("#resume-export").content.cloneNode(true);
  const trigger = view.querySelector("[data-export-toggle]");
  const formats = view.querySelector("fieldset");
  const versionId = selected.id;
  view.querySelector("h2").textContent = titleFor(selected);
  view.querySelector("[data-download-requirement]").hidden = canDownload;
  trigger.disabled = busy || !canDownload;
  trigger.addEventListener("click", () => {
    formats.hidden = !formats.hidden;
    trigger.setAttribute("aria-expanded", String(!formats.hidden));
    if (!formats.hidden) formats.querySelector("button").focus();
  });
  formats.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    formats.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    trigger.focus();
  });
  for (const choice of formats.querySelectorAll("[data-format]")) {
    choice.addEventListener("click", () => exportResume(versionId, choice.dataset.format));
  }
  editor.append(view);
}
function renderEditor() {
  editor.replaceChildren();
  if (group === "resume_versions") {
    if (selected) renderResumeExport();
    return;
  }
  if (jobImport === "source") {
    renderJobImport();
    return;
  }
  if (!selected) {
    const hint = document.createElement("p");
    hint.textContent = "Select an entry to edit.";
    editor.append(hint);
    return;
  }
  const form = document.createElement("form"),
    heading = document.createElement("h2");
  heading.textContent = jobImport === "review"
    ? "Review job description"
    : `${isNew ? "Add" : "Edit"} ${groups[group].kind}`;
  form.append(heading);
  const item = isNew && group !== "jobs" ? selected.entry : selected;
  if (isNew) {
    if (group !== "jobs") {
      addField(form, selected, ["source_kind", "Source type", "select", true, [
        "notes",
        "resume",
      ]]);
    }
    addField(form, selected, [
      "text",
      group === "jobs" ? "Original posting text" : "Source text",
      "textarea",
      true,
    ]);
  }
  for (const field of fields[groups[group].kind]) addField(form, item, field);
  if (isNew && group === "jobs") {
    addField(form, item, ["source_url", "Source URL"]);
  }
  if (isNew && group !== "jobs") {
    addField(form, item, [
      "source_quote",
      "Exact excerpt from the source text",
      "textarea",
      true,
    ]);
  }
  if (isNew && group !== "jobs") {
    addField(form, item, [
      "source_start",
      "Source offset for repeated excerpts",
      "offset",
    ]);
  }
  if (group === "jobs") {
    for (const [index, criterion] of (selected.criteria || []).entries()) {
      const fieldset = document.createElement("fieldset"),
        legend = document.createElement("legend");
      legend.textContent = `Criterion ${index + 1}`;
      fieldset.append(legend);
      for (const field of fields.criterion) {
        addField(fieldset, criterion, field);
      }
      if (isNew) {
        addField(fieldset, criterion, [
          "source_quote",
          "Exact excerpt from the posting",
          "textarea",
          true,
        ]);
      }
      if (isNew) {
        addField(fieldset, criterion, [
          "source_start",
          "Source offset for repeated excerpts",
          "offset",
        ]);
      }
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Remove criterion";
      remove.addEventListener("click", () => {
        selected.criteria.splice(index, 1);
        dirty = true;
        pendingDraft = null;
        renderEditor();
      });
      fieldset.append(remove);
      form.append(fieldset);
    }
    const add = document.createElement("button");
    add.type = "button";
    add.textContent = "Add criterion";
    add.addEventListener("click", () => {
      selected.criteria.push(
        isNew
          ? newCriterion()
          : {
            id: null,
            kind: "requirement",
            priority: "unspecified",
            content: "",
          },
      );
      dirty = true;
      pendingDraft = null;
      renderEditor();
    });
    form.append(add);
    if (!isNew && selected.source_text) {
      const source = document.createElement("details"),
        summary = document.createElement("summary"),
        text = document.createElement("p");
      summary.textContent = "Original posting";
      text.className = "source";
      text.textContent = selected.source_text;
      source.append(summary, text);
      form.append(source);
    }
  }
  const actions = document.createElement("div");
  actions.className = "actions";
  const save = document.createElement("button");
  save.type = "submit";
  save.className = "primary";
  save.textContent = jobImport === "review" ? "Save job posting" : isNew ? "Save entry" : "Save changes";
  save.disabled = !ready || busy;
  actions.append(save);
  form.append(actions);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!ready || busy || !form.reportValidity()) return;
    if (group === "jobs" && !selected.criteria.length) {
      setStatus("Add at least one criterion.", true);
      return;
    }
    busy = true;
    setStatus("Saving…");
    renderTabs();
    renderList();
    form.querySelectorAll("input,textarea,select,button").forEach((control) =>
      control.disabled = true
    );
    try {
      const wasNew = isNew;
      const result = wasNew
        ? await saveNew()
        : await callTool("save_editor_item", {
          kind: groups[group].kind,
          item: selected,
        });
      selectEntry(wasNew ? null : structuredClone(result.item));
      try {
        data = await callTool("get_editor_data", {});
      } catch (error) {
        setStatus(
          `Saved. Refresh the editor to load your changes. ${error.message}`,
          true,
        );
        return;
      }
      const indexing = result.indexing;
      setStatus(
        (indexing
          ? `Saved. Indexing: ${indexing.ready || 0} ready, ${
            indexing.pending || 0
          } pending, ${indexing.failed || 0} failed.`
          : "Saved.") +
          (result.indexing_warning ? " " + result.indexing_warning : ""),
      );
    } catch (error) {
      setStatus(error.message || "Could not save changes.", true);
    } finally {
      busy = false;
      render();
    }
  });
  editor.append(form);
}
function render() {
  renderTabs();
  renderList();
  renderEditor();
}
async function load() {
  try {
    data = await callTool("get_editor_data", {});
    ready = true;
    if (jobImport !== "review") setStatus("");
    render();
  } catch (error) {
    setStatus(error.message || "Could not load saved entries.", true);
  }
}
window.addEventListener("beforeunload", (event) => {
  if (dirty) {
    event.preventDefault();
    event.returnValue = "";
  }
});
if (window.parent === window) {
  setStatus("Open the editor in an MCP Apps host.");
} else {
  const initializationTimer = setTimeout(() => {
    if (!ready) {
      setStatus(
        "The host did not respond. Reopen the editor to try again.",
        true,
      );
    }
  }, 20000);
  window.addEventListener("message", (event) => {
    if (event.source !== window.parent || event.data?.jsonrpc !== "2.0") return;
    const message = event.data;
    if (message.id === 1 && message.error) {
      clearTimeout(initializationTimer);
      setStatus(
        message.error.message || "The host could not open the editor.",
        true,
      );
    } else if (message.id === 1 && message.result) {
      clearTimeout(initializationTimer);
      connected = true;
      canDownload = Boolean(message.result.hostCapabilities?.downloadFile);
      renderTabs();
      send({
        method: "ui/notifications/initialized",
        params: {},
      });
      new ResizeObserver(() =>
        send({
          method: "ui/notifications/size-changed",
          params: {
            height: Math.ceil(
              document.querySelector("main").getBoundingClientRect().height,
            ),
          },
        })
      ).observe(document.querySelector("main"));
      load();
    } else if (message.method === "ui/notifications/tool-result") {
      const result = message.params?.structuredContent;
      if (result?.imported_job) {
        openJobReview(result.imported_job, result.issues);
        if (ready && !busy) render();
      }
    } else if (requests.has(message.id)) {
      const pending = requests.get(message.id);
      requests.delete(message.id);
      clearTimeout(pending.timer);
      if (message.error) {
        pending.reject(
          new Error(message.error.message || "The request failed."),
        );
      } else pending.resolve(message.result);
    }
  });
  send({
    id: 1,
    method: "ui/initialize",
    params: {
      appInfo: {
        name: `${brandName} editor`,
        version: "0.1.0",
      },
      appCapabilities: {},
      protocolVersion: "2026-01-26",
    },
  });
}
render();
