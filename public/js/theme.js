const brandName = getComputedStyle(document.documentElement).getPropertyValue('--brand-name').trim();

document.title = `${brandName} · ${document.title}`;
for (const label of document.querySelectorAll('[data-brand]')) {
  label.textContent = brandName;
}

// Unicode CLDR 48 scriptMetadata.json, scripts with rtl: YES.
const rtlScripts = new Set([
  'Adlm', 'Arab', 'Armi', 'Avst', 'Chrs', 'Cprt', 'Elym', 'Gara', 'Hatr', 'Hebr',
  'Hung', 'Khar', 'Lydi', 'Mand', 'Mani', 'Mend', 'Merc', 'Mero', 'Narb', 'Nbat',
  'Nkoo', 'Orkh', 'Ougr', 'Palm', 'Phli', 'Phlp', 'Phnx', 'Prti', 'Rohg', 'Samr',
  'Sarb', 'Sidt', 'Sogd', 'Sogo', 'Syrc', 'Thaa', 'Yezi',
]);

let hostLocale;
function parseLocale(tag) {
  if (typeof tag !== 'string' || !tag || typeof Intl.Locale !== 'function') return;
  try {
    return new Intl.Locale(tag);
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
  }
}
function preferredLocale() {
  for (const tag of [...(navigator.languages ?? []), navigator.language]) {
    const locale = parseLocale(tag);
    if (locale) return locale;
  }
}
function syncDirection() {
  const locale = hostLocale ?? preferredLocale();
  const info = locale?.getTextInfo?.() ?? locale?.textInfo;
  let direction = info?.direction;
  if (direction !== 'rtl' && direction !== 'ltr') {
    direction = rtlScripts.has(locale?.maximize().script) ? 'rtl' : 'ltr';
  }
  if (document.documentElement.dir !== direction) document.documentElement.dir = direction;
}
window.addEventListener('languagechange', () => {
  if (!hostLocale) syncDirection();
});
syncDirection();

let localTheme = null;
function setLocalTheme(theme) {
  localTheme = theme;
  document.documentElement.dataset.theme = theme;
}

window.addEventListener('message', event => {
  if (event.source !== window.parent || event.data?.jsonrpc !== '2.0') return;

  const message = event.data;
  const context = message.id === 1 ? message.result?.hostContext
    : message.method === 'ui/notifications/host-context-changed' ? message.params : undefined;
  if (!context) return;

  const locale = parseLocale(context.locale);
  if (locale) {
    hostLocale = locale;
    syncDirection();
  }
  const { theme } = context;
  if (!localTheme && (theme === 'light' || theme === 'dark')) {
    document.documentElement.dataset.theme = theme;
  }
});
