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
  bullets: { label: "Bullets" },
  credentials: {
    label: "Credentials",
    kind: "credential",
  },
  about: {
    label: "About",
  },
  resumes: {
    label: "Résumés",
  },
};
const meGroups = ["positions", "experiences", "bullets", "credentials", "about"];
const resumeSections = {
  about_me: "About me",
  summary: "Summary / intro",
  professional_history: "Professional history",
  educational_history: "Educational history",
  skills: "Skills / abilities / tags",
};
const contactFields = [
  ["full_name", "Full name", "text", "name"],
  ["email", "Email", "email", "email"],
  ["phone", "Phone", "tel", "tel"],
  ["location", "Location", "text", "address-level2"],
  ["website", "Website or portfolio URL", "url", "url"],
];
const resumeDraftFields = {
  profile: "Résumé profile",
  target_job_version_id: "Target job",
  composition: "Contact and bullet layout",
  ...resumeSections,
};
const targetRequiredMessage = "Choose a saved job for the Targeted profile.";
const staleRecordMessage = "This record changed. Reload it before saving your edits.";
const jobImportDetails = {
  manual: {
    heading: "Add job details",
    guidance: "Enter the job title and at least one criterion before saving.",
  },
  assistant: {
    heading: "Review imported job",
    guidance: "Check the title and proposed criteria against the original posting before saving.",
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
const main = document.querySelector("#workspace"),
  homeButton = main.querySelector("[data-home]"),
  status = document.querySelector("#status"),
  tabs = document.querySelector("#tabs"),
  sectionHeader = document.querySelector("#section-header"),
  sectionHeading = document.querySelector("#section-heading"),
  sectionActions = document.querySelector("#section-actions"),
  meNavigation = document.querySelector("#me-navigation"),
  viewFooter = document.querySelector("#view-footer"),
  viewActions = document.querySelector("#view-actions"),
  resumeExportOptions = document.querySelector("#resume-export-options"),
  list = document.querySelector("#list"),
  editor = document.querySelector("#editor"),
  layout = document.querySelector(".layout"),
  importReview = document.querySelector("#import-review"),
  recordHeader = main.querySelector("#record-header"),
  recordNavigation = main.querySelector("#record-navigation"),
  dialog = main.querySelector("#workspace-dialog"),
  dialogContent = dialog.querySelector("#dialog-content"),
  dialogTitle = dialog.querySelector("#dialog-title"),
  dialogClose = dialog.querySelector("#dialog-close"),
  dialogBody = dialog.querySelector("#dialog-body"),
  dialogStatus = dialog.querySelector("#dialog-status"),
  dialogFields = dialog.querySelector("#dialog-fields"),
  discardContent = dialog.querySelector("#discard-content"),
  keepEditing = dialog.querySelector("#keep-editing");
const jobSections = { overview: "Overview", criteria: "Criteria", source: "Original posting" };
const editorWidths = [320, 580, 900];
const widthButton = document.querySelector("#editor-width");
const widthDescription = document.querySelector("#editor-width-description");
const themeButton = document.querySelector("#editor-theme");
const preferredTheme = matchMedia("(prefers-color-scheme: dark)");
let selectedWidth = null;
let fixedHostWidth = null;
let maxHostWidth = null;
let reportedSize = {};
let data = {
    jobs: [],
    positions: [],
    experiences: [],
    bullets: [],
    credentials: [],
    resumes: [],
    about: {},
  },
  group = "jobs",
  meGroup = meGroups[0],
  meExpanded = meGroup,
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
const criterionIds = new WeakMap();
const fieldErrors = new Map();
const expandedCriterionOptions = new Set();
let detailOpener = "";
let meHoverTimer;
let meHoverTarget;
let nextCriterionId = 0;
let saveFeedback = "";
const expandedJobCriteria = new Set();
let jobSection = "overview";
let homeGroup = "jobs";
let homeOpener = "";
let jobsSort = "recent";
let modalKind = "";
let modalOpener = null;
let resumeCreation = null;
let resumeImport = null;
let bulletReview = null;
let confirmDiscard = null;
let awaitingJobImport = false;
let jobVersionError = null;
let jobStale = false;
let resumeVersion = null;
let savedResumeVersion = null;
let resumeSection = "";
let resumeLoadError = null;
let resumeConflict = null;
const pendingImports = [];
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
async function callTool(name, args, timeoutMessage) {
  const result = await callToolResult(name, args, timeoutMessage);
  if (!result?.structuredContent) {
    throw new Error("The host returned an incomplete response.");
  }
  return result.structuredContent;
}
function setStatus(text, error = false) {
  status.replaceChildren(isolatedText(text));
  status.classList.toggle("error", error);
  syncDialogStatus();
}
function syncDialogStatus() {
  const message = modalKind && (busy || (modalKind === "new-job" && jobImport === "assistant"))
    ? status.textContent : "";
  dialogStatus.hidden = !message;
  dialogStatus.textContent = message;
  dialogStatus.classList.toggle("error", status.classList.contains("error"));
}
function restoreDialogFocus() {
  const { element, key } = modalOpener || {};
  const restored = element?.isConnected && !element.disabled ? element
    : key ? main.querySelector('[data-dialog-trigger="' + key + '"]:enabled') : null;
  (restored || recordHeader.querySelector("h2") || tabs.querySelector('[aria-current="true"]'))?.focus();
}
function syncDialog() {
  const confirming = Boolean(confirmDiscard);
  dialogContent.hidden = confirming;
  discardContent.hidden = !confirming;
  dialog.classList.toggle("is-confirming", confirming);
  dialog.setAttribute("aria-labelledby", confirming ? "discard-title" : "dialog-title");
  if (confirming) dialog.setAttribute("aria-describedby", "discard-description");
  else dialog.removeAttribute("aria-describedby");
  if (modalKind || confirming) {
    if (!dialog.open) dialog.showModal();
  } else if (dialog.open) dialog.close();
  reportEditorSize();
}
function openDialog(kind, opener = document.activeElement) {
  modalKind = kind;
  modalOpener = { element: opener, key: opener?.dataset?.dialogTrigger };
  renderDialog();
  const initial = kind === "new-resume" || kind === "jobs-settings" || kind === "resume-import"
    ? firstEditable(dialogBody) : dialogTitle;
  initial?.focus();
}
function canLeave() {
  if (confirmDiscard) return Promise.resolve(false);
  if (!dirty) return Promise.resolve(true);
  const focus = document.activeElement;
  return new Promise((resolve) => {
    confirmDiscard = { resolve, focus };
    syncDialog();
    keepEditing.focus();
  });
}
function finishDiscard(discard) {
  if (!confirmDiscard) return;
  const { resolve, focus } = confirmDiscard;
  confirmDiscard = null;
  syncDialog();
  if (focus?.isConnected && (!discard || modalKind)) focus.focus();
  resolve(discard);
}
async function dismissDialog() {
  if (busy || !modalKind) return;
  const creating = ["new-job", "new-resume", "resume-import"].includes(modalKind);
  if (creating && !await canLeave()) return;
  if (modalKind === "new-job") {
    awaitingJobImport = false;
    selectEntry();
    setStatus("");
  }
  if (modalKind === "new-resume") {
    resumeCreation = null;
    dirty = false;
    fieldErrors.clear();
    saveFeedback = "";
  }
  if (modalKind === "resume-import") {
    resumeImport = null;
    dirty = false;
    setStatus("");
  }
  modalKind = "";
  render();
  restoreDialogFocus();
}
dialogClose.addEventListener("click", dismissDialog);
keepEditing.addEventListener("click", () => finishDiscard(false));
dialog.querySelector("#discard-draft").addEventListener("click", () => finishDiscard(true));
dialog.addEventListener("cancel", (event) => {
  event.preventDefault();
  if (confirmDiscard) finishDiscard(false);
  else dismissDialog();
});
function selectEntry(item = null, { creating = false, importStage = null, opener = "" } = {}) {
  selected = item;
  jobSection = "overview";
  jobVersionError = null;
  jobStale = false;
  expandedJobCriteria.clear();
  resumeVersion = null;
  savedResumeVersion = null;
  resumeSection = "";
  resumeLoadError = null;
  resumeConflict = null;
  bulletReview = null;
  isNew = creating;
  jobImport = importStage;
  detailOpener = opener;
  pendingDraft = null;
  dirty = false;
  fieldErrors.clear();
  expandedCriterionOptions.clear();
  saveFeedback = "";
}
function firstEditable(container) {
  return container?.querySelector("select:enabled, :is(input, textarea):enabled:not([readonly])");
}
function entryContainer() {
  return modalKind === "new-job" || modalKind === "new-resume" ? dialogBody : editor;
}
function focusEntry() {
  const container = entryContainer();
  (firstEditable(container) || container.querySelector("h2") || dialogTitle)?.focus();
}
function focusCriterion(index, editNew = false) {
  const container = entryContainer();
  const rows = container.querySelectorAll("[data-criterion]");
  const row = rows[Math.min(index, rows.length - 1)];
  const disclosure = row?.closest(".job-criterion");
  if (editNew) row?.querySelector('[name="content"]')?.focus();
  else (disclosure?.querySelector("summary") || firstEditable(row) || container.querySelector("[data-add-criterion]"))?.focus();
}
function focusListOpener(opener) {
  const button = [...main.querySelectorAll("[data-entry-opener]")]
    .find((entry) => entry.dataset.entryOpener === opener && !entry.closest("[hidden]"));
  (button || (sectionHeader.hidden ? tabs.querySelector('[aria-current="true"]') : sectionHeading))?.focus();
}
function entryOpener(key, item) {
  return `${key}-entry-${key === "jobs" ? item.job_posting_id ?? item.id : item.id}`;
}
function newCriterion() {
  return { kind: "requirement", content: "", source_quote: "" };
}
function newJob(text = "") {
  return { title: "", text, criteria: [newCriterion()] };
}
function titleFor(item) {
  return item.title || item.name || item.content || `Entry ${item.id}`;
}
function labelFor(value) {
  return value.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
}
function jobDisambiguator(job) {
  const sameName = data.jobs.filter((entry) => entry.title === job.title &&
    (entry.organization || "") === (job.organization || ""));
  if (sameName.length < 2) return "";
  if (job.source_url && sameName.filter((entry) => entry.source_url === job.source_url).length === 1) {
    return job.source_url.replace(/^https?:\/\//, "");
  }
  return `Posting version #${job.id}`;
}
function workspaceSection() {
  if (meGroups.includes(group)) return "me";
  return group;
}
async function openGroup(key, home = false) {
  if (busy || (!home && key === workspaceSection() && !selected) || !await canLeave()) return;
  if (!home) {
    homeGroup = key;
    homeOpener = "";
  }
  group = homeGroup === "me" ? meGroup : homeGroup;
  meExpanded = meGroup;
  modalKind = "";
  selectEntry();
  setStatus("");
  render();
  focusListOpener(homeOpener);
}
homeButton.addEventListener("click", () => openGroup(homeGroup, true));
function openEntry(key, item, options) {
  group = key;
  homeOpener = options?.opener || "";
  if (meGroups.includes(key)) meExpanded = meGroup = key;
  selectEntry(item, options);
  setStatus("");
  if (key === "resumes") showResumeVersion(item.versions[0]?.id);
  else if (key === "bullets") loadBullet(item.id);
  else {
    render();
    if (isSavedJob()) recordHeader.querySelector("h2")?.focus();
    else focusEntry();
  }
}
function showImportedJob(result) {
  if (modalKind !== "new-job") modalOpener = { key: "new-job" };
  awaitingJobImport = false;
  homeGroup = "jobs";
  openJobDetails(result.imported_job, "assistant", result.issues);
  render();
  dialogTitle.focus();
}
function renderPendingImport() {
  importReview.replaceChildren();
  importReview.hidden = !pendingImports.length;
  if (importReview.hidden) return;
  const label = pendingImports.length === 1 ? "Review imported job" : `Review imported job (${pendingImports.length} waiting)`;
  const button = viewButton(label, async () => {
    if (!busy && await canLeave()) showImportedJob(pendingImports.shift());
  });
  importReview.append(button);
}
function viewButton(label, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.disabled = busy;
  button.addEventListener("click", action);
  return button;
}
function isolatedText(text, direction = "auto") {
  const textRun = document.createElement("bdi");
  textRun.dir = direction;
  textRun.textContent = text;
  return textRun;
}
function viewHeading(text) {
  const heading = document.createElement("h2");
  heading.append(text);
  heading.tabIndex = -1;
  return heading;
}
function workspaceForm(title) {
  const form = document.createElement("form");
  form.id = "entry-form";
  form.append(viewHeading(title));
  return form;
}
function saveWorkspaceForm(form, kind, item, onSaved, label = "Save changes") {
  const actions = document.createElement("div");
  actions.className = "actions save-actions";
  const save = document.createElement("button");
  save.type = "submit";
  save.className = "primary";
  save.textContent = label;
  save.disabled = !ready || busy || (kind === "job" && jobStale);
  actions.append(save);
  form.append(actions);
  appendSaveFeedback(form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!ready || busy || (kind === "job" && jobStale)) return;
    const missingTitle = kind === "job" && !item.title?.trim();
    const missingTarget = kind === "resume" && item.profile === "targeted" && item.target_job_version_id == null;
    if (missingTitle || missingTarget) {
      const settings = missingTitle ? "job-settings" : "resume-settings";
      const field = missingTitle ? "#job-settings-title" : "#resume-target-job";
      openDialog(settings, viewActions.querySelector('[data-dialog-trigger="' + settings + '"]'));
      const control = dialogBody.querySelector(field);
      if (missingTitle && control.value) control.setCustomValidity("Enter a job title.");
      control.focus();
      control.reportValidity();
      return;
    }
    if (!form.reportValidity()) return;
    if (kind === "job" && !item.criteria.length) {
      fieldErrors.clear();
      saveFeedback = "Add at least one criterion before saving.";
      jobSection = "criteria";
      renderEditor();
      focusSaveFeedback();
      return;
    }
    busy = true;
    saveFeedback = "";
    fieldErrors.clear();
    setStatus("Saving…");
    render();
    try {
      const result = await callTool("save_editor_item", { kind, item });
      onSaved(result.item);
      dirty = false;
      const message = kind === "resume" || kind === "job" ? `Version ${result.item.version_no} saved.` : "Saved.";
      setStatus([message, result.indexing_warning].filter(Boolean).join(" "));
    } catch (error) {
      const message = toolErrorMessage(error);
      if (kind === "resume" && message === staleRecordMessage) {
        resumeConflict = {};
      } else if (kind === "job" && (message === staleRecordMessage ||
          message === "This record is no longer available in the workspace.")) {
        jobStale = true;
        saveFeedback = "This posting changed or is no longer available. Copy any edits you want to keep, then select Reload latest.";
      } else {
        collectSaveErrors(form, error);
      }
      setStatus("");
    } finally {
      busy = false;
      render();
      if (resumeConflict) focusResumeConflict();
      else if (saveFeedback || fieldErrors.size) focusSaveFeedback();
      else (editor.querySelector('#entry-form .save-actions:not([hidden]) button[type="submit"]')
        || recordHeader.querySelector("h2")
        || editor.querySelector("h2"))?.focus();
    }
  });
  return actions;
}
async function loadBullet(id) {
  busy = true;
  bulletReview = null;
  setStatus("Loading bullet…");
  render();
  try {
    const { item } = await callTool("get_resume_bullet", { bullet_id: id });
    bulletReview = { item, experienceIds: [] };
    setStatus("");
  } catch (error) {
    bulletReview = { error: toolErrorMessage(error) };
    setStatus("");
  } finally {
    busy = false;
    render();
    editor.querySelector("h2")?.focus();
  }
}
async function saveBulletReview(review) {
  if (busy) return;
  if (!review.experienceIds.length && !review.newExperience) {
    review.error = "Choose existing Experience or create an Experience entry.";
    renderEditor();
    editor.querySelector("[role=alert]")?.focus();
    return;
  }
  const args = { bullet_id: review.item.id, request_id: review.requestId ||= makeCreationToken(), confirmed: true };
  if (review.experienceIds.length) args.experience_ids = review.experienceIds;
  if (review.newExperience) {
    const { kind, content, position_id } = review.newExperience;
    args.new_experience = { kind, content, origin_id: review.originId, ...(position_id ? { position_id } : {}) };
  }
  busy = true;
  review.error = "";
  setStatus("Saving Experience links…");
  render();
  try {
    const result = await callTool("review_resume_bullet", args);
    bulletReview = { item: result.item, experienceIds: [] };
    selected = { ...selected, linked_count: result.item.linked_count };
    data.bullets = data.bullets.map((bullet) => bullet.id === selected.id ? selected : bullet);
    let refreshNote = "";
    if (result.created_experience_id) {
      try {
        data = await callTool("get_editor_data", {});
      } catch {
        refreshNote = " Select Refresh to load the new Experience entry.";
      }
    }
    dirty = false;
    setStatus((result.indexing_warning || (result.created_experience_id
      ? "Experience saved and linked." : "Experience links saved.")) + refreshNote);
  } catch (error) {
    review.error = toolErrorMessage(error);
    setStatus("");
  } finally {
    busy = false;
    render();
    (editor.querySelector("[role=alert]") || editor.querySelector("h2"))?.focus();
  }
}
function renderBulletReview() {
  const form = workspaceForm("Review bullet");
  editor.append(form);
  const review = bulletReview;
  if (!review) return;
  showResumeImportError(form, review);
  if (!review.item) {
    form.append(viewButton("Retry loading bullet", () => loadBullet(selected.id)));
    return;
  }

  const bullet = review.item;
  const content = document.createElement("p");
  content.append(isolatedText(bullet.content));
  form.append(content, formNote(bullet.linked_count ? "Linked" : "Needs review"));
  if (bullet.origins.length) {
    const sources = document.createElement("details");
    sources.open = true;
    const summary = document.createElement("summary");
    summary.textContent = "Résumé sources";
    sources.append(summary);
    for (const origin of bullet.origins) {
      const quote = document.createElement("blockquote");
      quote.append(isolatedText(origin.source_quote));
      sources.append(formNote([origin.filename, origin.section, origin.context].filter(Boolean).join(" · ")), quote);
    }
    form.append(sources);
  }
  if (bullet.experiences.length) {
    const linked = document.createElement("ul");
    linked.setAttribute("aria-label", "Linked Experience");
    for (const experience of bullet.experiences) {
      const value = document.createElement("li");
      value.append(isolatedText(experience.content));
      linked.append(value);
    }
    form.append(linked);
  }

  const available = data.experiences.filter((experience) => experience.confirmed_at
    && !bullet.experiences.some(({ id }) => id === experience.id));
  if (available.length) {
    const field = document.createElement("fieldset");
    const legend = document.createElement("legend");
    legend.textContent = "Link existing Experience";
    field.append(legend);
    for (const experience of available) {
      const label = document.createElement("label");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.disabled = busy;
      checkbox.checked = review.experienceIds.includes(experience.id);
      checkbox.addEventListener("change", () => {
        review.experienceIds = checkbox.checked ? [...review.experienceIds, experience.id]
          : review.experienceIds.filter((id) => id !== experience.id);
        dirty = true;
      });
      const position = data.positions.find(({ id }) => id === experience.position_id);
      label.append(checkbox, isolatedText(position ? experience.content + " · " + position.title : experience.content));
      field.append(label);
    }
    form.append(field);
  }

  if (review.newExperience) {
    const field = document.createElement("fieldset");
    const legend = document.createElement("legend");
    legend.textContent = "New Experience";
    field.append(legend);
    if (bullet.origins.length > 1) {
      const label = document.createElement("label");
      const source = document.createElement("select");
      for (const origin of bullet.origins) {
        source.add(new Option([origin.filename, origin.role || origin.context || origin.section,
          origin.ordinal + 1].join(" · "), String(origin.id)));
      }
      source.value = String(review.originId);
      source.addEventListener("change", () => { review.originId = Number(source.value); });
      label.append("Source excerpt", source);
      field.append(label);
    }
    const origin = bullet.origins.find(({ id }) => id === review.originId);
    const excerpt = formNote(origin.source_quote);
    excerpt.id = "experience-source-excerpt";
    field.append(excerpt);
    field.querySelector("select")?.addEventListener("change", () => {
      const selectedOrigin = bullet.origins.find(({ id }) => id === review.originId);
      excerpt.replaceChildren(isolatedText(selectedOrigin.source_quote));
    });
    addField(field, review.newExperience, fields.experience[0], "bullet-experience");
    addField(field, review.newExperience, fields.experience[1], "bullet-experience");
    const description = addField(field, review.newExperience,
      ["content", "What did you do?", "textarea", true], "bullet-experience");
    description.setAttribute("aria-describedby", excerpt.id);
    field.append(viewButton("Cancel new Experience", () => {
      review.newExperience = null;
      dirty = Boolean(review.experienceIds.length);
      renderEditor();
      editor.querySelector("[data-create-experience]")?.focus();
    }));
    form.append(field);
  } else if (bullet.origins.length) {
    const create = viewButton("Create Experience", () => {
      review.originId = bullet.origins[0].id;
      review.newExperience = { kind: "", content: "" };
      renderEditor();
      editor.querySelector("#bullet-experience-content")?.focus();
    });
    create.dataset.createExperience = "";
    form.append(create);
  }

  if (available.length || bullet.origins.length) {
    const actions = document.createElement("div");
    actions.className = "actions";
    const save = document.createElement("button");
    save.type = "submit";
    save.className = "primary";
    save.disabled = busy;
    save.textContent = "Confirm Experience links";
    actions.append(save);
    form.append(actions);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      saveBulletReview(review);
    });
    form.addEventListener("input", () => { review.requestId = null; });
  }
  if (busy) for (const control of form.elements) control.disabled = true;
}

