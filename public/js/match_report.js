const status = document.querySelector('#status');
const report = document.querySelector('#report');
const rankings = document.querySelector('#rankings');
const template = document.querySelector('#candidate-template');

function showResult(result) {
  if (result?.isError) {
    const error = result.content?.find(block => block.type === 'text');
    status.textContent = error?.text || 'The local report could not be generated.';
    status.hidden = false;
    report.hidden = true;
    return;
  }

  const data = result?.structuredContent;
  if (data?.fictional !== true || !Array.isArray(data.candidates)) return;

  document.querySelector('#job-title').textContent = data.job_title;
  document.querySelector('#criterion').textContent = data.criterion;
  rankings.replaceChildren(...data.candidates.map((candidate, rank) => {
    const row = template.content.cloneNode(true);
    row.querySelector('details').open = rank === 0;
    row.querySelector('strong').textContent = candidate.name;
    row.querySelector('.distance').textContent = `Distance ${candidate.distance.toFixed(4)}`;
    row.querySelector('.evidence').textContent = candidate.evidence;
    return row;
  }));
  status.hidden = true;
  report.hidden = false;
}

function send(message) {
  window.parent.postMessage({ jsonrpc: '2.0', ...message }, '*');
}

if (window.parent === window) {
  status.textContent = `Open this report by calling the ${brandName} tool in an MCP Apps host.`;
} else {
  window.addEventListener('message', event => {
    if (event.source !== window.parent || event.data?.jsonrpc !== '2.0') return;
    const message = event.data;
    if (message.id === 1 && message.result) {
      send({ method: 'ui/notifications/initialized', params: {} });
      new ResizeObserver(() => {
        const height = Math.ceil(document.querySelector('main').getBoundingClientRect().height);
        send({ method: 'ui/notifications/size-changed', params: { height } });
      }).observe(document.querySelector('main'));
    } else if (message.method === 'ui/notifications/tool-result') {
      showResult(message.params);
    }
  });

  send({
    id: 1,
    method: 'ui/initialize',
    params: {
      appInfo: { name: `${brandName} match report`, version: '0.1.0' },
      appCapabilities: {},
      protocolVersion: '2026-01-26',
    },
  });
}
