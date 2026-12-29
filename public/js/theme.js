const brandName = getComputedStyle(document.documentElement).getPropertyValue('--brand-name').trim();

document.title = `${brandName} · ${document.title}`;
for (const label of document.querySelectorAll('[data-brand]')) {
  label.textContent = brandName;
}

window.addEventListener('message', event => {
  if (event.source !== window.parent || event.data?.jsonrpc !== '2.0') return;

  const message = event.data;
  let theme;
  if (message.id === 1) {
    theme = message.result?.hostContext?.theme;
  } else if (message.method === 'ui/notifications/host-context-changed') {
    theme = message.params?.theme;
  }
  if (theme === 'light' || theme === 'dark') {
    document.documentElement.dataset.theme = theme;
  }
});
