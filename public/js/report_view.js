function startReportView(name, renderReport) {
  const reportView = document.querySelector("main");
  const home = reportView.querySelector("[data-home]");
  const workspace = document.querySelector("#workspace-shell");
  if (window.parent === window) return;

  const reportListeners = new AbortController();
  let connection;
  const post = (message) => window.parent.postMessage({ jsonrpc: "2.0", ...message }, "*");
  const sizeObserver = new ResizeObserver(() => {
    post({
      method: "ui/notifications/size-changed",
      params: { height: Math.ceil(reportView.getBoundingClientRect().height) },
    });
  });

  if (workspace) home.addEventListener("click", () => {
    if (!connection) return;
    reportListeners.abort();
    sizeObserver.disconnect();
    reportView.remove();
    document.querySelector("#report-styles")?.remove();
    document.querySelector("#workspace-styles").media = "all";
    workspace.hidden = false;
    document.title = `${brandName} · Editor`;
    startEditor(connection);
  }, { signal: reportListeners.signal });

  window.addEventListener("message", (event) => {
    if (event.source !== window.parent || event.data?.jsonrpc !== "2.0") return;
    const message = event.data;
    if (message.id === 1 && message.result && !connection) {
      connection = message.result;
      home.disabled = !workspace;
      post({ method: "ui/notifications/initialized", params: {} });
      sizeObserver.observe(reportView);
    } else if (message.method === "ui/notifications/host-context-changed" && connection) {
      connection.hostContext = { ...connection.hostContext, ...message.params };
    } else if (message.method === "ui/notifications/tool-result") {
      renderReport(message.params);
    }
  }, { signal: reportListeners.signal });

  post({
    id: 1,
    method: "ui/initialize",
    params: {
      appInfo: { name: `${brandName} ${name}`, version: "0.1.0" },
      appCapabilities: {},
      protocolVersion: "2026-01-26",
    },
  });
}
