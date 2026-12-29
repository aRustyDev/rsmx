const status = document.querySelector('#status');
const report = document.querySelector('#report');
const rankings = document.querySelector('#rankings');
const template = document.querySelector('#experience-row');

function showResult(result) {
  const data = result?.structuredContent;
  if (result?.isError || data?.fictional !== true || !Array.isArray(data.experiences)) {
    const error = result?.content?.find(block => block.type === 'text');
    status.textContent = error?.text || 'The local experience report could not be generated.';
    status.hidden = false;
    report.hidden = true;
    return;
  }

  document.querySelector('#job-title').textContent = data.job_title;
  document.querySelector('#criterion').textContent = data.criterion;
  document.querySelector('#profile').textContent = `EmbeddingGemma 2 · ${data.dimensions} dimensions`;
  rankings.replaceChildren(...data.experiences.map(experience => {
    const row = template.content.cloneNode(true);
    row.querySelector('.entry').textContent = experience.content;
    const distance = row.querySelector('.distance');
    distance.value = experience.distance;
    distance.textContent = experience.distance.toFixed(6);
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
      appInfo: { name: `${brandName} experience report`, version: '0.1.0' },
      appCapabilities: {},
      protocolVersion: '2026-01-26',
    },
  });
}