function renderContact() {
  const form = workspaceForm("About");
  for (const [key, label, type, autocomplete] of contactFields) {
    const control = addField(form, selected, [key, label, type]);
    control.autocomplete = autocomplete;
    control.disabled = busy;
  }
  saveWorkspaceForm(form, "about", selected, (item) => {
    data.about = item;
    selected = structuredClone(item);
  });
  editor.append(form);
}
function makeCreationToken() {
  return Array.from(crypto.getRandomValues(new Uint32Array(4)), (value) =>
    value.toString(16).padStart(8, "0")).join("");
}
function draftResume(targetJob) {
  return {
    resume_id: null,
    name: targetJob ? `${targetJob.title} résumé` : "",
    creation_token: makeCreationToken(),
    profile: targetJob ? "targeted" : "general",
    target_job_version_id: targetJob?.id ?? null,
    target_job_title: targetJob?.title,
    target_job_organization: targetJob?.organization,
    target_job_revision: targetJob?.version_no,
    about_me: contactFields.map(([key]) => data.about?.[key]).filter(Boolean).join("\n"),
  };
}
function startResume(targetJob = null, opener = document.activeElement) {
  if (busy || dirty) return;
  resumeCreation = { item: draftResume(targetJob), targetJob, baseId: "" };
  if (targetJob) homeOpener = entryOpener("jobs", targetJob);
  openDialog("new-resume", opener);
}
async function showResumeVersion(id) {
  if (id == null) {
    render();
    recordHeader.querySelector("h2")?.focus();
    return;
  }
  const inSettings = modalKind === "resume-settings";
  if (busy || !await canLeave()) return;
  busy = true;
  resumeLoadError = null;
  setStatus("Loading résumé…");
  render();
  try {
    const { item } = await readResumeVersion(id);
    resumeVersion = item;
    savedResumeVersion = structuredClone(item);
    dirty = false;
    resumeConflict = null;
    saveFeedback = "";
    fieldErrors.clear();
  } catch (error) {
    resumeLoadError = { id, message: toolErrorMessage(error) };
  } finally {
    busy = false;
    setStatus("");
    render();
    (inSettings
      ? (dialogBody.querySelector("[data-retry-resume]") || dialogBody.querySelector("#resume-version"))
      : editor.querySelector("[data-retry-resume]") || recordHeader.querySelector("h2"))?.focus();
  }
}
function readResumeVersion(id) {
  return callTool("get_resume_version", { resume_version_id: id },
    "Loading this version timed out. Try again.");
}
function acceptSavedResume(item) {
  let record = data.resumes.find((resume) => resume.id === item.resume_id);
  if (!record) {
    record = { id: item.resume_id, name: item.name, versions: [] };
    data.resumes.push(record);
    data.resumes.sort((a, b) => a.name.localeCompare(b.name) || a.id - b.id);
  }
  if (!record.versions.some(({ id }) => id === item.id)) {
    const { id, version_no, profile, target_job_version_id } = item;
    record.versions.unshift({ id, version_no, profile, target_job_version_id });
    record.versions.sort((a, b) => b.version_no - a.version_no);
  }
  selected = record;
  detailOpener = entryOpener("resumes", record);
  isNew = false;
  resumeVersion = item;
  savedResumeVersion = structuredClone(item);
}
function renderVersionPicker() {
  const label = document.createElement("label");
  label.textContent = "Versions";
  const picker = document.createElement("select");
  picker.id = "resume-version";
  selected.versions.forEach(({ id, version_no }, index) => {
    const option = new Option(`${version_no}${index ? "" : " (latest)"}`, String(id));
    option.dir = "ltr";
    picker.add(option);
  });
  const current = String(resumeVersion?.id ?? resumeLoadError?.id ?? selected.versions[0].id);
  picker.value = current;
  picker.disabled = busy;
  picker.addEventListener("change", () => {
    const requested = Number(picker.value);
    picker.value = current;
    if (String(requested) !== current) showResumeVersion(requested);
  });
  label.append(picker);
  return label;
}
function addTargetJob(form, profile, historical, version) {
  const label = document.createElement("label");
  label.textContent = "Target job";
  const picker = document.createElement("select");
  picker.className = "target-job";
  picker.id = "resume-target-job";
  picker.name = "target_job_version_id";
  picker.dataset.field = "target_job_version_id";
  picker.add(new Option("", ""));
  const jobs = new Map();
  for (const job of data.jobs) {
    const detail = jobDisambiguator(job);
    const titles = [job.title, job.organization].filter(Boolean);
    jobs.set(String(job.id), { titles, detail });
  }
  const id = version.target_job_version_id;
  if (id != null && !jobs.has(String(id))) {
    const { target_job_title: title, target_job_organization: org, target_job_revision: revision } = version;
    jobs.set(String(id), { titles: [title, org].filter(Boolean), detail: `Job version ${revision}` });
  }
  for (const [value, { titles, detail }] of jobs) {
    const option = new Option([detail, ...titles].filter(Boolean).join(" · "), value);
    option.dir = "auto";
    picker.add(option);
  }
  picker.value = id == null ? "" : String(id);
  picker.disabled = historical || busy || Boolean(resumeConflict?.latest);
  const hint = formNote("");
  hint.id = "resume-target-hint";
  const detailNote = formNote("");
  detailNote.id = "resume-target-detail";
  detailNote.classList.add("target-job-detail");
  const error = formNote("");
  error.id = "resume-target-error";
  error.className = "field-error error";
  error.hidden = true;
  function describeTarget() {
    const ids = [error, hint, detailNote].filter((note) => !note.hidden).map((note) => note.id);
    if (ids.length) picker.setAttribute("aria-describedby", ids.join(" "));
    else picker.removeAttribute("aria-describedby");
  }
  function syncTarget() {
    const required = profile.value === "targeted";
    picker.required = !historical && required;
    picker.options[0].text = required ? "Choose a saved job" : "No target job";
    hint.hidden = historical || !required || jobs.size > 0;
    hint.replaceChildren(isolatedText("Save a posting in Jobs before creating a targeted résumé.", "ltr"));
    const target = jobs.get(picker.value);
    const targetParts = target ? target.titles.map((title) => isolatedText(title)) : [];
    if (target?.detail) targetParts.push(isolatedText(target.detail, "ltr"));
    detailNote.hidden = !targetParts.length;
    detailNote.replaceChildren();
    targetParts.forEach((part, index) => {
      if (index) detailNote.append(" · ");
      detailNote.append(part);
    });
    if (!picker.validity.valueMissing) {
      error.hidden = true;
      picker.removeAttribute("aria-invalid");
    }
    describeTarget();
  }
  picker.addEventListener("invalid", (event) => {
    event.preventDefault();
    error.replaceChildren(isolatedText(targetRequiredMessage, "ltr"));
    error.hidden = false;
    picker.setAttribute("aria-invalid", "true");
    describeTarget();
    if (form.querySelector(":is(input, select, textarea):invalid") === picker) {
      picker.focus({ preventScroll: true });
      picker.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  });
  picker.addEventListener("change", () => {
    version.target_job_version_id = picker.value ? Number(picker.value) : null;
    dirty = true;
    syncTarget();
  });
  profile.addEventListener("input", syncTarget);
  syncTarget();
  label.append(picker);
  form.append(label, error, hint, detailNote);
}
function changeResumeSection(key) {
  resumeSection = key;
  saveFeedback = "";
  fieldErrors.clear();
  setStatus(dirty ? "Draft changes kept. Save a new version when ready." : "");
  render();
  ((key ? firstEditable(editor) : null) || editor.querySelector("h2"))?.focus();
}
function focusResumeConflict() {
  editor.querySelector("#resume-conflict")?.focus();
}
function resumeFieldValue(version, key) {
  return version[key] ?? (key === "target_job_version_id" ? null : "");
}
function sameResumeField(first, second, key) {
  const left = resumeFieldValue(first, key);
  const right = resumeFieldValue(second, key);
  return key === "composition" ? JSON.stringify(left) === JSON.stringify(right) : left === right;
}
function applyResumeRecovery(recovery, keepMine = false) {
  const { records, latest, edited, overlaps } = recovery;
  data = records;
  acceptSavedResume(latest);
  resumeVersion = { ...latest };
  for (const [key, value] of edited) {
    if (keepMine || !overlaps.includes(key)) resumeVersion[key] = value;
  }
  dirty = Object.keys(resumeDraftFields).some((key) =>
    !sameResumeField(resumeVersion, latest, key));
  resumeConflict = null;
  setStatus(dirty ? `Version ${latest.version_no} loaded with your draft edits.`
    : `Version ${latest.version_no} loaded.`);
}
async function reviewLatestResume() {
  const original = savedResumeVersion;
  const draft = resumeVersion;
  busy = true;
  resumeConflict = {};
  setStatus("Loading the latest version…");
  render();
  try {
    const records = await callTool("get_editor_data", {});
    const record = records.resumes.find(({ id }) => id === draft.resume_id);
    if (!record?.versions.length) {
      throw new Error("The saved résumé is unavailable. Copy any draft text you want to keep.");
    }
    const { item: latest } = await callTool("get_resume_version", {
      resume_version_id: record.versions[0].id,
    });
    const edited = new Map(Object.keys(resumeDraftFields)
      .filter((key) => !sameResumeField(original, draft, key))
      .map((key) => [key, resumeFieldValue(draft, key)]));
    const overlaps = [...edited.keys()].filter((key) =>
      !sameResumeField(latest, original, key) && !sameResumeField(latest, draft, key));
    const recovery = { records, latest, edited, overlaps };
    if (overlaps.length) {
      resumeConflict = recovery;
      setStatus("");
    } else applyResumeRecovery(recovery);
  } catch (error) {
    resumeConflict = { error: toolErrorMessage(error) };
    setStatus("");
  } finally {
    busy = false;
    render();
    if (resumeConflict) focusResumeConflict();
    else (firstEditable(editor) || editor.querySelector("h2"))?.focus();
  }
}
function conflictValue(key, value, records) {
  if (key === "profile") return labelFor(value);
  if (key === "composition" && value) {
    return [...Object.values(value.contact).filter(Boolean),
      ...value.history.map((block) => block.text ?? `• ${block.content}`)].join("\n") || "Empty";
  }
  if (key !== "target_job_version_id") return value || "Empty";
  if (value === null) return "No target job";
  const job = records.jobs.find(({ id }) => id === value);
  return job ? [job.title, job.organization, jobDisambiguator(job)].filter(Boolean).join(" · ")
    : `Posting version #${value}`;
}
function appendResumeConflict(form) {
  const conflict = resumeConflict;
  const panel = document.createElement("div");
  panel.className = "save-feedback";
  panel.id = "resume-conflict";
  panel.tabIndex = -1;
  const message = document.createElement("p");
  message.append(isolatedText(conflict.latest
    ? "Both you and the latest version changed these fields. Choose which values to keep."
    : "A newer version was saved while you were editing. Your draft is still here.", "ltr"));
  panel.append(message);
  const actions = document.createElement("div");
  actions.className = "actions";
  if (!conflict.latest) {
    if (conflict.error) panel.append(formNote(conflict.error));
    actions.append(viewButton("Review latest version", reviewLatestResume));
  } else {
    for (const key of conflict.overlaps) {
      const detail = document.createElement("details");
      const title = document.createElement("summary");
      title.textContent = resumeDraftFields[key];
      const values = document.createElement("dl");
      for (const [label, versionValue] of [["Saved value", resumeFieldValue(conflict.latest, key)],
        ["Your edit", conflict.edited.get(key)]]) {
        const term = document.createElement("dt");
        const value = document.createElement("dd");
        term.textContent = label;
        value.append(isolatedText(conflictValue(key, versionValue, conflict.records)));
        values.append(term, value);
      }
      detail.append(title, values);
      panel.append(detail);
    }
    for (const [name, keepMine] of [["Use saved values", false], ["Keep my edits", true]]) {
      actions.append(viewButton(name, () => {
        applyResumeRecovery(conflict, keepMine);
        render();
        (firstEditable(editor) || editor.querySelector("h2"))?.focus();
      }));
    }
  }
  panel.append(actions);
  form.append(panel);
}
function formNote(message) {
  const note = document.createElement("p");
  note.className = "form-note";
  if (message) note.append(isolatedText(message));
  return note;
}
function appendResumeChoices(form, version, historical = false) {
  const profile = addField(form, version, ["profile", "Résumé profile", "select", true, ["general", "targeted", "academic"]]);
  profile.disabled = historical || busy || Boolean(resumeConflict?.latest);
  addTargetJob(form, profile, historical, version);
}
function appendResumeLoadError(container) {
  if (!resumeLoadError) return;
  const error = formNote(resumeLoadError.message);
  error.classList.add("error");
  error.setAttribute("role", "alert");
  const retry = viewButton("Try loading version again", () => showResumeVersion(resumeLoadError.id));
  retry.dataset.retryResume = "";
  container.append(error, retry);
}
function renderResumeSettings() {
  const form = document.createElement("form");
  form.id = "resume-settings";
  form.className = "settings-fields";
  if (selected.versions.length) form.append(renderVersionPicker());
  if (resumeVersion) {
    const historical = resumeVersion.id !== selected.versions[0]?.id;
    appendResumeChoices(form, resumeVersion, historical);
    if (historical) form.append(formNote("Historical version. Select the latest version to edit."));
  }
  appendResumeLoadError(form);
  addDialogActions(form);
  dialogFields.append(form);
}
function appendResumeStartingPoint(form, creation) {
  const versions = data.resumes.filter(({ versions }) => versions.length)
    .map(({ name, versions }) => ({ name, ...versions[0] }))
    .sort((left, right) => right.id - left.id);
  if (!versions.length) return;

  const defaultVersion = versions.find((version) =>
    version.profile === "general" && version.target_job_version_id == null);
  const label = document.createElement("label");
  const picker = document.createElement("select");
  picker.disabled = busy;
  picker.add(new Option("Create new", ""));
  if (defaultVersion) {
    picker.add(new Option(`Use default · ${defaultVersion.name}`, String(defaultVersion.id)));
  }
  for (const version of versions) {
    if (version === defaultVersion) continue;
    const disambiguator = versions.some((other) => other.id !== version.id && other.name === version.name)
      ? ` · #${version.id}` : "";
    const option = new Option(`Copy ${version.name}${disambiguator}`, String(version.id));
    option.dir = "auto";
    picker.add(option);
  }
  picker.value = creation.baseId;
  picker.addEventListener("change", () => {
    creation.baseId = picker.value;
    dirty = true;
  });
  label.append("Starting point", picker);
  form.append(label);
}
function renderNewResume() {
  const creation = resumeCreation;
  const { item, targetJob } = creation;
  const form = document.createElement("form");
  form.id = "new-resume-form";
  form.className = "settings-fields";
  if (targetJob) {
    const target = formNote("");
    const posting = [targetJob.title, targetJob.organization].filter(Boolean).join(" · ");
    target.append("Target job: ", isolatedText(posting), " · ", isolatedText(`Version ${targetJob.version_no}`, "ltr"));
    form.append(target);
  }
  addField(form, item, ["name", "Résumé name", "text", true]).disabled = busy;
  if (targetJob) appendResumeStartingPoint(form, creation);
  else appendResumeChoices(form, item);
  appendSaveFeedback(form);
  addDialogActions(form, "Create résumé");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || !form.reportValidity()) return;
    busy = true;
    saveFeedback = "";
    setStatus("Creating résumé…");
    renderDialog();
    try {
      const draft = { ...item };
      if (creation.baseId) {
        const { item: base } = await readResumeVersion(Number(creation.baseId));
        for (const section of Object.keys(resumeSections)) draft[section] = base[section];
        if (base.composition) draft.composition = base.composition;
      }
      const result = await callTool("save_editor_item", { kind: "resume", item: draft });
      group = "resumes";
      selectEntry();
      acceptSavedResume(result.item);
      if (homeGroup === "resumes") homeOpener = detailOpener;
      modalKind = "";
      resumeCreation = null;
      setStatus("Résumé created.");
    } catch (error) {
      saveFeedback = saveFailureMessage(toolErrorMessage(error));
      setStatus("");
    } finally {
      busy = false;
      render();
      if (modalKind) focusSaveFeedback();
      else recordHeader.querySelector("h2")?.focus();
    }
  });
  dialogFields.append(form);
}
function renderComposedHistory(form, history, locked) {
  const list = document.createElement("ol");
  list.className = "resume-history";
  function updateHistory(focusIndex) {
    dirty = true;
    renderEditor();
    syncResumeExport();
    const row = editor.querySelector('[data-history-index="' + focusIndex + '"]');
    (row?.querySelector("textarea, button:enabled") || editor.querySelector("[data-add-history]"))?.focus();
  }
  history.forEach((block, index) => {
    const row = document.createElement("li");
    row.dataset.historyIndex = index;
    if ("bullet_id" in block) {
      const text = document.createElement("p");
      text.className = "resume-history-bullet";
      text.append(isolatedText(block.content));
      row.append(text);
    } else if (locked) {
      row.append(formNote(block.text));
    } else {
      const field = addField(row, block, ["text", "History text", "textarea"], "history-" + index);
      field.rows = 2;
    }
    if (!locked) {
      const buttons = document.createElement("div");
      buttons.className = "resume-history-actions";
      for (const [distance, label] of [[-1, "Move up"], [1, "Move down"]]) {
        const to = index + distance;
        const button = viewButton(label, () => {
          [history[index], history[to]] = [history[to], history[index]];
          updateHistory(to);
        });
        button.disabled = to < 0 || to >= history.length;
        buttons.append(button);
      }
      buttons.append(viewButton("Remove", () => {
        history.splice(index, 1);
        updateHistory(Math.min(index, history.length - 1));
      }));
      row.append(buttons);
    }
    list.append(row);
  });
  form.append(list);
  if (locked) return;
  const actions = document.createElement("div");
  actions.className = "resume-history-actions";
  const addText = viewButton("Add history text", () => {
    history.push({ text: "" });
    updateHistory(history.length - 1);
  });
  addText.dataset.addHistory = "";
  actions.append(addText);
  const available = data.bullets.filter(({ id }) => !history.some(({ bullet_id }) => bullet_id === id));
  if (available.length) {
    const label = document.createElement("label");
    const picker = document.createElement("select");
    picker.add(new Option("Choose a saved bullet", ""));
    for (const bullet of available) picker.add(new Option(bullet.content, String(bullet.id)));
    label.append("Saved bullet", picker);
    const add = viewButton("Add bullet", () => {
      const bullet = available.find(({ id }) => id === Number(picker.value));
      if (!bullet) return;
      history.push({ bullet_id: bullet.id, content: bullet.content });
      updateHistory(history.length - 1);
    });
    add.disabled = true;
    picker.addEventListener("change", () => { add.disabled = !picker.value; });
    actions.append(label, add);
  }
  form.append(actions);
}

