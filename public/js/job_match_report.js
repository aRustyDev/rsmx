const message = document.querySelector('#message');
const report = document.querySelector('#report');
const title = document.querySelector('#title bdi');

const outcomeLabels = new Map([
  ['supported', 'Supported'],
  ['partial', 'Partial'],
  ['no_evidence', 'No evidence'],
  ['unknown', 'Unknown'],
  ['conflict', 'Conflict'],
]);
const priorityLabels = new Map([
  ['required', 'Required'],
  ['preferred', 'Preferred'],
  ['unspecified', 'Priority unspecified'],
]);

function excerptText(primary, fallback) {
  return [primary, fallback].find(value => typeof value === 'string' && value.trim());
}

function appendEvidenceGroup(body, label, excerpts, emptyText) {
  const displayable = excerpts.filter(Boolean);
  if (!displayable.length && !emptyText) return;

  const group = document.createElement('div');
  group.className = 'evidence-group';
  const heading = document.createElement('h2');
  heading.textContent = label;
  group.append(heading);
  if (displayable.length) {
    const list = document.createElement('ul');
    for (const excerpt of displayable) {
      const entry = document.createElement('li');
      const text = document.createElement('bdi');
      text.textContent = excerpt;
      entry.append(text);
      list.append(entry);
    }
    group.append(list);
  } else {
    const empty = document.createElement('p');
    empty.textContent = emptyText;
    group.append(empty);
  }
  body.append(group);
}

const numberFormat = new Intl.NumberFormat();
const listFormat = new Intl.ListFormat('en');
function indexingStatus(data) {
  const recovery = typeof data.message === 'string' && data.message.trim();
  const text = recovery || (data.failed > 0
    ? 'Some embeddings failed. Check that Ollama and the configured model are available, then retry.'
    : 'Indexing is pending. Retry this match when indexing completes.');
  const counts = [];
  for (const [count, singular, plural] of [
    [data.pending_criteria, 'criterion pending', 'criteria pending'],
    [data.pending_experiences, 'experience entry pending', 'experience entries pending'],
    [data.failed, 'failed embedding', 'failed embeddings'],
  ]) {
    if (Number.isInteger(count) && count >= 0) {
      counts.push(numberFormat.format(count) + ' ' + (count === 1 ? singular : plural));
    }
  }
  return counts.length ? text + '\n' + listFormat.format(counts) + '.' : text;
}

function setReportStatus(text, ready = false) {
  message.toggleAttribute('data-ready', ready);
  message.firstElementChild.textContent = text;
}

function render(result) {
  const data = result?.structuredContent;
  const pending = !result?.isError && data?.status === 'indexing_pending';
  const complete = !result?.isError && data?.status === 'completed' &&
    data.match_run_id != null && typeof data.as_of_date === 'string' && Array.isArray(data.criteria);
  if (!complete) {
    report.hidden = true;
    title.textContent = 'Fit report';
    setReportStatus(pending
      ? indexingStatus(data)
      : 'The fit report could not be loaded. In chat, retry the match or reopen the saved report.');
    return;
  }
  title.textContent = data.job_title || 'Fit report';
  document.querySelector('#metadata bdi').textContent = `Run ${data.match_run_id} · ${data.as_of_date}`;
  const container = document.querySelector('#criteria');
  container.replaceChildren();
  const counts = new Map();
  for (const item of data.criteria) {
    const outcome = outcomeLabels.get(item.status) ?? outcomeLabels.get('unknown');
    counts.set(outcome, (counts.get(outcome) ?? 0) + 1);

    const details = document.createElement('details');
    details.className = 'criterion';
    const summary = document.createElement('summary');
    const summaryContent = document.createElement('span');
    summaryContent.className = 'criterion-summary';
    const criterion = document.createElement('span');
    criterion.dir = 'auto';
    criterion.textContent = item.content || item.criterion || '';
    const meta = document.createElement('span');
    meta.className = 'criterion-meta';
    const status = document.createElement('span');
    status.textContent = outcome;
    const priority = document.createElement('span');
    priority.className = 'criterion-priority';
    priority.textContent = priorityLabels.get(item.priority) ?? priorityLabels.get('unspecified');
    meta.append(status, priority);
    summaryContent.append(criterion, meta);
    summary.append(summaryContent);
    details.append(summary);

    const body = document.createElement('div');
    body.className = 'criterion-body';
    if (item.explanation) {
      const explanation = document.createElement('p');
      explanation.dir = 'auto';
      explanation.textContent = item.explanation;
      body.append(explanation);
    }
    const evidence = (item.evidence ?? []).map(entry => excerptText(entry?.excerpt, entry?.evidence_excerpt));
    appendEvidenceGroup(body, 'Confirmed evidence', evidence, 'No confirmed evidence');
    const candidates = (item.candidates ?? []).map(entry => excerptText(entry?.content, entry?.excerpt));
    appendEvidenceGroup(body, 'Suggested experience', candidates);
    details.append(body);
    container.append(details);
  }

  const outcomeCounts = document.querySelector('#outcome-counts');
  outcomeCounts.replaceChildren();
  for (const label of outcomeLabels.values()) {
    const count = counts.get(label);
    if (!count) continue;
    const entry = document.createElement('li');
    entry.textContent = `${count} ${label}`;
    outcomeCounts.append(entry);
  }
  outcomeCounts.hidden = counts.size === 0;
  if (outcomeCounts.hidden) {
    const empty = document.createElement('p');
    empty.textContent = 'No criteria in this report';
    container.append(empty);
  }

  report.hidden = false;
  setReportStatus('Fit report ready.', true);
}
startReportView("fit report", render);
