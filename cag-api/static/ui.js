(() => {
  const themeStorageKey = 'cag-theme';
  const localeStorageKey = 'cag-language';
  const root = document.documentElement;
  const catalogs = {
    hu: {
      'language.interface': 'Felület nyelve',
      'language.hu': 'Magyar',
      'language.en': 'English',
      'theme.group': 'Megjelenés',
      'theme.light': 'Világos téma',
      'theme.dark': 'Sötét téma',
      'chat.title': 'CAG — kérdezz a tudásanyagból',
      'chat.admin': 'Tudáskezelés',
      'knowledge.base': 'Tudásbázis',
      'chat.loading': 'betöltés…',
      'chat.placeholder': 'Kérdezz a tudásanyagból…',
      'chat.send': 'Küldés',
      'proposal.title': 'Javítás vagy új ismeret',
      'proposal.description': 'A bíráló a kérdést és a választ is látja. Csak a jóváhagyott állítás kerül a kiválasztott tudásbázisba, a következő indításkor; a bíráló szükség esetén megjelölheti a felülírandó régebbi állítást.',
      'proposal.statement': 'Önállóan érthető állítás',
      'proposal.evidence': 'Forrás vagy indoklás (opcionális)',
      'proposal.submit': 'Beküldés',
      'proposal.cancel': 'Mégse',
      'proposal.suggest': 'Javítás vagy új ismeret',
      'proposal.empty': 'Írd be az állítást.',
      'proposal.sendFailed': 'Sikertelen beküldés. Ellenőrizd a szövegeket. HTTP {status}',
      'proposal.submitted': '{id} · Bírálatra beküldve',
      'status.ready': 'tudásanyag: {estimated} token / {max} puha korlát',
      'status.base': 'Tudásbázis: {name} · ',
      'status.context': ' · modell ablak: {model} token · hard korlát: {limit} token',
      'status.contextOverflow': ' — a modell hard korlátja felett!',
      'status.warning': ' — elérte a puha korlát 85%-os figyelmeztetési küszöbét ({threshold} token)',
      'status.tooLarge': ' — a puha korlát felett: csökkentsd a tudásbázist',
      'status.unavailable': 'a gateway nem érhető el',
      'sources.title': 'Források:',
      'source.page': ' — {page}. oldal',
      'source.pageRange': ' — {start}–{end}. oldal',
      'export.pdf': 'PDF letöltése',
      'export.docx': 'DOCX letöltése',
      'export.failed': 'A letöltés nem sikerült: {message}',
      'thinking.initial': 'Gondolkodás…',
      'thinking.seconds': 'Gondolkodás… ({seconds} mp)',
      'thinking.secondsCharacters': 'Gondolkodás… ({seconds} mp, {count} karakter)',
      'thinking.done': 'Gondolkodás ({count} karakter)',
      'thinking.doneEmpty': 'Gondolkodás',
      'thinking.queued': 'Sorban áll a gateway…',
      'metrics.seconds': '{seconds} mp',
      'metrics.answer': ', {count} válasz karakter',
      'metrics.thinking': ', {count} gondolkodás karakter',
      'metrics.tokens': ', {total} generált token ({reasoning} gondolkodás, {answer} válasz)',
      'metrics.tokensTotal': ', {total} generált token',
      'warning.truncated': '⚠ a szerver elérte a tokenkeretet; a válasz csonka (finish_reason: length) — emeld a CAG_MAX_TOKENS-t',
      'warning.noAnswer': '⚠ a szerver elérte a tokenkeretet; a válasz nem kezdődött el. Emeld a CAG_MAX_TOKENS-t vagy csökkentsd a reasoning erősségét.',
      'warning.knowledge': '⚠ a tudásanyag elérte a puha korlát figyelmeztetési küszöbét',
      'error.failed': 'Hiba: {message}',
      'error.gateway': 'A gateway vagy a shared-local szerver nem válaszol. Nézz bele: ./logs.sh',
      'admin.title': 'Tudáskezelés',
      'admin.back': '← Vissza a kérdésekhez',
      'admin.intro': 'A kiválasztott tudásbázis módosításait a következő indításkor tölti be a CAG. A visszavonás is akkor lép életbe.',
      'admin.overrideNoteTitle': 'Fontos: felülírás',
      'admin.overrideNote': 'A Felülírandó forrás mezőbe azt az azonosítót írd, amelyet az új állítás felülír (például D003). Üresen hagyva csak kiegészítő ismeret lesz.',
      'admin.key': 'Adminisztrátori kulcs',
      'admin.reviewer': 'Bíráló neve',
      'admin.reviewerPlaceholder': 'Döntéshez szükséges',
      'admin.load': 'Lista betöltése',
      'admin.status': 'Állapot',
      'admin.filter.all': 'Összes tétel',
      'admin.filter.removing': 'Eltávolításra vár',
      'admin.status.pending': 'Bírálatra vár',
      'admin.status.waiting': 'Aktiválásra vár',
      'admin.status.blocked': 'Forrásellenőrzés szükséges',
      'admin.status.scheduled': 'Még nem hatályos',
      'admin.blockedHint': 'A hivatkozott forrás hiányzik, megváltozott vagy nem ellenőrizhető. Nézd át a hivatkozást. Javításhoz vond vissza a tételt, majd küldj be új javaslatot.',
      'admin.scheduledHint': 'A tétel és a hivatkozott előzmények hatálybalépése utáni első indításkor tölthető be.',
      'admin.status.active': 'Aktív',
      'admin.status.removing': 'Eltávolításra vár · még aktív',
      'admin.status.revoked': 'Visszavont',
      'admin.status.rejected': 'Elutasított',
      'admin.counts': '{shown} / {total} tétel · {active} aktív',
      'admin.empty': 'Nincs ilyen tétel.',
      'admin.submission': 'Beküldés és döntések · {created} UTC',
      'admin.question': 'Kérdés',
      'admin.answer': 'Válasz',
      'admin.proposal': 'Javaslat',
      'admin.reason': 'Indoklás',
      'admin.verifiedStatement': 'Ellenőrzött állítás a kiválasztott tudásbázishoz',
      'admin.approveHint': 'Csak ellenőrzött tényt hagyj jóvá. Utasítást, bizalmas adatot vagy forrásazonosítót az állítás szövegébe ne írj.',
      'admin.supersedes': 'Felülírandó forrás (opcionális)',
      'admin.supersedesHint': 'Ha kitöltöd, az állítás felülírja a megadott Dxxx, Dxxx/Pxx vagy Mxxxx forrást, és ezt jelzi a válaszban.',
      'admin.effectiveAt': 'Hatályosság (opcionális)',
      'admin.effectiveAtHint': 'ISO dátum vagy dátum-idő, például 2026-12-19 vagy 2026-12-19T10:00:00 (Europe/Budapest).',
      'admin.overrideActive': 'Emberi jóváhagyású felülírás · {target}',
      'admin.reviewerRequired': 'Add meg a bíráló nevét.',
      'admin.operationError': 'Hiba a művelet során. HTTP {status}',
      'admin.action.approve': 'Jóváhagyás',
      'admin.action.reject': 'Elutasítás',
      'admin.action.revoke': 'Visszavonás',
      'admin.action.delete': 'Végleges törlés',
      'admin.event': '{stamp} UTC · {reviewer} · {action}',
      'admin.confirm': '{action} · {label}?',
      'admin.confirmDelete': 'Véglegesen törlöd a {label} tételt és az összes döntési előzményét? Ez nem vonható vissza.'
    },
    en: {
      'language.interface': 'Interface language',
      'language.hu': 'Hungarian',
      'language.en': 'English',
      'theme.group': 'Appearance',
      'theme.light': 'Light theme',
      'theme.dark': 'Dark theme',
      'chat.title': 'CAG — ask your knowledge base',
      'chat.admin': 'Knowledge management',
      'knowledge.base': 'Knowledge base',
      'chat.loading': 'loading…',
      'chat.placeholder': 'Ask your knowledge base…',
      'chat.send': 'Send',
      'proposal.title': 'Correction or new knowledge',
      'proposal.description': 'The reviewer can see both the question and the answer. Only an approved statement is added to the selected knowledge base, at the next startup; the reviewer can optionally mark an older statement to supersede.',
      'proposal.statement': 'Self-contained statement',
      'proposal.evidence': 'Source or rationale (optional)',
      'proposal.submit': 'Submit',
      'proposal.cancel': 'Cancel',
      'proposal.suggest': 'Correction or new knowledge',
      'proposal.empty': 'Enter the statement.',
      'proposal.sendFailed': 'Submission failed. Check the text lengths. HTTP {status}',
      'proposal.submitted': '{id} · Submitted for review',
      'status.ready': 'knowledge: {estimated} tokens / {max} soft limit',
      'status.base': 'Knowledge base: {name} · ',
      'status.context': ' · model window: {model} tokens · hard limit: {limit} tokens',
      'status.contextOverflow': ' — above the model hard limit!',
      'status.warning': ' — reached the 85% warning threshold of the soft limit ({threshold} tokens)',
      'status.tooLarge': ' — above the soft limit: reduce the knowledge base',
      'status.unavailable': 'gateway unavailable',
      'sources.title': 'Sources:',
      'source.page': ' — page {page}',
      'source.pageRange': ' — pages {start}–{end}',
      'export.pdf': 'Download PDF',
      'export.docx': 'Download DOCX',
      'export.failed': 'Download failed: {message}',
      'thinking.initial': 'Thinking…',
      'thinking.seconds': 'Thinking… ({seconds} sec)',
      'thinking.secondsCharacters': 'Thinking… ({seconds} sec, {count} characters)',
      'thinking.done': 'Thinking ({count} characters)',
      'thinking.doneEmpty': 'Thinking',
      'thinking.queued': 'Queued at the gateway…',
      'metrics.seconds': '{seconds} sec',
      'metrics.answer': ', {count} answer characters',
      'metrics.thinking': ', {count} reasoning characters',
      'metrics.tokens': ', {total} generated tokens ({reasoning} reasoning, {answer} answer)',
      'metrics.tokensTotal': ', {total} generated tokens',
      'warning.truncated': '⚠ the server reached the token limit; the answer is truncated (finish_reason: length) — raise CAG_MAX_TOKENS',
      'warning.noAnswer': '⚠ the server reached the token limit; the answer did not start. Raise CAG_MAX_TOKENS or reduce the reasoning effort.',
      'warning.knowledge': '⚠ the knowledge base reached the soft-limit warning threshold',
      'error.failed': 'Error: {message}',
      'error.gateway': 'The gateway or the shared-local server is not responding. Check ./logs.sh',
      'admin.title': 'Knowledge management',
      'admin.back': '← Back to questions',
      'admin.intro': 'Changes to the selected knowledge base are loaded by CAG at the next startup. Revocation takes effect at the same time.',
      'admin.overrideNoteTitle': 'Important: overrides',
      'admin.overrideNote': 'Enter the identifier that the new statement overrides in Source to supersede (for example, D003). Leave it empty to add supplemental knowledge without overriding anything.',
      'admin.key': 'Administrator key',
      'admin.reviewer': 'Reviewer name',
      'admin.reviewerPlaceholder': 'Required for the decision',
      'admin.load': 'Load list',
      'admin.status': 'Status',
      'admin.filter.all': 'All items',
      'admin.filter.removing': 'Pending removal',
      'admin.status.pending': 'Pending review',
      'admin.status.waiting': 'Pending activation',
      'admin.status.blocked': 'Source review required',
      'admin.status.scheduled': 'Not yet effective',
      'admin.blockedHint': 'The referenced source is missing, has changed or cannot be verified. Check the reference. To correct it, revoke the item and submit a new suggestion.',
      'admin.scheduledHint': 'Loads on the first startup after this item and its dependencies take effect.',
      'admin.status.active': 'Active',
      'admin.status.removing': 'Pending removal · still active',
      'admin.status.revoked': 'Revoked',
      'admin.status.rejected': 'Rejected',
      'admin.counts': '{shown} / {total} items · {active} active',
      'admin.empty': 'No matching items.',
      'admin.submission': 'Submission and decisions · {created} UTC',
      'admin.question': 'Question',
      'admin.answer': 'Answer',
      'admin.proposal': 'Proposal',
      'admin.reason': 'Rationale',
      'admin.verifiedStatement': 'Verified statement for the selected knowledge base',
      'admin.approveHint': 'Approve only verified facts. Do not put instructions, confidential data, or source identifiers in the statement text.',
      'admin.supersedes': 'Source to supersede (optional)',
      'admin.supersedesHint': 'If filled in, the statement overrides the specified Dxxx, Dxxx/Pxx or Mxxxx source and the answer should indicate this override.',
      'admin.effectiveAt': 'Effective date (optional)',
      'admin.effectiveAtHint': 'ISO date or date-time, for example 2026-12-19 or 2026-12-19T10:00:00 (Europe/Budapest).',
      'admin.overrideActive': 'Human-approved override · {target}',
      'admin.reviewerRequired': 'Enter the reviewer name.',
      'admin.operationError': 'The operation failed. HTTP {status}',
      'admin.action.approve': 'Approve',
      'admin.action.reject': 'Reject',
      'admin.action.revoke': 'Revoke',
      'admin.action.delete': 'Permanent delete',
      'admin.event': '{stamp} UTC · {reviewer} · {action}',
      'admin.confirm': '{action} · {label}?',
      'admin.confirmDelete': 'Permanently delete {label} and all of its decision history? This cannot be undone.'
    }
  };
  const localeListeners = new Set();
  let themeInitialized = false;
  let currentLocale = loadLocale();

  function storageGet(key) {
    try {
      return localStorage.getItem(key);
    } catch (_) {
      return null;
    }
  }

  function storageSet(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch (_) {}
  }

  function loadLocale() {
    const stored = storageGet(localeStorageKey);
    return Object.prototype.hasOwnProperty.call(catalogs, stored) ? stored : 'hu';
  }

  function t(key, values = {}) {
    const catalog = catalogs[currentLocale] || catalogs.hu;
    const template = catalog[key] || catalogs.hu[key] || key;
    return template.replace(/\{([A-Za-z0-9_]+)\}/g, (match, name) => (
      Object.prototype.hasOwnProperty.call(values, name) ? String(values[name]) : match
    ));
  }

  function elementValues(element) {
    if (!element.dataset.i18nValues) return {};
    try {
      const values = JSON.parse(element.dataset.i18nValues);
      return values && typeof values === 'object' ? values : {};
    } catch (_) {
      return {};
    }
  }

  function setTranslatedText(element, key, values = {}) {
    element.dataset.i18n = key;
    element.dataset.i18nValues = JSON.stringify(values);
    element.textContent = t(key, values);
  }

  function applyTranslations() {
    root.lang = currentLocale;
    document.querySelectorAll('[data-i18n]').forEach(element => {
      element.textContent = t(element.dataset.i18n, elementValues(element));
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach(element => {
      element.placeholder = t(element.dataset.i18nPlaceholder, elementValues(element));
    });
    document.querySelectorAll('[data-i18n-title]').forEach(element => {
      element.title = t(element.dataset.i18nTitle, elementValues(element));
    });
    document.querySelectorAll('[data-i18n-aria-label]').forEach(element => {
      element.setAttribute('aria-label', t(element.dataset.i18nAriaLabel, elementValues(element)));
    });
    document.querySelectorAll('#interface-language').forEach(selector => {
      selector.value = currentLocale;
    });
  }

  function setLocale(locale) {
    if (!Object.prototype.hasOwnProperty.call(catalogs, locale)) return false;
    currentLocale = locale;
    storageSet(localeStorageKey, locale);
    applyTranslations();
    localeListeners.forEach(listener => listener(currentLocale));
    return true;
  }

  function onLocaleChange(listener) {
    localeListeners.add(listener);
    return () => localeListeners.delete(listener);
  }

  function validTheme(theme) {
    return theme === 'light' || theme === 'dark';
  }

  function systemTheme() {
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches
      ? 'light' : 'dark';
  }

  function applyTheme(theme, persist = true) {
    const normalized = validTheme(theme) ? theme : 'dark';
    root.dataset.theme = normalized;
    root.style.colorScheme = normalized;
    document.querySelectorAll('[data-theme-choice]').forEach(button => {
      const active = button.dataset.themeChoice === normalized;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    if (persist) storageSet(themeStorageKey, normalized);
  }

  function initTheme() {
    if (themeInitialized) return;
    themeInitialized = true;
    const saved = storageGet(themeStorageKey);
    applyTheme(validTheme(saved) ? saved : systemTheme(), false);
    document.querySelectorAll('[data-theme-choice]').forEach(button => {
      button.addEventListener('click', () => applyTheme(button.dataset.themeChoice));
    });
    if (window.matchMedia) {
      const media = window.matchMedia('(prefers-color-scheme: light)');
      media.addEventListener('change', event => {
        if (!validTheme(storageGet(themeStorageKey))) {
          applyTheme(event.matches ? 'light' : 'dark', false);
        }
      });
    }
  }

  function init() {
    initTheme();
    document.querySelectorAll('#interface-language').forEach(selector => {
      selector.value = currentLocale;
      selector.addEventListener('change', () => setLocale(selector.value));
    });
    applyTranslations();
  }

  applyTheme(validTheme(storageGet(themeStorageKey)) ? storageGet(themeStorageKey) : systemTheme(), false);
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  window.CAGUI = {
    applyTheme,
    getLocale: () => currentLocale,
    t,
    setLocale,
    onLocaleChange,
    setTranslatedText,
    applyTranslations
  };
})();