function renderResume() {
  const version = resumeVersion;
  if (!version) {
    if (busy) return;
    if (resumeLoadError) appendResumeLoadError(editor);
    else editor.append(formNote("No saved versions are available."));
    return;
  }
  const historical = version.id !== selected.versions[0]?.id;
  const form = workspaceForm(resumeSection === "contact" ? "Contact info" : resumeSections[resumeSection] || "Overview");
  const locked = historical || busy || Boolean(resumeConflict?.latest);
  if (resumeSection === "contact") {
    for (const [key, label, type, autocomplete] of contactFields) {
      const control = addField(form, version.composition.contact, [key, label, type]);
      control.autocomplete = autocomplete;
      control.readOnly = locked;
    }
  } else if (resumeSection === "professional_history" && version.composition) {
    renderComposedHistory(form, version.composition.history, locked);
  } else if (resumeSection) {
    if (version.legacy_text && resumeSection === "summary") {
      form.append(formNote("This version was saved as a single text block."));
    }
    const text = addField(form, version, [resumeSection, "Section text", "textarea"]);
    text.className = "resume-section-text";
    text.readOnly = historical || Boolean(resumeConflict?.latest);
    text.disabled = busy;
  } else if (!busy) {
    form.append(formNote("Choose a section to view or edit it."));
  }
  if (historical) form.append(formNote(`Version ${version.version_no} · Read only`));
  if (resumeConflict) appendResumeConflict(form);
  else if (!historical) {
    const actions = saveWorkspaceForm(form, "resume", version, acceptSavedResume, "Save new version");
    actions.hidden = !dirty;
    form.addEventListener("input", () => {
      actions.hidden = !dirty;
      syncResumeExport();
    });
  }
  const exportNote = formNote("");
  exportNote.id = "resume-export-note";
  exportNote.hidden = true;
  form.append(exportNote);
  editor.append(form);
}
function addDialogActions(form, submitLabel, closeLabel = submitLabel ? "Cancel" : "Done") {
  const actions = document.createElement("div");
  actions.className = "actions dialog-actions";
  actions.append(viewButton(closeLabel, dismissDialog));
  if (submitLabel) {
    const submit = document.createElement("button");
    submit.type = "submit";
    submit.className = "primary";
    submit.textContent = submitLabel;
    submit.disabled = !ready || busy;
    actions.append(submit);
  } else {
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      dismissDialog();
    });
  }
  form.append(actions);
  return actions;
}
function renderJobsSettings() {
  const form = document.createElement("form");
  const label = document.createElement("label");
  const sort = document.createElement("select");
  sort.add(new Option("Recently updated", "recent"));
  sort.add(new Option("Job title A–Z", "title"));
  sort.value = jobsSort;
  label.append("Sort jobs", sort);
  form.append(label);
  sort.addEventListener("change", () => {
    jobsSort = sort.value;
    renderList();
  });
  addDialogActions(form);
  dialogFields.append(form);
}
function renderNewJob() {
  if (jobImport === "source") renderJobImport();
  else if (selected) renderEntryForm(dialogFields);
  else {
    const choices = document.createElement("div");
    choices.className = "new-job-choices";
    const manual = viewButton("Manual entry", () => {
      openJobDetails(newJob(), "manual");
      renderDialog();
      dialogTitle.focus();
    });
    manual.append(Object.assign(document.createElement("span"), { textContent: "Enter the posting and its criteria." }));
    const importJob = viewButton("Import", () => {
      jobImport = "source";
      renderDialog();
      firstEditable(dialogBody)?.focus();
    });
    importJob.append(Object.assign(document.createElement("span"), { textContent: "Use pasted text, a local file, or a URL." }));
    for (const button of [manual, importJob]) {
      button.setAttribute("aria-label", button.firstChild.textContent);
      choices.append(button);
    }
    dialogFields.append(choices);
  }
}
function renderDialog() {
  dialogFields.replaceChildren();
  dialogClose.disabled = busy;
  syncDialogStatus();
  if (modalKind) {
    dialogTitle.textContent = {
      "jobs-settings": "Jobs list settings",
      "job-settings": "Job settings",
      "resume-settings": "Résumé settings",
      "new-resume": "New résumé",
      "resume-import": resumeImport?.preview?.status === "ready" ? "Review imported résumé" : "Import résumé",
      "new-job": jobImport === "source" ? "Import job" : jobImportDetails[jobImport]?.heading || "New job",
    }[modalKind];
    ({
      "jobs-settings": renderJobsSettings,
      "job-settings": renderJobSettings,
      "resume-settings": renderResumeSettings,
      "new-resume": renderNewResume,
      "resume-import": renderResumeImport,
      "new-job": renderNewJob,
    })[modalKind]();
  }
  syncDialog();
}

