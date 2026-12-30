const reportStatus = document.querySelector('#report-status');
const report = document.querySelector('#report');
const rankings = document.querySelector('#rankings');
const template = document.querySelector('#candidate-template');

function showResult(result) {
  if (result?.isError) {
    const error = result.content?.find(block => block.type === 'text');
    reportStatus.textContent = error?.text || 'The local report could not be generated.';
    reportStatus.hidden = false;
    report.hidden = true;
    return;
  }

  const data = result?.structuredContent;
  if (data?.fictional !== true || !Array.isArray(data.candidates)) return;

  document.querySelector('#job-title bdi').textContent = data.job_title;
  document.querySelector('#criterion').textContent = data.criterion;
  rankings.replaceChildren(...data.candidates.map((candidate, rank) => {
    const row = template.content.cloneNode(true);
    row.querySelector('details').open = rank === 0;
    row.querySelector('strong').textContent = candidate.name;
    row.querySelector('.distance').textContent = `Distance ${candidate.distance.toFixed(4)}`;
    row.querySelector('.evidence').textContent = candidate.evidence;
    return row;
  }));
  reportStatus.hidden = true;
  report.hidden = false;
}

if (window.parent === window) {
  reportStatus.textContent = `Open this report by calling the ${brandName} tool in an MCP Apps host.`;
}
startReportView("match report", showResult);
