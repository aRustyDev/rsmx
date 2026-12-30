const reportStatus = document.querySelector('#report-status');
const report = document.querySelector('#report');
const rankings = document.querySelector('#rankings');
const template = document.querySelector('#experience-row');

function showResult(result) {
  const data = result?.structuredContent;
  if (result?.isError || data?.fictional !== true || !Array.isArray(data.experiences)) {
    const error = result?.content?.find(block => block.type === 'text');
    reportStatus.textContent = error?.text || 'The local experience report could not be generated.';
    reportStatus.hidden = false;
    report.hidden = true;
    return;
  }

  document.querySelector('#job-title').textContent = data.job_title;
  document.querySelector('#criterion').textContent = data.criterion;
  document.querySelector('#profile bdi').textContent = `EmbeddingGemma 2 · ${data.dimensions} dimensions`;
  rankings.replaceChildren(...data.experiences.map(experience => {
    const row = template.content.cloneNode(true);
    row.querySelector('.entry').textContent = experience.content;
    const distance = row.querySelector('.distance');
    distance.value = experience.distance;
    distance.firstElementChild.textContent = experience.distance.toFixed(6);
    return row;
  }));
  reportStatus.hidden = true;
  report.hidden = false;
}

if (window.parent === window) {
  reportStatus.textContent = `Open this report by calling the ${brandName} tool in an MCP Apps host.`;
}
startReportView("experience report", showResult);