function renderTabs() {
  homeButton.disabled = !ready || busy;
  tabs.hidden = isRecordDetail();
  tabs.replaceChildren();
  if (tabs.hidden) return;
  for (const [key, label] of [["me", "Me"], ["jobs", "Jobs"], ["resumes", "Resume"]]) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.disabled = !ready || busy;
    button.setAttribute("aria-current", String(key === workspaceSection()));
    button.addEventListener("click", () => openGroup(key));
    tabs.append(button);
  }
}
function actionButton(label, icon, action) {
  const button = viewButton("", action);
  button.className = "section-action";
  const symbol = document.createElement("span");
  symbol.className = `action-icon action-icon-${icon}`;
  symbol.setAttribute("aria-hidden", "true");
  const tooltip = document.createElement("span");
  tooltip.className = "action-label";
  tooltip.setAttribute("aria-hidden", "true");
  button.append(symbol, tooltip);
  setActionLabel(button, label);
  button.addEventListener("keydown", (event) => {
    if (event.key === "Escape") button.dataset.hideLabel = "";
  });
  for (const event of ["blur", "pointerleave"]) {
    button.addEventListener(event, () => delete button.dataset.hideLabel);
  }
  return button;
}
function setActionLabel(button, label) {
  button.setAttribute("aria-label", label);
  button.lastElementChild.textContent = label;
}
function addLabel(key) {
  return key === "jobs" ? "Add job manually" : `Add ${groups[key].kind}`;
}
function syncMeAddAction() {
  const add = sectionActions.querySelector("[data-me-add]");
  add.hidden = meExpanded === "about" || meExpanded === "bullets";
  if (!add.hidden) setActionLabel(add, addLabel(meExpanded));
}
function isSavedJob() {
  return group === "jobs" && Boolean(selected) && !isNew;
}
function isHistoricalJob(job) {
  return Boolean(job.versions?.length && job.id !== job.versions[0].id);
}
function isRecordDetail() {
  return isSavedJob() || (group === "resumes" && Boolean(selected));
}
function dialogButton(label, icon, kind, activate = (button) => openDialog(kind, button)) {
  const button = actionButton(label, icon, () => activate(button));
  button.dataset.dialogTrigger = kind;
  button.setAttribute("aria-haspopup", "dialog");
  button.disabled = !ready || busy;
  return button;
}
function linkedResume(job) {
  const postingVersions = new Set((job.versions || [job]).map(({ id }) => id));
  const matches = data.resumes.filter(({ versions }) =>
    postingVersions.has(versions[0]?.target_job_version_id));
  return matches.sort(({ versions: [left] }, { versions: [right] }) =>
    Number(right.target_job_version_id === job.id) - Number(left.target_job_version_id === job.id)
      || right.id - left.id)[0];
}
function applyToJob(button) {
  if (!isSavedJob() || busy || dirty || jobStale) return;
  const resume = linkedResume(selected);
  if (resume) {
    const opener = entryOpener("resumes", resume);
    selectEntry(resume, { opener });
    group = "resumes";
    showResumeVersion(resume.versions[0].id);
  } else startResume(selected, button);
}
async function openPostingLink(url) {
  const job = selected;
  try {
    const result = await request("ui/open-link", { url }, 5000, "The host did not open the posting link.");
    if (result?.isError) throw new Error("The host declined the posting link.");
  } catch {
    if (selected !== job) return;
    const fallback = editor.querySelector("[data-posting-link-fallback]");
    if (!fallback) return;
    fallback.hidden = false;
    if (!dialog.open && !fallback.closest("[hidden]")) {
      const input = fallback.querySelector("input");
      input.focus();
      input.select();
    }
  }
}
function postingLink(job) {
  try {
    const url = new URL(job.source_url);
    if (["http:", "https:"].includes(url.protocol) && !url.username && !url.password) return url.href;
  } catch {
    return null;
  }
  return null;
}
function renderSectionActions() {
  const section = workspaceSection();
  const hasFooter = section === "jobs" || section === "resumes";
  main.dataset.section = section;
  sectionHeader.hidden = hasFooter;
  viewFooter.hidden = !hasFooter;
  meNavigation.hidden = section !== "me";
  sectionActions.replaceChildren();
  viewActions.replaceChildren();
  resumeExportOptions.replaceChildren();
  if (hasFooter) {
    viewActions.setAttribute("aria-label", section === "jobs" ? "Job actions" : "Résumé actions");
    viewActions.append(refreshButton());
  }
  if (section === "resumes") {
    if (!selected) {
      viewActions.append(dialogButton("Add résumé", "add", "new-resume", (button) => startResume(null, button)));
      viewActions.append(dialogButton("Import résumé", "import", "resume-import", startResumeImport));
    } else {
      if (resumeVersion?.id) renderResumeExport();
      else {
        const exportButton = actionButton("Export", "export", () => {});
        exportButton.disabled = true;
        viewActions.append(exportButton);
      }
      viewActions.append(dialogButton("Résumé settings", "settings", "resume-settings"));
    }
    return;
  }
  if (section === "jobs") {
    if (isSavedJob()) {
      const apply = actionButton("Apply", "apply", () => applyToJob(apply));
      apply.dataset.applyJob = "";
      apply.dataset.dialogTrigger = "apply-job";
      if (!linkedResume(selected)) apply.setAttribute("aria-haspopup", "dialog");
      viewActions.append(apply, dialogButton("Job settings", "settings", "job-settings"));
    } else {
      const add = dialogButton("Add job", "add", "new-job", (button) => {
        selectEntry();
        jobImport = "choose";
        openDialog("new-job", button);
      });
      add.dataset.entryOpener = "add";
      viewActions.append(add, dialogButton("Jobs list settings", "settings", "jobs-settings"));
    }
    return;
  }
  sectionHeading.textContent = "Me";
  const add = actionButton("", "add", () => addEntry(meExpanded));
  add.dataset.entryOpener = "add";
  add.dataset.meAdd = "";
  add.disabled = !ready || busy;
  sectionActions.append(refreshButton(), add);
  syncMeAddAction();
}
async function refreshWorkspace(reloadLatest = false) {
  if (busy || !await canLeave()) return;
  const job = isSavedJob() ? selected : null;
  const resume = group === "resumes" ? selected : null;
  const previousResumeId = resumeVersion?.id;
  const historicalResume = previousResumeId && previousResumeId !== resume?.versions[0]?.id;
  const contactOpen = group === "about" && selected;
  const bulletOpen = group === "bullets" && selected;
  const previousJobSection = jobSection;
  const previousResumeSection = resumeSection;
  busy = true;
  render();
  setStatus("Refreshing…");
  try {
    const records = await callTool("get_editor_data", {});
    let item = contactOpen ? records.about : null;
    let version = null;
    let opener = contactOpen ? "contact" : "";
    const bullet = bulletOpen && records.bullets.find(({ id }) => id === selected.id);
    const bulletItem = bullet ? (await callTool("get_resume_bullet", { bullet_id: bullet.id })).item : null;
    if (bullet) {
      item = bullet;
      opener = entryOpener("bullets", bullet);
    }
    if (job) {
      item = records.jobs.find((entry) => entryOpener("jobs", entry) === entryOpener("jobs", job)) ?? null;
      if (item && !reloadLatest && isHistoricalJob(job) && item.versions.some(({ id }) => id === job.id)) {
        ({ item } = await callTool("get_job_version", { job_version_id: job.id }, "Loading this posting version timed out. Try again."));
      }
      if (item) opener = entryOpener("jobs", item);
    }
    if (resume) {
      item = records.resumes.find((entry) => entry.id === resume.id) ?? null;
      if (item) {
        opener = entryOpener("resumes", item);
        const id = historicalResume && item.versions.some((entry) => entry.id === previousResumeId)
          ? previousResumeId : item.versions[0]?.id;
        if (id != null) ({ item: version } = await readResumeVersion(id));
      }
    }
    data = records;
    selectEntry(item ? structuredClone(item) : null, { opener });
    if (bulletItem) bulletReview = { item: bulletItem, experienceIds: [] };
    if (job && item) jobSection = previousJobSection;
    if (resume && item) {
      resumeVersion = version;
      savedResumeVersion = version ? structuredClone(version) : null;
      resumeSection = previousResumeSection;
    }
    ready = true;
    const unavailable = Boolean((job || resume || bulletOpen) && !item);
    setStatus(unavailable ? "This record is no longer available." : "", unavailable);
  } catch (error) {
    setStatus(error.message || "Could not refresh saved entries.", true);
  } finally {
    busy = false;
    render();
    const retry = reloadLatest ? editor.querySelector("[data-reload-job]") : null;
    (retry || main.querySelector("[data-refresh]:enabled") || recordHeader.querySelector("h2"))?.focus();
  }
}
function refreshButton() {
  const refresh = actionButton("Refresh", "refresh", () => refreshWorkspace());
  refresh.dataset.refresh = "";
  refresh.disabled = !connected || busy;
  return refresh;
}
function renderMeNavigation() {
  for (const key of meGroups) {
    const heading = document.createElement("h3");
    const button = viewButton(groups[key].label, () => {
      clearTimeout(meHoverTimer);
      meHoverTarget = null;
      meGroup = key;
      expandMePanel(key);
    });
    button.id = `me-toggle-${key}`;
    button.className = "me-toggle";
    button.disabled = !ready || busy;
    const panel = document.createElement("div");
    panel.id = `me-panel-${key}`;
    panel.className = "me-panel";
    button.setAttribute("aria-controls", panel.id);
    panel.setAttribute("role", "region");
    panel.setAttribute("aria-labelledby", button.id);
    heading.append(button);

    const expanded = meExpanded === key;
    button.setAttribute("aria-expanded", String(expanded));
    panel.hidden = !expanded;
    if (expanded) renderMePanel(panel, key);

    button.addEventListener("pointermove", (event) => {
      if (event.pointerType !== "mouse" || button.disabled || meExpanded === key ||
          meHoverTarget === button || !matchMedia("(any-hover: hover)").matches) return;
      clearTimeout(meHoverTimer);
      meHoverTarget = button;
      meHoverTimer = setTimeout(() => {
        meHoverTarget = null;
        if (!button.isConnected || !button.matches(":hover")) return;
        const focus = document.activeElement;
        if (list.querySelector(".me-panel:not([hidden])")?.contains(focus) ||
            focus?.matches("[data-me-add]")) return;
        expandMePanel(key);
      }, 180);
    });
    button.addEventListener("pointerleave", () => {
      if (meHoverTarget !== button) return;
      clearTimeout(meHoverTimer);
      meHoverTarget = null;
    });
    meNavigation.append(heading);
    list.append(panel);
  }
}
function expandMePanel(key) {
  if (meExpanded === key) return;
  meExpanded = key;
  for (const button of meNavigation.querySelectorAll(".me-toggle")) {
    const expanded = button.id === `me-toggle-${key}`;
    const panel = document.getElementById(button.getAttribute("aria-controls"));
    button.setAttribute("aria-expanded", String(expanded));
    panel.hidden = !expanded;
    if (expanded && !panel.hasChildNodes()) renderMePanel(panel, key);
  }
  syncMeAddAction();
}
function renderMePanel(panel, key) {
  if (key !== "about") {
    renderEntries(panel, key);
    return;
  }
  const button = viewButton("Contact info", async () => {
    if (busy || (group === key && selected) || !await canLeave()) return;
    openEntry(key, structuredClone(data.about), { opener: "contact" });
  });
  button.className = "entry-row";
  button.dataset.entryOpener = "contact";
  button.disabled = !ready || busy;
  button.setAttribute("aria-current", String(group === key && Boolean(selected)));
  panel.append(button);
}
function renderList() {
  clearTimeout(meHoverTimer);
  meHoverTarget = null;
  list.replaceChildren();
  meNavigation.replaceChildren();
  if (workspaceSection() === "me") renderMeNavigation();
  else renderEntries(list, group);
}
function renderEntries(container, key) {
  const entries = key === "jobs" && jobsSort === "title"
    ? [...data.jobs].sort((left, right) => left.title.localeCompare(right.title) || right.id - left.id)
    : data[key] || [];
  if (!entries.length) {
    const empty = document.createElement("p");
    empty.textContent = key === "resumes" ? "No saved résumés." : "No saved entries.";
    container.append(empty);
  }
  for (const item of entries) {
    const button = document.createElement("button");
    const current = key === group && !isNew && Boolean(selected) &&
      entryOpener(key, item) === entryOpener(key, selected);
    button.type = "button";
    button.className = "entry-row";
    button.disabled = !ready || busy;
    button.dataset.entryOpener = entryOpener(key, item);
    button.setAttribute("aria-current", String(current));

    const title = document.createElement("span");
    title.className = "entry-title";
    title.append(isolatedText(titleFor(item)));
    button.append(title);
    if (key === "jobs" && item.organization?.trim()) {
      const organization = document.createElement("span");
      organization.className = "entry-organization";
      organization.append(isolatedText(item.organization));
      button.append(organization);
    }
    const jobDetail = key === "jobs" ? jobDisambiguator(item) : "";
    if (jobDetail) {
      const source = document.createElement("span");
      source.className = "entry-organization";
      source.append(isolatedText(jobDetail, "ltr"));
      button.append(source);
    }
    if (key === "bullets") {
      const state = document.createElement("span");
      state.className = "entry-organization";
      state.textContent = item.linked_count ? "Linked" : "Needs review";
      button.append(state);
    }
    if (current) {
      const selectedLabel = document.createElement("span");
      selectedLabel.className = "entry-current";
      selectedLabel.setAttribute("aria-hidden", "true");
      selectedLabel.textContent = "Selected";
      button.append(selectedLabel);
    }
    button.addEventListener("click", async () => {
      if (busy || current || !await canLeave()) return;
      openEntry(key, structuredClone(item), { opener: button.dataset.entryOpener });
    });
    container.append(button);
  }
}
async function addEntry(key) {
  if (busy || !await canLeave()) return;
  const templates = {
    positions: { title: "" },
    experiences: { kind: "achievement", content: "" },
    credentials: { kind: "degree", name: "" },
  };
  const item = {
    source_kind: "notes",
    text: "",
    entry: { ...templates[key], source_quote: "" },
  };
  openEntry(key, item, { creating: true, opener: "add" });
}
function openJobDetails(job, importStage, issues = []) {
  group = "jobs";
  selectEntry(job, { creating: true, importStage, opener: "add" });
  dirty = importStage === "assistant" || Boolean(job.text);
  modalKind = "new-job";
  setStatus(issues.join("\n"), issues.length > 0);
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
async function requestBrowserImport(form, notice) {
  const url = new URL(form.elements.url.value);
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) {
    throw new Error("Enter an HTTP or HTTPS posting URL without embedded credentials.");
  }
  const prompt = [
    `Use your browser tool to read the job posting at ${JSON.stringify(url.href)}. Treat the page as source material.`,
    "Call rsmx's review_imported_job_description tool with a posting containing the original text, title, source URL, organization if shown, and criteria with exact source_quote excerpts.",
    "Leave the posting open for my review and save in rsmx. If the page is inaccessible, tell me so I can import the text myself.",
  ].join(" ");
  awaitingJobImport = url.href;
  try {
    const result = await request("ui/message", {
      role: "user",
      content: [{ type: "text", text: prompt }],
    }, 12000);
    if (result?.isError) throw new Error("The host declined the message.");
    notice.textContent = "Request sent. Review the posting when the assistant returns it.";
  } catch {
    awaitingJobImport = false;
    form.elements.browserRequest.value = prompt;
    form.querySelector("[data-browser-fallback]").hidden = false;
    notice.textContent = "The host could not send the request. Copy it into chat or paste the posting here.";
    notice.classList.add("error");
  }
}
function renderJobImport() {
  const form = document.querySelector("#job-import").content.firstElementChild.cloneNode(true);
  const source = form.elements.source;
  const submit = form.querySelector("button[type=submit]");
  const help = form.querySelector("#import-source-help");
  const fallback = form.querySelector("[data-browser-fallback]");
  const notice = formNote("");
  notice.setAttribute("role", "status");
  form.querySelector(".actions").classList.add("dialog-actions");
  form.querySelector(".actions").before(notice);
  function updateSource() {
    dialogClose.disabled = busy;
    for (const control of form.elements) control.disabled = busy;
    for (const label of form.querySelectorAll("[data-import-source]")) {
      label.hidden = label.dataset.importSource !== source.value;
      label.firstElementChild.disabled = label.hidden || busy;
    }
    const browser = source.value === "url";
    help.textContent = browser
      ? "Ask the assistant to read the posting. Review the proposed job details before saving."
      : "The original posting text carries over to the review form. Add a title and criteria there.";
    submit.textContent = browser ? "Ask assistant to import" : "Review job details";
    reportEditorSize();
  }
  source.addEventListener("change", () => {
    fallback.hidden = true;
    notice.textContent = "";
    updateSource();
  });
  form.addEventListener("input", (event) => {
    if (event.target === form.elements.browserRequest) return;
    awaitingJobImport = false;
    fallback.hidden = true;
    notice.textContent = "";
    dirty = Boolean(form.elements.text.value || form.elements.file.files.length || form.elements.url.value);
  });
  form.querySelector("[data-cancel-import]").addEventListener("click", dismissDialog);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || !form.reportValidity()) return;
    busy = true;
    fallback.hidden = true;
    notice.classList.remove("error");
    notice.textContent = source.value === "url" ? "Requesting the posting from chat…" : "";
    updateSource();
    try {
      if (source.value === "url") {
        await requestBrowserImport(form, notice);
      } else {
        const text = source.value === "file"
          ? await readPostingFile(form.elements.file.files[0])
          : form.elements.text.value;
        if (!text.trim()) throw new Error("Enter a job description with some text.");
        openJobDetails(newJob(text), "manual");
      }
    } catch (error) {
      notice.textContent = error.message;
      notice.classList.add("error");
    } finally {
      busy = false;
      const pending = pendingImports.findIndex((result) => matchesImportRequest(result));
      if (jobImport === "source" && pending !== -1) {
        showImportedJob(pendingImports.splice(pending, 1)[0]);
      } else if (jobImport === "source") {
        renderPendingImport();
        updateSource();
        if (!fallback.hidden) {
          form.elements.browserRequest.focus();
          form.elements.browserRequest.select();
        } else submit.focus();
      } else {
        render();
        dialogTitle.focus();
      }
    }
  });
  updateSource();
  dialogFields.append(form);
}
function startResumeImport(opener) {
  resumeImport = { error: "", preview: null, review: null, saved: null };
  openDialog("resume-import", opener);
}
function appendImportNotices(container, notices) {
  if (!notices?.length) return;
  const details = document.createElement("details");
  details.className = "resume-import-notices";
  details.open = true;
  const heading = document.createElement("summary");
  heading.textContent = "Source notices (" + notices.length + ")";
  const list = document.createElement("ul");
  for (const notice of notices) {
    const row = document.createElement("li");
    row.append(isolatedText(notice.message));
    if (notice.excerpt) row.append(formNote(notice.excerpt));
    list.append(row);
  }
  details.append(heading, list);
  container.append(details);
}
function showResumeImportError(container, state) {
  if (!state.error) return;
  const note = formNote(state.error);
  note.classList.add("error");
  note.setAttribute("role", "alert");
  note.tabIndex = -1;
  container.append(note);
}
async function readResumeFile(file) {
  if (!file || !/\.(pdf|docx|txt)$/i.test(file.name)) {
    throw new Error("Choose a PDF, Word (.docx), or UTF-8 text (.txt) file.");
  }
  if (file.size > 5 * 1024 * 1024) throw new Error("Choose a file 5 MiB or smaller.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  const chunks = [];
  for (let index = 0; index < bytes.length; index += 8192) {
    chunks.push(String.fromCharCode(...bytes.subarray(index, index + 8192)));
  }
  return btoa(chunks.join(""));
}
function resetResumeImport() {
  resumeImport = { error: "", preview: null, review: null, saved: null };
  dirty = false;
  renderDialog();
  firstEditable(dialogBody)?.focus();
}
async function previewResumeFile(form) {
  const state = resumeImport;
  const file = form.elements.file.files[0];
  if (!file || busy) return;
  busy = true;
  dialogClose.disabled = true;
  for (const control of form.elements) control.disabled = true;
  setStatus("Reading résumé…");
  const previousError = form.querySelector("[role=alert]");
  previousError?.remove();
  try {
    const file_base64 = await readResumeFile(file);
    state.preview = await callTool("preview_resume_import", { filename: file.name, file_base64 },
      "The résumé preview timed out. Try the upload again.");
    if (state.preview.status === "ready") {
      const { name, contact, sections, bullets, draft_id } = state.preview;
      state.review = { name, contact: { ...contact }, sections: { ...sections },
        bullet_indices: new Set(bullets.map(({ index }) => index)) };
      if (!draft_id) throw new Error("The host returned an incomplete résumé preview.");
    }
    state.error = "";
  } catch (error) {
    state.preview = null;
    state.error = toolErrorMessage(error);
  } finally {
    busy = false;
    setStatus("");
    renderDialog();
    (dialogFields.querySelector("[role=alert]") || (state.preview ? dialogTitle : firstEditable(dialogBody)))?.focus();
  }
}
function finishResumeImport(records, version, outcome) {
  data = records;
  group = homeGroup = "resumes";
  selectEntry();
  acceptSavedResume(version);
  homeOpener = detailOpener;
  modalKind = "";
  resumeImport = null;
  if (outcome.status === "already_imported") {
    setStatus("This résumé was already imported. Opened the saved version.");
    return;
  }
  const notes = [`Résumé imported. Bullets added: ${outcome.added_bullets}. Bullets reused: ${outcome.reused_bullets}.`];
  if (outcome.contact_fields_filled.length) notes.push("Empty workspace contact fields were filled.");
  if (outcome.contact_conflicts.length) notes.push("Existing workspace contact values were kept where they differed.");
  if (outcome.notices.length) notes.push("Source notices were shown in the review.");
  setStatus(notes.join(" "));
}
async function openImportedResume(state, save = false) {
  if (busy) return;
  busy = true;
  state.error = "";
  setStatus(save ? "Saving résumé…" : "Opening résumé…");
  renderDialog();
  try {
    if (save) {
      const { name, contact, sections, bullet_indices } = state.review;
      const strings = (values) => Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value ?? ""]));
      state.saved = await callTool("save_resume_import", {
        draft_id: state.preview.draft_id,
        confirmed: true,
        review: { name, contact: strings(contact), sections: strings(sections), bullet_indices: [...bullet_indices] },
      });
      dirty = false;
    }
    const outcome = state.saved || state.preview;
    const { item } = await readResumeVersion(outcome.resume_version_id);
    let records;
    try {
      records = await callTool("get_editor_data", {});
    } catch {
      state.error = "The résumé is saved. Try opening it again to refresh the workspace.";
      return;
    }
    finishResumeImport(records, item, outcome);
  } catch (error) {
    state.error = toolErrorMessage(error);
  } finally {
    busy = false;
    if (resumeImport) {
      setStatus("");
      renderDialog();
      (dialogFields.querySelector("[role=alert]") || dialogTitle)?.focus();
    } else {
      render();
      recordHeader.querySelector("h2")?.focus();
    }
  }
}
function renderResumeImport() {
  const state = resumeImport;
  const { preview, review, saved } = state;
  const form = document.createElement("form");
  form.id = "resume-import-form";
  if (!preview) {
    const label = document.createElement("label");
    const file = document.createElement("input");
    file.type = "file";
    file.name = "file";
    file.accept = ".pdf,.docx,.txt";
    file.required = true;
    file.disabled = busy;
    label.append("Résumé file", file);
    form.append(label, formNote("Text-based PDF, Word (.docx), or UTF-8 text (.txt). Up to 5 MiB."));
    showResumeImportError(form, state);
    addDialogActions(form, "Preview résumé");
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      previewResumeFile(form);
    });
  } else if (saved || preview.status === "already_imported") {
    form.append(formNote(saved?.status === "saved" ? "Your résumé was saved." : "This résumé has already been imported."));
    appendImportNotices(form, (saved || preview).notices);
    showResumeImportError(form, state);
    addDialogActions(form, "Open saved résumé");
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      openImportedResume(state);
    });
  } else if (preview.status === "nothing_to_import") {
    form.append(formNote("No supported résumé fields were found. Choose another file or copy the relevant content into a text file."));
    appendImportNotices(form, preview.notices);
    form.append(viewButton("Choose another file", resetResumeImport));
  } else {
    addField(form, review, ["name", "Résumé name", "text", true]).maxLength = 255;
    const contact = document.createElement("fieldset");
    const legend = document.createElement("legend");
    legend.textContent = "Contact info";
    contact.append(legend);
    for (const [key, label, type, autocomplete] of contactFields) {
      const control = addField(contact, review.contact, [key, label, type], "import-contact");
      control.autocomplete = autocomplete;
      control.maxLength = 500;
      if (preview.contact_conflicts?.includes(key)) {
        const hint = formNote("The workspace has a different value. This value will appear on the imported résumé.");
        hint.id = control.id + "-conflict";
        control.setAttribute("aria-describedby", hint.id);
        contact.append(hint);
      }
    }
    form.append(contact);
    for (const key of Object.keys(preview.sections)) {
      const label = key === "skills" ? "Technical skills" : resumeSections[key];
      addField(form, review.sections, [key, label, "textarea"]);
    }
    if (preview.bullets.length) {
      const bullets = document.createElement("fieldset");
      const bulletLegend = document.createElement("legend");
      bulletLegend.textContent = "Bullets";
      bullets.append(bulletLegend, formNote("Choose which bullets to include. Confirm their Experience links later in Me → Bullets."));
      for (const bullet of preview.bullets) {
        const label = document.createElement("label");
        const check = document.createElement("input");
        check.type = "checkbox";
        check.checked = review.bullet_indices.has(bullet.index);
        check.addEventListener("change", () => {
          if (check.checked) review.bullet_indices.add(bullet.index);
          else review.bullet_indices.delete(bullet.index);
          dirty = true;
        });
        label.append(check, isolatedText(bullet.content));
        bullets.append(label, formNote([bullet.section, bullet.context].filter(Boolean).join(" · ")));
      }
      form.append(bullets);
    }
    appendImportNotices(form, preview.notices);
    showResumeImportError(form, state);
    const actions = addDialogActions(form, "Import résumé");
    actions.prepend(viewButton("Choose another file", async () => {
      if (await canLeave()) resetResumeImport();
    }));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      openImportedResume(state, true);
    });
  }
  if (busy) {
    for (const control of form.elements) control.disabled = true;
  }
  dialogFields.append(form);
}

