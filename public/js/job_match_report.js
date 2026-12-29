const message = document.querySelector('#message');
const report = document.querySelector('#report');
function render(result) {
  const data = result?.structuredContent;
  if (result?.isError || !data || data.status === 'indexing_pending') {
    message.textContent = result?.content?.find(item => item.type === 'text')?.text || 'The report is not ready.';
    message.hidden = false;
    report.hidden = true;
    return;
  }
  document.querySelector('#title').textContent = data.job_title || 'Fit report';
  document.querySelector('#metadata').textContent = `Run ${data.match_run_id} · ${data.as_of_date}`;
  const container = document.querySelector('#criteria');
  container.replaceChildren();
  for (const item of data.criteria || []) {
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = item.content || item.criterion || '';
    details.append(summary);
    const status = document.createElement('p');
    status.className = 'status';
    status.textContent = (item.status || 'unknown').replaceAll('_', ' ');
    details.append(status);
    if (item.explanation) {
      const explanation = document.createElement('p');
      explanation.textContent = item.explanation;
      details.append(explanation);
    }
    const list = document.createElement('ul');
    for (const evidence of item.evidence || []) {
      const row = document.createElement('li');
      row.textContent = evidence.excerpt || evidence.evidence_excerpt || '';
      list.append(row);
    }
    for (const candidate of item.candidates || []) {
      const row = document.createElement('li');
      row.textContent = candidate.content || candidate.excerpt || '';
      list.append(row);
    }
    details.append(list);
    container.append(details);
  }
  message.hidden = true;
  report.hidden = false;
}
const send = value => window.parent.postMessage({ jsonrpc: '2.0', ...value }, '*');
if (window.parent !== window) {
  window.addEventListener('message', event => {
    if (event.source !== window.parent || event.data?.jsonrpc !== '2.0') return;
    if (event.data.id === 1 && event.data.result) {
      send({ method: 'ui/notifications/initialized', params: {} });
      new ResizeObserver(() => send({ method: 'ui/notifications/size-changed', params: { height: Math.ceil(document.querySelector('main').getBoundingClientRect().height) } })).observe(document.querySelector('main'));
    } else if (event.data.method === 'ui/notifications/tool-result') render(event.data.params);
  });
  send({ id: 1, method: 'ui/initialize', params: { appInfo: { name: `${brandName} fit report`, version: '0.1.0' }, appCapabilities: {}, protocolVersion: '2026-01-26' } });
}