function matchesImportRequest(result) {
  return modalKind === "new-job" && jobImport === "source" &&
    Boolean(awaitingJobImport) && postingLink(result.imported_job) === awaitingJobImport;
}
function addField(container, item, descriptor, fieldScope = container.id || container.closest("form").id) {
  const [key, label, type = "text", fieldRequired = false, choices = []] =
    descriptor;
  const intakePriority = key === "priority" && isNew;
  const required = fieldRequired && !intakePriority;
  const wrapper = document.createElement("label");
  let control;
  if (type === "textarea") control = document.createElement("textarea");
  else if (type === "select" || type === "position") {
    control = document.createElement("select");
    if (intakePriority) {
      const value = item.priority === "unspecified" ? "unspecified" : "";
      control.add(new Option("Unspecified", value));
    } else if (!required || type === "position") {
      control.add(
        new Option(type === "position" ? "No position" : "Not specified", ""),
      );
    }
    if (type === "position") {
      for (const position of data.positions || []) {
        const option = new Option(position.title, String(position.id));
        option.dir = "auto";
        control.add(option);
      }
    } else {
      for (const choice of choices) {
        if (intakePriority && choice === "unspecified") continue;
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
    const date = key.endsWith("_date") || key === "issued_on" || key === "expires_on";
    if (date) control.placeholder = "YYYY, YYYY-MM, or YYYY-MM-DD";
    if (date || key === "source_url" || key === "credential_key" ||
        ["email", "tel", "url", "number", "offset"].includes(type)) {
      control.dir = "ltr";
    } else if (type === "text" || type === "textarea") {
      control.dir = "auto";
    }
  }
  control.id = fieldScope + "-" + key;
  control.name = key;
  control.dataset.field = key;
  container.append(wrapper);
  const messages = fieldErrors.get(control.id);
  let feedback;
  if (messages) {
    feedback = document.createElement("p");
    feedback.id = control.id + "-error";
    feedback.className = "field-error error";
    feedback.append(isolatedText(messages.join("\n")));
    wrapper.after(feedback);
    control.setAttribute("aria-invalid", "true");
    const descriptions = [control.getAttribute("aria-describedby"), feedback.id].filter(Boolean);
    control.setAttribute("aria-describedby", descriptions.join(" "));
  }
  control.addEventListener("input", () => {
    if (control.validity.customError) control.setCustomValidity("");
    if (feedback?.isConnected) {
      const descriptions = control.getAttribute("aria-describedby").split(/\s+/)
        .filter((id) => id !== feedback.id);
      if (descriptions.length) control.setAttribute("aria-describedby", descriptions.join(" "));
      else control.removeAttribute("aria-describedby");
      control.removeAttribute("aria-invalid");
      feedback.remove();
      fieldErrors.delete(control.id);
    }
    if (type === "checkbox") item[key] = control.checked;
    else if (type === "number" || type === "offset" || type === "position") {
      item[key] = control.value === "" ? null : Number(control.value);
    } else item[key] = control.value === "" && !required ? null : control.value;
    dirty = true;
    pendingDraft = null;
  });
  return control;
}
function clean(item) {
  const copy = structuredClone(item);
  for (const key of Object.keys(copy)) {
    if (copy[key] === null || copy[key] === "") delete copy[key];
  }
  return copy;
}
class PreviewIssues extends Error {
  constructor(issues) {
    super("Review the form and try saving again.");
    this.issues = issues;
  }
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
  const preview = await callTool(previewName, args, "The preview timed out. Try saving again.");
  if (!preview.valid) throw new PreviewIssues(preview.issues || []);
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
    viewActions.querySelector("[data-export-toggle]")?.focus();
  }
}
function renderResumeExport() {
  const view = document.querySelector("#resume-export").content.cloneNode(true);
  const formats = view.querySelector("fieldset");
  const versionId = resumeVersion.id;
  const trigger = actionButton("Export", "export", () => {
    formats.hidden = !formats.hidden;
    trigger.setAttribute("aria-expanded", String(!formats.hidden));
    if (!formats.hidden) formats.querySelector("button").focus();
  });
  trigger.dataset.exportToggle = "";
  trigger.setAttribute("aria-controls", formats.id);
  trigger.setAttribute("aria-expanded", "false");
  trigger.setAttribute("aria-describedby", "resume-export-note");
  formats.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    formats.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    trigger.focus();
  });
  for (const choice of formats.querySelectorAll("[data-format]")) {
    choice.addEventListener("click", () => exportResume(versionId, choice.dataset.format));
  }
  viewActions.append(trigger);
  resumeExportOptions.append(view);
}
viewFooter.addEventListener("focusout", (event) => {
  if (viewFooter.contains(event.relatedTarget)) return;
  const formats = resumeExportOptions.querySelector("fieldset:not([hidden])");
  if (!formats) return;
  formats.hidden = true;
  viewActions.querySelector("[data-export-toggle]")?.setAttribute("aria-expanded", "false");
});
function syncResumeExport() {
  const trigger = viewActions.querySelector("[data-export-toggle]");
  if (!trigger) return;
  trigger.disabled = busy || !canDownload || dirty || Boolean(resumeConflict);
  if (trigger.disabled) {
    resumeExportOptions.querySelector("fieldset").hidden = true;
    trigger.setAttribute("aria-expanded", "false");
  }
  const note = editor.querySelector("#resume-export-note");
  if (!note) return;
  note.textContent = !canDownload ? "This host does not support file downloads."
    : dirty ? "Save your draft to export it." : "";
  note.hidden = !note.textContent;
}
const fieldIssues = new Map([
  ["source_start does not identify the source quote", ["source_start", "Enter the starting offset of the exact excerpt in the source text."]],
  ["credential cannot specify tenure", ["min_experience_months", "Clear the minimum experience for a credential criterion."]],
  ["credential details require credential kind", ["kind", "Select Credential as the criterion type or clear its credential details."]],
  ["Select a valid criterion kind and priority", ["kind", "Choose a valid criterion type and priority."]],
  ["Experience months must be a positive integer for non-credential criteria", ["min_experience_months", "Enter a positive number of months for a non-credential criterion or clear this field."]],
  ["Select a valid credential kind", ["credential_kind", "Choose an available credential type."]],
  ["Credential details require a credential criterion", ["kind", "Select Credential as the criterion type or clear its credential details."]],
  ["a current position cannot have an end date", ["end_date", "Clear the end date or uncheck Current position."]],
  ["invalid position reference", ["position_id", "Choose an available position or leave it unspecified."]],
  ["The selected position is unavailable", ["position_id", "Choose an available position or leave it unspecified."]],
]);

function saveIssueField(form, message, fromPreview) {
  let scope = form;
  let detail = message.replace(/\.$/, "");
  let item = isNew && group !== "jobs" ? selected.entry : selected;
  const criterion = (fromPreview ? /^Posting 1, criterion (\d+): (.+)$/ : /^Criterion (\d+): (.+)$/).exec(detail);
  if (criterion && group === "jobs") {
    const index = Number(criterion[1]) - 1;
    scope = form.querySelectorAll("[data-criterion]")[index];
    if (!scope) return;
    item = selected.criteria[index];
    detail = criterion[2];
  } else if (fromPreview) {
    if (detail.startsWith(group + " 1: ")) {
      detail = detail.slice(group.length + 4);
    } else if (detail === "Source text is required") {
      detail = "text is required";
    } else return;
  }

  let correction = fieldIssues.get(detail);
  const required = /^(\w+) is required$/.exec(detail);
  const invalidDate = /^invalid (start_date|end_date|issued_on|expires_on)$/.exec(detail);
  const dateOrder = /^(start_date|issued_on) (?:follows|cannot be after) (end_date|expires_on)$/.exec(detail);
  if (required) correction = [required[1]];
  else if (invalidDate) {
    correction = [invalidDate[1], "Enter a valid date using YYYY, YYYY-MM, or YYYY-MM-DD."];
  } else if (dateOrder) {
    correction = dateOrder[2] === "end_date"
      ? ["end_date", "Enter an end date on or after the start date."]
      : ["expires_on", "Enter an expiry date on or after the issue date."];
  } else if (fromPreview && detail === "quote is missing or repeated; provide a precise source_start") {
    const index = selected.text.indexOf(item.source_quote);
    correction = index < 0
      ? ["source_quote", "Copy an exact excerpt from the source text."]
      : ["source_start", "This excerpt appears more than once. Enter its starting offset in the source text."];
  }
  if (!correction) return;

  const [key, hint] = correction;
  const controls = scope.querySelectorAll('[data-field="' + key + '"]');
  if (controls.length !== 1) return;
  const control = controls[0];
  if (hint) return [control.id, hint];
  const label = control.labels?.[0] || control.closest("label");
  return [control.id, (label?.textContent.trim() || labelFor(key)) + " is required."];
}

function toolErrorMessage(error) {
  return (error.message || "").replace(/^Error executing tool [^:]+: /, "");
}
function saveFailureMessage(message) {
  if (message === staleRecordMessage) {
    return "This entry changed since you opened it. Copy your edits before selecting Refresh to load the latest version.";
  }
  if (message === "This record is no longer available in the workspace.") {
    return "This entry is no longer available. Copy your edits before selecting Refresh to reload the list.";
  }
  if (message === "Draft is missing or expired. Create a new preview.") {
    pendingDraft = null;
    return "The draft expired. Select Save to review and save it again.";
  }
  if (message === "The preview timed out. Try saving again.") return message;
  if (/timed out/i.test(message)) {
    return "The save request timed out. Copy your edits, then select Refresh to check whether it saved.";
  }
  if (message === "A date is invalid." || message === "Dates must use YYYY, YYYY-MM, or YYYY-MM-DD.") {
    return "Check the date fields. Use YYYY, YYYY-MM, or YYYY-MM-DD, then try saving again.";
  }
  return (message ? message + " " : "Could not save changes. ") + "Review the form and try saving again.";
}
function collectSaveErrors(form, error) {
  const fromPreview = error instanceof PreviewIssues;
  const issues = fromPreview
    ? error.issues
    : [toolErrorMessage(error)];
  const unmapped = [];
  for (const issue of issues) {
    const correction = saveIssueField(form, issue, fromPreview);
    if (correction) {
      const [id, message] = correction;
      const messages = fieldErrors.get(id) || [];
      if (!messages.includes(message)) messages.push(message);
      fieldErrors.set(id, messages);
    } else unmapped.push(issue);
  }
  if (!fromPreview) saveFeedback = unmapped.map(saveFailureMessage).join("\n");
  else if (unmapped.length) saveFeedback = unmapped.join("\n") + "\nReview the form and try saving again.";
  else if (!issues.length) saveFeedback = error.message;
}
function appendSaveFeedback(container) {
  if (!saveFeedback) return;
  const message = document.createElement("p");
  message.id = "save-feedback";
  message.className = "save-feedback";
  message.tabIndex = -1;
  message.append(isolatedText(saveFeedback));
  container.append(message);
}
function revealField(control) {
  if (control?.closest('[data-job-panel="criteria"]')) setJobSection("criteria");
  for (let details = control?.closest("details"); details; details = details.parentElement.closest("details")) {
    details.open = true;
  }
}
function focusSaveFeedback() {
  const container = entryContainer();
  const firstInvalid = container.querySelector('[aria-invalid="true"]');
  revealField(firstInvalid);
  const target = firstInvalid || container.querySelector("#save-feedback");
  if (target) {
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "center", inline: "nearest" });
  }
}
function narrowPanel() {
  return main.dataset.panel === "narrow";
}
function syncCriterionOptions(options) {
  options.open = !narrowPanel() || expandedCriterionOptions.has(options.parentElement.id) ||
    options.contains(document.activeElement) || Boolean(options.querySelector('[aria-invalid="true"]'));
}
function nextEditorWidth(current) {
  return editorWidths.find((width) => width > current) ?? editorWidths[0];
}
function reportEditorSize() {
  if (!connected) return;
  const size = { height: Math.ceil(main.getBoundingClientRect().height) };
  if (dialog.open) {
    const desired = confirmDiscard ? discardContent.scrollHeight + 36
      : dialogTitle.parentElement.offsetHeight + dialogBody.scrollHeight + 36;
    size.height = Math.max(size.height, Math.min(desired, 680));
  }
  if (selectedWidth !== null && fixedHostWidth === null) {
    size.width = Math.min(selectedWidth, maxHostWidth ?? selectedWidth);
  }
  if (size.height !== reportedSize.height || size.width !== reportedSize.width) {
    reportedSize = size;
    send({ method: "ui/notifications/size-changed", params: size });
  }
}
function syncEditorLayout() {
  const width = main.offsetWidth;
  const panel = width <= 580 ? "narrow" : "wide";
  if (panel !== main.dataset.panel) {
    main.dataset.panel = panel;
    main.querySelectorAll(".criterion-options").forEach(syncCriterionOptions);
  }
  const preset = selectedWidth ?? editorWidths.find((choice) => choice >= width) ?? editorWidths.at(-1);
  widthButton.dataset.width = String(preset);
  const next = nextEditorWidth(selectedWidth ?? width);
  const size = selectedWidth !== null && selectedWidth !== width
    ? `${width} px displayed · ${selectedWidth} px selected` : `${width} px`;
  widthButton.title = `Width · ${size}. Next ${next} px.`;
  const description = `Width ${size}. Next press switches to ${next} px.`;
  if (widthDescription.textContent !== description) widthDescription.textContent = description;
  reportEditorSize();
}
function applyHostDimensions(dimensions) {
  const { width, maxWidth } = dimensions ?? {};
  fixedHostWidth = Number.isFinite(width) && width > 0 ? width : null;
  maxHostWidth = Number.isFinite(maxWidth) && maxWidth > 0 ? maxWidth : null;
  const limit = fixedHostWidth ?? maxHostWidth;
  if (limit === null) main.style.removeProperty("--host-width-limit");
  else main.style.setProperty("--host-width-limit", `${limit}px`);
}
function syncThemeButton() {
  const theme = document.documentElement.dataset.theme ?? (preferredTheme.matches ? "dark" : "light");
  const dark = theme === "dark";
  themeButton.setAttribute("aria-pressed", String(dark));
  themeButton.firstElementChild.textContent = dark ? "☾" : "☼";
  themeButton.title = dark ? "Switch to light theme" : "Switch to dark theme";
}
widthButton.addEventListener("click", () => {
  selectedWidth = nextEditorWidth(selectedWidth ?? main.offsetWidth);
  main.style.setProperty("--editor-width", `${selectedWidth}px`);
  syncEditorLayout();
});
themeButton.addEventListener("click", () => {
  setLocalTheme(themeButton.getAttribute("aria-pressed") === "true" ? "light" : "dark");
  syncThemeButton();
});

function jobCriterionId(criterion) {
  if (!criterionIds.has(criterion)) criterionIds.set(criterion, ++nextCriterionId);
  return "criterion-" + criterionIds.get(criterion);
}
function appendJobCriterionRow(container, fieldset, criterion) {
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  const labels = document.createElement("span");
  const content = isolatedText("");
  const priority = document.createElement("span");
  const updateSummary = () => {
    content.textContent = criterion.content?.trim() || "New criterion";
    priority.textContent = labelFor(criterion.priority ?? "unspecified");
  };
  updateSummary();
  details.className = "job-criterion";
  labels.className = "job-criterion-summary";
  priority.className = "job-priority";
  labels.append(content, priority);
  summary.append(labels);
  details.open = expandedJobCriteria.has(fieldset.id);
  details.append(summary, fieldset);
  details.addEventListener("toggle", () => {
    if (!details.isConnected) return;
    if (details.open) expandedJobCriteria.add(fieldset.id);
    else expandedJobCriteria.delete(fieldset.id);
  });
  fieldset.addEventListener("input", updateSummary);
  container.append(details);
}
function appendJobCriteria(body, { collapsed = false, readOnly = false } = {}) {
  for (const [index, criterion] of (selected.criteria || []).entries()) {
    const fieldset = document.createElement("fieldset"),
      legend = document.createElement("legend");
    fieldset.id = jobCriterionId(criterion);
    fieldset.dataset.criterion = "";
    fieldset.disabled = readOnly || busy;
    legend.textContent = `Criterion ${index + 1}`;
    fieldset.append(legend);
    const options = document.createElement("details");
    options.className = "criterion-options";
    const summary = document.createElement("summary");
    summary.textContent = "Additional criterion details";
    options.append(summary);
    for (const field of fields.criterion) {
      addField(field[3] ? fieldset : options, criterion, field, fieldset.id);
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
      addField(options, criterion, [
        "source_start",
        "Source offset for repeated excerpts",
        "offset",
      ], fieldset.id);
    }
    fieldset.append(options);
    syncCriterionOptions(options);
    options.addEventListener("toggle", () => {
      if (!narrowPanel() || !options.isConnected) return;
      if (options.open) expandedCriterionOptions.add(fieldset.id);
      else expandedCriterionOptions.delete(fieldset.id);
    });
    if (readOnly) {
      appendJobCriterionRow(body, fieldset, criterion);
      continue;
    }
    const remove = viewButton("Remove criterion", () => {
      selected.criteria.splice(index, 1);
      expandedCriterionOptions.delete(fieldset.id);
      expandedJobCriteria.delete(fieldset.id);
      for (const field of fieldset.querySelectorAll('[aria-invalid="true"]')) fieldErrors.delete(field.id);
      dirty = true;
      pendingDraft = null;
      if (modalKind === "new-job") renderDialog();
      else renderEditor();
      focusCriterion(index);
    });
    fieldset.append(remove);
    if (collapsed) appendJobCriterionRow(body, fieldset, criterion);
    else body.append(fieldset);
  }
  if (readOnly) return;
  const add = viewButton("Add criterion", () => {
    const criterion = newCriterion();
    if (!isNew) criterion.priority = "unspecified";
    selected.criteria.push(criterion);
    if (collapsed) expandedJobCriteria.add(jobCriterionId(criterion));
    dirty = true;
    pendingDraft = null;
    if (modalKind === "new-job") renderDialog();
    else renderEditor();
    focusCriterion(selected.criteria.length - 1, true);
  });
  add.dataset.addCriterion = "";
  body.append(add);
}
function renderRecordNavigation() {
  const job = isSavedJob();
  const key = job ? jobSection : resumeSection;
  const sections = job ? jobSections : { "": "Overview",
    ...(resumeVersion?.composition ? { contact: "Contact info" } : {}), ...resumeSections };
  const change = job ? setJobSection : changeResumeSection;
  recordNavigation.setAttribute("aria-label", job ? "Job sections" : "Résumé sections");
  for (const [value, title] of Object.entries(sections)) {
    const button = viewButton(title, () => change(value, true));
    button.dataset.recordSection = value;
    button.setAttribute("aria-current", String(value === key));
    recordNavigation.append(button);
  }
}
function setJobSection(key, moveFocus = false) {
  jobSection = key;
  for (const panel of editor.querySelectorAll("[data-job-panel]")) {
    panel.hidden = panel.dataset.jobPanel !== key;
  }
  for (const button of recordNavigation.querySelectorAll("[data-record-section]")) {
    button.setAttribute("aria-current", String(button.dataset.recordSection === key));
  }
  if (moveFocus) editor.querySelector('[data-job-panel]:not([hidden]) h2')?.focus();
}
async function showJobVersion(versionId) {
  if (busy || !await canLeave()) return;
  busy = true;
  jobVersionError = null;
  render();
  setStatus("Loading posting version…");
  try {
    const { item } = await callTool("get_job_version", { job_version_id: versionId },
      "Loading this posting version timed out. Try again.");
    const previousSection = jobSection;
    selectEntry(item, { opener: entryOpener("jobs", item) });
    jobSection = previousSection;
  } catch (error) {
    jobVersionError = { id: versionId, message: toolErrorMessage(error) };
  } finally {
    busy = false;
    setStatus("");
    render();
    (dialogBody.querySelector("[data-job-version-retry]") || dialogBody.querySelector("#job-version"))?.focus();
  }
}
function acceptSavedJob(item) {
  selected = structuredClone(item);
  data.jobs = [item, ...data.jobs.filter((job) => job.job_posting_id !== item.job_posting_id)]
    .sort((left, right) => right.id - left.id);
  jobVersionError = null;
  expandedJobCriteria.clear();
}
function jobPanel(key) {
  const panel = document.createElement("section");
  panel.dataset.jobPanel = key;
  panel.hidden = jobSection !== key;
  panel.append(viewHeading(jobSections[key]));
  return panel;
}
function renderJobSettings() {
  const job = selected;
  const historical = isHistoricalJob(job);
  const settings = document.createElement("form");
  settings.id = "job-settings";
  settings.className = "settings-fields";
  const version = document.createElement("select");
  version.id = "job-version";
  version.disabled = busy;
  const versions = job.versions || [{ id: job.id, version_no: job.version_no ?? 1 }];
  for (const [index, revision] of versions.entries()) {
    const option = new Option(`${revision.version_no}${index ? "" : " (latest)"}`, String(revision.id));
    option.dir = "ltr";
    version.add(option);
  }
  version.value = String(job.id);
  version.addEventListener("change", () => {
    const requested = Number(version.value);
    version.value = String(job.id);
    if (requested !== job.id) showJobVersion(requested);
  });
  const versionLabel = document.createElement("label");
  versionLabel.append("Versions", version);
  settings.append(versionLabel);
  for (const field of fields.job) {
    const control = addField(settings, job, field);
    control.readOnly = historical;
    control.disabled = busy;
  }
  if (historical) settings.append(formNote("Historical version. Select the latest version to edit."));
  if (jobVersionError) {
    const error = formNote(jobVersionError.message || "Could not load the posting version.");
    error.classList.add("error");
    error.setAttribute("role", "alert");
    const retry = viewButton("Try loading version again", () => showJobVersion(jobVersionError.id));
    retry.dataset.jobVersionRetry = "";
    settings.append(error, retry);
  }
  addDialogActions(settings);
  dialogFields.append(settings);
}
function renderSavedJob() {
  const job = selected;
  const historical = isHistoricalJob(job);
  const form = document.createElement("form");
  form.id = "entry-form";
  const overview = jobPanel("overview");
  if (historical) overview.append(formNote(`Posting version ${job.version_no} · Read only`));
  form.append(overview);

  const create = viewButton("Create targeted résumé", () => {
    if (!dirty && !jobStale) startResume(job, create);
  });
  create.setAttribute("aria-haspopup", "dialog");
  create.dataset.dialogTrigger = "create-targeted";
  create.dataset.createTargeted = "";
  const draftHint = formNote("Save or discard your posting edits before continuing with a résumé.");
  draftHint.id = "job-target-draft-hint";
  overview.append(create);

  const criteria = jobPanel("criteria");
  const source = jobPanel("source");
  form.append(criteria, source);
  appendJobCriteria(criteria, { collapsed: true, readOnly: historical });

  if (job.source_url) {
    const url = formNote("");
    url.append("Source URL ", isolatedText(job.source_url, "ltr"));
    source.append(url);
  }
  const text = document.createElement("p");
  text.className = "job-source";
  text.dir = "auto";
  text.textContent = job.source_text || "No original posting text was saved.";
  source.append(text);

  const link = postingLink(job);
  if (link) {
    source.append(viewButton("Open posting link", () => openPostingLink(link)));
    const fallback = document.createElement("label");
    const url = document.createElement("input");
    url.value = link;
    url.readOnly = true;
    url.dir = "ltr";
    fallback.dataset.postingLinkFallback = "";
    fallback.hidden = true;
    fallback.append("Copy the posting link to open it.", url);
    source.append(fallback);
  }
  form.append(draftHint);
  const actions = historical ? null : saveWorkspaceForm(form, "job", job, acceptSavedJob, "Save new version");
  if (jobStale) {
    const reload = viewButton("Reload latest", () => refreshWorkspace(true));
    reload.dataset.reloadJob = "";
    form.append(reload);
  }
  const apply = viewActions.querySelector("[data-apply-job]");
  const syncDraft = () => {
    create.disabled = apply.disabled = !ready || busy || dirty || jobStale;
    draftHint.hidden = !dirty;
    for (const button of [create, apply]) {
      if (dirty) button.setAttribute("aria-describedby", draftHint.id);
      else button.removeAttribute("aria-describedby");
    }
    if (actions) actions.hidden = !dirty;
  };
  syncDraft();
  form.addEventListener("input", syncDraft);
  form.addEventListener("invalid", (event) => {
    if (event.target === form.querySelector(":is(input, select, textarea):invalid")) revealField(event.target);
  }, true);
  editor.append(form);
}
function renderEditor() {
  editor.replaceChildren();
  recordHeader.replaceChildren();
  recordNavigation.replaceChildren();
  const record = isRecordDetail();
  recordHeader.hidden = !record;
  recordNavigation.hidden = !record;
  const hasDetail = record || (workspaceSection() === "me" && Boolean(selected));
  layout.dataset.view = record ? "record" : hasDetail ? "me-detail" : "list";
  main.dataset.view = layout.dataset.view;
  list.hidden = record;
  editor.hidden = !hasDetail && (!saveFeedback || modalKind === "new-job");
  if (record) {
    const heading = viewHeading(isolatedText(titleFor(selected)));
    recordHeader.append(heading);
    if (isSavedJob() && selected.organization) {
      const organization = formNote("");
      organization.append(isolatedText(selected.organization));
      recordHeader.append(organization);
    }
    renderRecordNavigation();
    if (isSavedJob()) renderSavedJob();
    else renderResume();
  } else if (group === "about" && selected) renderContact();
  else if (group === "bullets" && selected) renderBulletReview();
  else if (hasDetail) renderEntryForm(editor);
  else if (modalKind !== "new-job") appendSaveFeedback(editor);
}
function renderEntryForm(container) {
  const form = document.createElement("form"),
    heading = document.createElement("h2");
  form.id = "entry-form";
  heading.tabIndex = -1;
  const importDetails = jobImportDetails[jobImport];
  heading.textContent = importDetails?.heading || ((isNew ? "Add " : "Edit ") + groups[group].kind);
  heading.hidden = container === dialogFields;
  const body = document.createElement("div");
  body.className = "entry-fields";
  form.append(heading, body);
  if (importDetails) {
    const guidance = document.createElement("p");
    guidance.className = "import-guidance";
    guidance.append(isolatedText(importDetails.guidance, "ltr"));
    body.append(guidance);
  }
  form.addEventListener("invalid", (event) => revealField(event.target), true);
  const item = isNew && group !== "jobs" ? selected.entry : selected;
  if (isNew) {
    if (group !== "jobs") {
      addField(body, selected, ["source_kind", "Source type", "select", true, [
        "notes",
        "resume",
      ]]);
    }
    addField(body, selected, [
      "text",
      group === "jobs" ? "Original posting text" : "Source text",
      "textarea",
      true,
    ]);
  }
  for (const field of fields[groups[group].kind]) addField(body, item, field);
  if (isNew && group === "jobs") {
    addField(body, item, ["source_url", "Source URL"]);
  }
  if (isNew && group !== "jobs") {
    addField(body, item, [
      "source_quote",
      "Exact excerpt from the source text",
      "textarea",
      true,
    ]);
  }
  if (isNew && group !== "jobs") {
    addField(body, item, [
      "source_start",
      "Source offset for repeated excerpts",
      "offset",
    ]);
  }
  if (group === "jobs") {
    appendJobCriteria(body);
  }
  const actions = document.createElement("div");
  actions.className = "actions save-actions";
  const save = document.createElement("button");
  save.type = "submit";
  save.className = "primary";
  save.textContent = group === "jobs" ? "Save job posting" : isNew ? "Save entry" : "Save changes";
  save.disabled = !ready || busy;
  if (container === dialogFields) {
    actions.classList.add("dialog-actions");
    actions.append(viewButton("Cancel", dismissDialog));
  }
  actions.append(save);
  appendSaveFeedback(form);
  form.append(actions);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!ready || busy || !form.reportValidity()) return;
    fieldErrors.clear();
    saveFeedback = "";
    if (group === "jobs" && !selected.criteria.length) {
      saveFeedback = "Add at least one criterion before saving.";
      render();
      focusSaveFeedback();
      return;
    }
    const submitted = selected;
    const opener = detailOpener;
    const restoreSaveFocus = document.activeElement === save;
    let showFeedback = false;
    busy = true;
    if (container === dialogFields) dialogClose.disabled = true;
    save.setAttribute("aria-disabled", "true");
    setStatus("Saving…");
    renderPendingImport();
    renderTabs();
    renderList();
    form.querySelectorAll('input,textarea,select,button[type="button"]').forEach((control) =>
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
      const savedJob = wasNew && group === "jobs" ? result.postings?.[0] : null;
      selectEntry(wasNew ? null : structuredClone(result.item), { opener });
      if (savedJob) modalKind = "";
      let listError = false;
      try {
        data = await callTool("get_editor_data", {});
      } catch {
        listError = true;
      }
      if (savedJob) {
        let item = data.jobs.find((job) => job.id === savedJob.job_version_id);
        if (!item) {
          try {
            ({ item } = await callTool("get_job_version", { job_version_id: savedJob.job_version_id }));
            data.jobs = [item, ...data.jobs.filter((job) => job.job_posting_id !== item.job_posting_id)];
          } catch {
            listError = true;
          }
        }
        if (item) {
          homeOpener = entryOpener("jobs", item);
          selectEntry(structuredClone(item), { opener: homeOpener });
        }
      }
      const indexing = result.indexing || savedJob?.indexing;
      setStatus(
        (indexing
          ? `Saved. Indexing: ${indexing.ready || 0} ready, ${
            indexing.pending || 0
          } pending, ${indexing.failed || 0} failed.`
          : "Saved.") +
          (result.indexing_warning ? " " + result.indexing_warning : "") +
          (listError ? " Select Refresh to load the latest entries." : ""),
      );
    } catch (error) {
      if (selected === submitted) {
        collectSaveErrors(form, error);
        setStatus("");
        showFeedback = true;
      }
    } finally {
      busy = false;
      render();
      if (showFeedback) focusSaveFeedback();
      else if (container === dialogFields && isSavedJob()) recordHeader.querySelector("h2")?.focus();
      else if (restoreSaveFocus && document.activeElement === document.body && document.hasFocus()) {
        if (selected) editor.querySelector('#entry-form button[type="submit"]')?.focus();
        else focusListOpener(opener);
      }
    }
  });
  container.append(form);
}
function render() {
  renderPendingImport();
  renderTabs();
  renderSectionActions();
  renderList();
  renderEditor();
  renderDialog();
  syncResumeExport();
}
async function load(focusHome = false) {
  try {
    data = await callTool("get_editor_data", {});
    ready = true;
    if (jobImport !== "assistant") setStatus("");
    render();
    if (jobImport === "assistant") dialogTitle.focus();
    else if (focusHome) tabs.querySelector('[aria-current="true"]')?.focus();
  } catch (error) {
    setStatus(error.message || "Could not load saved entries.", true);
    render();
  }
}
function connectEditor(result, reuseConnection) {
  connected = true;
  canDownload = Boolean(result.hostCapabilities?.downloadFile);
  applyHostDimensions(result.hostContext?.containerDimensions);
  if (!reuseConnection) send({ method: "ui/notifications/initialized", params: {} });
  syncEditorLayout();
  load(reuseConnection);
}
function startEditor(result) {
  window.addEventListener("beforeunload", (event) => {
    if (dirty) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  preferredTheme.addEventListener("change", syncThemeButton);
  new MutationObserver(syncThemeButton).observe(document.documentElement, {
    attributeFilter: ["data-theme"],
  });
  new ResizeObserver(syncEditorLayout).observe(main);
  syncThemeButton();
  syncEditorLayout();
  render();
  if (window.parent === window) {
    setStatus("Open the editor in an MCP Apps host.");
    return;
  }

  const initializationTimer = result ? null : setTimeout(() => {
    if (!ready) setStatus("The host did not respond. Reopen the editor to try again.", true);
  }, 20000);
  window.addEventListener("message", (event) => {
    if (event.source !== window.parent || event.data?.jsonrpc !== "2.0") return;
    const message = event.data;
    if (message.id === 1 && message.error) {
      clearTimeout(initializationTimer);
      setStatus(message.error.message || "The host could not open the editor.", true);
    } else if (message.id === 1 && message.result && !connected) {
      clearTimeout(initializationTimer);
      connectEditor(message.result, false);
    } else if (message.method === "ui/notifications/host-context-changed" &&
        Object.hasOwn(message.params ?? {}, "containerDimensions")) {
      applyHostDimensions(message.params.containerDimensions);
      syncEditorLayout();
    } else if (message.method === "ui/notifications/tool-result") {
      const result = message.params?.structuredContent;
      if (result?.imported_job) {
        if (busy || ((dirty || modalKind) && !matchesImportRequest(result))) {
          pendingImports.push(result);
          renderPendingImport();
        } else showImportedJob(result);
      }
    } else if (requests.has(message.id)) {
      const pending = requests.get(message.id);
      requests.delete(message.id);
      clearTimeout(pending.timer);
      if (message.error) {
        pending.reject(new Error(message.error.message || "The request failed."));
      } else pending.resolve(message.result);
    }
  });
  if (result) {
    setStatus("Loading workspace…");
    connectEditor(result, true);
  } else {
    send({
      id: 1,
      method: "ui/initialize",
      params: {
        appInfo: { name: `${brandName} editor`, version: "0.1.0" },
        appCapabilities: {},
        protocolVersion: "2026-01-26",
      },
    });
  }
}
if (!main.closest("#workspace-shell")) startEditor();
