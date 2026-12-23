const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function resolveTheme(choice) {
  if (choice === 'dark' || choice === 'light' || choice === 'glass') return choice;
  return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function contrastTextFor(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
  if (!m) return '#ffffff';
  const n = parseInt(m[1], 16);
  const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return lum > 0.62 ? '#0a0a0a' : '#ffffff';
}

function applyTheme() {
  const choice = localStorage.getItem('mp-theme') || 'system';
  const mode = resolveTheme(choice);
  const contrast = localStorage.getItem('mp-contrast') || 'standard';
  const accent = localStorage.getItem('mp-accent') || '';
  const bg = localStorage.getItem('mp-bg') || '';
  const bgImg = localStorage.getItem('mp-bg-img') || '';
  const textCol = localStorage.getItem('mp-text') || '';
  const surfaceCol = localStorage.getItem('mp-surface') || '';
  const glassAlpha = localStorage.getItem('mp-glass-alpha') || '14';
  const root = document.documentElement;
  root.setAttribute('data-theme', mode);
  root.setAttribute('data-contrast', contrast);
  root.style.setProperty('--glass-alpha', (Number(glassAlpha) / 100).toFixed(2));
  if (accent && /^#[0-9a-f]{6}$/i.test(accent)) {
    root.style.setProperty('--primary-bg', accent);
    root.style.setProperty('--primary-fg', contrastTextFor(accent));
    root.style.setProperty('--badge-bg', accent);
    root.style.setProperty('--badge-fg', contrastTextFor(accent));
  } else {
    root.style.removeProperty('--primary-bg');
    root.style.removeProperty('--primary-fg');
    root.style.removeProperty('--badge-bg');
    root.style.removeProperty('--badge-fg');
  }
  const isLightBg = bg && /^#[0-9a-f]{6}$/i.test(bg) ? contrastTextFor(bg) === '#0a0a0a' : (mode === 'light');
  if (bg && /^#[0-9a-f]{6}$/i.test(bg)) {
    root.style.setProperty('--bg', bg);
    const n = parseInt(bg.slice(1), 16);
    const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    if (document.body) {
      document.body.style.backgroundColor = bg;
      if (mode === 'glass') {
        document.body.style.backgroundImage =
          `radial-gradient(680px 520px at 14% 20%, rgba(163, 230, 53, 0.22), transparent 58%), ` +
          `radial-gradient(760px 540px at 84% 16%, rgba(56, 189, 248, 0.26), transparent 60%), ` +
          `linear-gradient(135deg, rgba(${r},${g},${b},0.92), rgba(${r},${g},${b},0.78))`;
      } else {
        document.body.style.backgroundImage = '';
      }
    }
    root.style.setProperty('--surface', isLightBg ? `rgba(${r},${g},${b},0.82)` : `rgba(${r},${g},${b},0.85)`);
    root.style.setProperty('--surface-2', isLightBg ? `rgba(0,0,0,0.06)` : `rgba(255,255,255,0.06)`);
    root.style.setProperty('--text', isLightBg ? '#0a0a0a' : '#f8fafc');
    root.style.setProperty('--muted', isLightBg ? 'rgba(10,10,10,0.72)' : 'rgba(226,232,240,0.78)');
    root.style.setProperty('--border', isLightBg ? 'rgba(0,0,0,0.22)' : 'rgba(255,255,255,0.22)');
  } else {
    root.style.removeProperty('--bg');
    root.style.removeProperty('--surface');
    root.style.removeProperty('--surface-2');
    root.style.removeProperty('--text');
    root.style.removeProperty('--muted');
    root.style.removeProperty('--border');
    if (document.body) {
      document.body.style.backgroundColor = '';
      document.body.style.backgroundImage = '';
    }
  }
  if (surfaceCol && /^#[0-9a-f]{6}$/i.test(surfaceCol)) {
    const n = parseInt(surfaceCol.slice(1), 16);
    const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
    root.style.setProperty('--glass-rgb', `${r}, ${g}, ${b}`);
    root.style.setProperty('--surface', mode === 'glass' ? `rgba(${r}, ${g}, ${b}, var(--glass-alpha))` : surfaceCol);
  } else {
    root.style.removeProperty('--glass-rgb');
  }
  if (textCol && /^#[0-9a-f]{6}$/i.test(textCol)) {
    root.style.setProperty('--text', textCol);
    root.style.setProperty('--muted', textCol);
  }
  if (bgImg && document.body) {
    document.body.style.backgroundImage = `url("${bgImg}")`;
    document.body.style.backgroundSize = 'cover';
    document.body.style.backgroundPosition = 'center';
    document.body.style.backgroundAttachment = 'fixed';
  }
  const btn = $('#theme-toggle');
  if (btn) btn.textContent = mode === 'glass' ? '◈ Glass' : (mode === 'dark' ? '☀ Dark' : '☾ Light');
  const sel = $('#appearance-select');
  if (sel) sel.value = choice;
  const cSel = $('#contrast-select');
  if (cSel) cSel.value = contrast;
  const aPick = $('#accent-color-picker');
  if (aPick) aPick.value = accent || (mode === 'glass' ? '#a3e635' : (mode === 'dark' ? '#ffffff' : '#111111'));
  const bPick = $('#bg-color-picker');
  if (bPick) bPick.value = bg || (mode === 'glass' ? '#05080f' : (mode === 'dark' ? '#0a0a0a' : '#f4f4f5'));
  const tPick = $('#text-color-picker');
  if (tPick) tPick.value = textCol || (isLightBg ? '#0a0a0a' : '#f8fafc');
  const sPick = $('#surface-color-picker');
  if (sPick) sPick.value = surfaceCol || (isLightBg ? '#ffffff' : '#141414');
  const gSlide = $('#glass-opacity-slider');
  if (gSlide) gSlide.value = glassAlpha;
  const gVal = $('#glass-opacity-val');
  if (gVal) gVal.textContent = `${glassAlpha}%`;
}

applyTheme();
window.matchMedia?.('(prefers-color-scheme: dark)')?.addEventListener('change', () => {
  if ((localStorage.getItem('mp-theme') || 'system') === 'system') applyTheme();
});

let fleet = [];
let selected = null;
let detailTab = 'overview';
let currentPath = '.';
let route = 'servers';
let catalogCache = null;
let versionsFeedCache = null;
let libraryCache = [];
let createSelectedMods = new Set();
let libraryFilterEngine = '';
let settingsCache = null;
let consoleTimer = null;
let metricsTimer = null;
let metricsWindow = 300;
let diagEdgeSid = null;
let authed = false;

function notice(message, isError = false) {
  const el = $('#notice');
  el.textContent = message || '';
  el.classList.toggle('error', Boolean(isError));
  el.hidden = !message;
}

async function api(path, options = {}) {
  const headers = { ...options.headers };
  if (options.body && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(options.body);
  }
  const res = await fetch('/api' + path, { ...options, headers });
  let body;
  try {
    body = await res.json();
  } catch {
    body = {};
  }
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith('/session')) showLogin();
    const detail = Array.isArray(body.detail)
      ? body.detail.map(d => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ')
      : body.detail || 'Request failed';
    throw new Error(detail);
  }
  return body;
}

function showLogin() {
  authed = false;
  stopConsolePoll();
  $('#login-view').hidden = false;
  $('#app-view').hidden = true;
  $('#nav-wrap').classList.add('hidden');
  $('#pill-status').classList.add('hidden');
  $('#pill-docker').classList.add('hidden');
  $('#pill-disk').classList.add('hidden');
  $('#pill-user').classList.add('hidden');
  $('#pill-signout').classList.add('hidden');
}

function showAuthedChrome() {
  authed = true;
  $('#login-view').hidden = true;
  $('#app-view').hidden = false;
  $('#nav-wrap').classList.remove('hidden');
  $('#pill-status').classList.remove('hidden');
  $('#pill-docker').classList.remove('hidden');
  $('#pill-disk').classList.remove('hidden');
  $('#pill-user').classList.remove('hidden');
  $('#pill-signout').classList.remove('hidden');
}

function stopConsolePoll() {
  if (consoleTimer) {
    clearInterval(consoleTimer);
    consoleTimer = null;
  }
  if (metricsTimer) {
    clearInterval(metricsTimer);
    metricsTimer = null;
  }
}

function cidrs(value) {
  return String(value || '').split(/[\n,]+/).map(s => s.trim()).filter(Boolean);
}

function fmtBytes(bytes) {
  const n = Number(bytes || 0);
  if (n >= 1024 ** 3) return (n / 1024 ** 3).toFixed(2) + ' GiB';
  if (n >= 1024 ** 2) return (n / 1024 ** 2).toFixed(1) + ' MiB';
  return (n / 1024).toFixed(1) + ' KiB';
}

function updateTopPills(serversList, diag) {
  const dot = $('#pill-status-dot');
  const txt = $('#pill-status-text');
  if (!serversList.length) {
    dot.className = 'dot-indicator';
    txt.textContent = 'No servers yet';
  } else {
    const running = serversList.filter(s => s.container_status === 'running').length;
    if (running > 0) {
      dot.className = 'dot-indicator green';
      txt.textContent = `${running} of ${serversList.length} running`;
    } else {
      dot.className = 'dot-indicator';
      txt.textContent = 'No servers running';
    }
  }
  const dp = $('#pill-docker');
  if (diag && diag.docker && diag.docker.ok) {
    dp.classList.remove('danger');
    dp.textContent = 'Docker: healthy';
  } else {
    dp.classList.add('danger');
    dp.textContent = 'Docker: unreachable';
  }
  const diskPill = $('#pill-disk');
  if (diskPill && diag && diag.disk) {
    const stState = diag.storage?.state || 'healthy';
    diskPill.classList.remove('danger', 'warn');
    if (stState === 'critical') diskPill.classList.add('danger');
    else if (stState === 'warning') diskPill.classList.add('warn');
    diskPill.textContent = `Disk: ${fmtBytes(diag.disk.free)} free`;
  }
}

function addPortRow(container, data = { host: 25565, target: 25565, protocol: 'tcp' }) {
  const row = $('#port-row-tpl').content.firstElementChild.cloneNode(true);
  row.querySelector('.port-host').value = data.host;
  row.querySelector('.port-target').value = data.target;
  row.querySelector('.port-protocol').value = data.protocol;
  row.querySelector('.remove').onclick = () => row.remove();
  container.append(row);
  return row;
}

function portsFrom(container) {
  return [...container.querySelectorAll('.port-row')].map(r => ({
    host: Number(r.querySelector('.port-host').value),
    target: Number(r.querySelector('.port-target').value),
    protocol: r.querySelector('.port-protocol').value,
  }));
}

function attachMojangBlur(nameInput, uuidInput) {
  nameInput.addEventListener('blur', async () => {
    const name = nameInput.value.trim();
    if (!/^[A-Za-z0-9_]{3,16}$/.test(name) || uuidInput.value.trim()) return;
    try {
      const res = await api(`/mojang/${encodeURIComponent(name)}`);
      if (!uuidInput.value.trim()) uuidInput.value = res.uuid || '';
    } catch {
      // Optional auto-fill; user can type UUID manually or leave blank.
    }
  });
}

function addPlayerRow(container) {
  const row = $('#player-row-tpl').content.firstElementChild.cloneNode(true);
  row.querySelector('.remove').onclick = () => row.remove();
  attachMojangBlur(row.querySelector('.player-name'), row.querySelector('.player-uuid'));
  container.append(row);
  return row;
}

function playersFrom(container) {
  return [...container.querySelectorAll('.player-row')].map(r => ({
    name: r.querySelector('.player-name').value.trim(),
    uuid: r.querySelector('.player-uuid').value.trim(),
    email: r.querySelector('.player-email').value.trim(),
    password: r.querySelector('.player-password').value,
  }));
}

function parseRoute() {
  const h = location.hash.replace(/^#\/?/, '').trim();
  if (['servers', 'downloads', 'diagnostics', 'settings', 'connection', 'appearance'].includes(h)) return h;
  return 'servers';
}

function setRoute(nextRoute) {
  route = nextRoute;
  if (location.hash !== `#/${route}`) location.hash = `#/${route}`;
  $$('.nav-item[data-route]').forEach(btn => btn.classList.toggle('active', btn.dataset.route === route));
  $$('.nav-menu-item[data-route]').forEach(btn => btn.classList.toggle('active', btn.dataset.route === route));
  const settingsBtn = $('#nav-settings-btn');
  if (settingsBtn) settingsBtn.classList.toggle('active', ['settings', 'connection', 'appearance'].includes(route));
  const sm = $('#settings-menu');
  if (sm) sm.hidden = true;
  if (settingsBtn) settingsBtn.setAttribute('aria-expanded', 'false');
  $('#page-servers').hidden = route !== 'servers';
  $('#page-downloads').hidden = route !== 'downloads';
  $('#page-diagnostics').hidden = route !== 'diagnostics';
  $('#page-settings').hidden = route !== 'settings';
  $('#page-connection').hidden = route !== 'connection';
  $('#page-appearance').hidden = route !== 'appearance';

  const titles = {
    servers: ['Servers', 'Provision and manage isolated Minecraft Java containers.'],
    downloads: ['Mod library', 'Upload reusable mods & plugins, manage compatibility, and view built-in login adapters.'],
    diagnostics: ['Diagnostics', 'Docker health, managed containers, storage, and edge gateway logs.'],
    settings: ['Settings & Access', 'Administrator security, global network policy, backup defaults, and fixed volumes.'],
    connection: ['Connection info', 'Public URLs, game host, version, upload cap, and password source.'],
    appearance: ['Theme & Appearance', 'Customize theme mode, contrast, colors, Liquid Glass opacity, and background image.'],
  };
  const [title, sub] = titles[route];
  $('#page-title').textContent = title;
  $('#page-subtitle').textContent = sub;
  $('#refresh-note').textContent = route === 'servers' ? 'Auto-refresh every 7 s' : 'Manual refresh';
  if (route !== 'servers') stopConsolePoll();
}

async function loadHealth() {
  try {
    const h = await fetch('/api/health').then(r => r.json());
    if (h.version) $('#app-version').textContent = 'v' + h.version;
  } catch {}
}

async function ensureCatalog() {
  if (!catalogCache) catalogCache = await api('/downloads');
  return catalogCache;
}

async function fetchLibrary() {
  libraryCache = await api('/library/mods');
  return libraryCache;
}

async function ensureVersionsFeed(force = false) {
  if (!versionsFeedCache || force) {
    versionsFeedCache = await api('/versions' + (force ? '?refresh=true' : ''));
  }
  return versionsFeedCache;
}

function getEngineBuildMeta(engine, mc) {
  const feed = versionsFeedCache;
  const ex = feed?.engine_examples?.[engine];
  const recMap = feed?.recommended_builds?.[engine] || {};
  const rec = recMap[mc] || recMap['*'] || ex?.example || '';
  if (engine === 'VANILLA') {
    return {
      label: 'Server build',
      placeholder: 'Not used for Vanilla (leave empty)',
      hint: 'Vanilla downloads the official Mojang server JAR automatically.',
      suggestion: '',
      disabled: true,
    };
  }
  if (engine === 'SPONGEVANILLA') {
    const sug = rec || `${mc || '1.21.1'}-12.0.3`;
    return {
      label: 'Sponge distribution build (Required)',
      placeholder: `Required — e.g. ${sug}`,
      hint: `Required format: <mc>-<sponge_api_version>, e.g. ${sug}.`,
      suggestion: sug,
      disabled: false,
    };
  }
  if (engine === 'FORGE') {
    const sug = rec || '52.1.0';
    return {
      label: 'Forge loader build',
      placeholder: `Optional: recommended (e.g. ${sug})`,
      hint: `Leave empty for recommended Forge, or enter build number only (e.g. ${sug} for MC ${mc || '1.21.1'} — without "${mc || '1.21.1'}-").`,
      suggestion: sug,
      disabled: false,
    };
  }
  if (engine === 'NEOFORGE') {
    const sug = rec || '21.1.268';
    return {
      label: 'NeoForge loader build',
      placeholder: `Optional: latest (e.g. ${sug})`,
      hint: `Leave empty for latest NeoForge release, or enter build version (e.g. ${sug}).`,
      suggestion: sug,
      disabled: false,
    };
  }
  if (engine === 'FABRIC') {
    const sug = rec || '0.20.1';
    return {
      label: 'Fabric Loader version',
      placeholder: `Optional: latest (e.g. ${sug})`,
      hint: `Leave empty for latest stable Fabric Loader, or enter loader version (e.g. ${sug}).`,
      suggestion: sug,
      disabled: false,
    };
  }
  if (engine === 'QUILT') {
    return {
      label: 'Quilt Loader version',
      placeholder: 'Optional: latest (e.g. 0.28.1)',
      hint: 'Leave empty for latest Quilt Loader, or enter loader version (e.g. 0.28.1).',
      suggestion: '0.28.1',
      disabled: false,
    };
  }
  return {
    label: 'Paper build number',
    placeholder: 'Optional: latest (e.g. 130)',
    hint: 'Leave empty for latest stable PaperMC build, or enter an integer build number (e.g. 130).',
    suggestion: '130',
    disabled: false,
  };
}

function populateVersionSelect(selectEl, customInputEl, engine, preferredVersion) {
  const feed = versionsFeedCache;
  const allReleases = feed?.releases || [{ id: '1.21.4', java: 21 }, { id: '1.21.1', java: 21 }, { id: '1.20.1', java: 17 }];
  const engineFiltered = feed?.by_engine?.[engine];
  let list = allReleases;
  if (Array.isArray(engineFiltered) && engineFiltered.length) {
    const allowed = new Set(engineFiltered);
    const filtered = allReleases.filter(r => allowed.has(r.id));
    if (filtered.length) list = filtered;
  }
  const latestId = feed?.latest_release || list[0]?.id || '1.21.1';
  const prev = preferredVersion || customInputEl.value.trim() || '1.21.1';

  selectEl.innerHTML = '';
  let matched = false;
  for (const rel of list) {
    const opt = document.createElement('option');
    opt.value = rel.id;
    const tags = [];
    if (rel.id === latestId) tags.push('latest');
    if (rel.released) tags.push(rel.released);
    tags.push(`Java ${rel.java}`);
    opt.textContent = `${rel.id} (${tags.join(' · ')})`;
    if (rel.id === prev) {
      opt.selected = true;
      matched = true;
    }
    selectEl.append(opt);
  }
  const customOpt = document.createElement('option');
  customOpt.value = '__custom__';
  customOpt.textContent = 'Custom version…';
  if (!matched && prev) {
    // If previous version wasn't in filtered list, select first available valid version unless user explicitly chose custom
    if (selectEl.options.length > 0) {
      selectEl.options[0].selected = true;
      customInputEl.value = selectEl.options[0].value;
      customInputEl.classList.add('hidden');
    } else {
      customOpt.selected = true;
      customInputEl.classList.remove('hidden');
    }
  } else {
    customInputEl.value = selectEl.value;
    customInputEl.classList.add('hidden');
  }
  selectEl.append(customOpt);
}

function autoSyncJavaForMc(mc, javaSelectEl) {
  const rel = (versionsFeedCache?.releases || []).find(r => r.id === mc);
  if (rel && rel.java && javaSelectEl) {
    javaSelectEl.value = String(rel.java);
  }
}

function mcPatternMatches(patterns, mc) {
  if (!Array.isArray(patterns) || !patterns.length) return true;
  for (const raw of patterns) {
    const pat = String(raw || '').trim();
    if (!pat || pat === '*') return true;
    if (pat.endsWith('.*') || pat.endsWith('.x')) {
      const prefix = pat.slice(0, -2);
      if (mc === prefix || mc.startsWith(prefix + '.')) return true;
    } else if (pat === mc) {
      return true;
    }
  }
  return false;
}

function isModCompatible(mod, engine, mc) {
  if (!(mod.engines || []).includes(engine)) return false;
  return mcPatternMatches(mod.mc_versions, mc);
}

function sideLabel(side) {
  if (side === 'server') return 'Server only';
  if (side === 'client') return 'Client only';
  return 'Client + Server';
}

function verCompare(a, b) {
  const pa = a.split('.').map(Number);
  const pb = b.split('.').map(Number);
  const len = Math.max(pa.length, pb.length);
  for (let i = 0; i < len; i++) {
    const va = pa[i] || 0;
    const vb = pb[i] || 0;
    if (va !== vb) return va - vb;
  }
  return 0;
}

function checkCatalogSupport(engine, mc) {
  if (!catalogCache) return { ok: false, msg: 'Loading catalog…' };
  if (engine === 'VANILLA') return { ok: false, msg: 'Vanilla cannot load mods; choose Paper or Fabric for mod login.' };
  const map = { FABRIC: 'fabric', QUILT: 'fabric', FORGE: 'forge', NEOFORGE: 'neoforge', PAPER: 'paper', SPONGEVANILLA: 'sponge' };
  const loader = map[engine];
  if (!loader) return { ok: false, msg: `Unsupported engine ${engine}` };
  const entry = (catalogCache.entries || []).find(e => {
    if (e.loader !== loader) return false;
    if (Array.isArray(e.mc)) return e.mc.includes(mc);
    if (e.mc_min) return /^\d+(\.\d+)*$/.test(mc) && verCompare(mc, e.mc_min) >= 0;
    return false;
  });
  if (entry) {
    return {
      ok: true,
      msg: `Supported (${entry.loader} · Java ${entry.min_java}+ · jars: ${(entry.jars || []).join(', ')})`,
    };
  }
  const unsup = (catalogCache.unsupported || []).find(u => u.loader === loader && u.mc === mc);
  return {
    ok: false,
    msg: unsup ? `Unsupported (${unsup.reason})` : `No adapter built for ${engine} ${mc}`,
  };
}

function updateCreateModHint() {
  const engine = $('#c-engine').value;
  const mc = $('#c-version').value.trim();
  const req = $('#c-auth-yes').checked;
  const el = $('#c-mod-support');
  const badge = $('#c-auth-badge');
  const info = checkCatalogSupport(engine, mc);
  if (badge) {
    badge.textContent = info.ok ? 'Login mod ready' : 'Unavailable for selection';
    badge.className = 'badge-pill ' + (info.ok ? 'allow' : 'deny');
  }
  if (!req) {
    el.textContent = info.ok
      ? `Standard Mojang online-mode + whitelist selected. (${info.msg})`
      : 'Standard Mojang online-mode + whitelist selected.';
  } else {
    el.textContent = info.msg;
  }

  const bMeta = getEngineBuildMeta(engine, mc);
  const bLabel = $('#c-build-label');
  const bInput = $('#c-engine-version');
  const bHint = $('#c-build-hint');
  const bList = $('#c-build-datalist');
  if (bLabel && bInput && bHint) {
    bLabel.textContent = bMeta.label;
    bInput.placeholder = bMeta.placeholder;
    bInput.disabled = bMeta.disabled;
    if (bMeta.disabled) bInput.value = '';
    if (engine === 'SPONGEVANILLA' && !bInput.value && bMeta.suggestion) {
      bInput.value = bMeta.suggestion;
    }
    bHint.textContent = bMeta.hint;
    if (bList) {
      bList.innerHTML = bMeta.suggestion ? `<option value="${esc(bMeta.suggestion)}"></option>` : '';
    }
  }

  renderCreateCascadeMenu(engine, mc);
}

function renderCreateCascadeMenu(engine, mc) {
  const wrap = $('#c-cascade-wrap');
  const listEl = $('#c-library-mods');
  const subEl = $('#c-cascade-sub');
  if (!wrap || !listEl) return;
  if (engine === 'VANILLA') {
    subEl.textContent = 'Vanilla servers cannot load mods or plugins. Select Fabric, Forge, NeoForge, Paper, Quilt, or Sponge to attach library mods.';
    listEl.innerHTML = '<p class="hint">Switch Engine above to view compatible library mods.</p>';
    return;
  }
  const compat = (libraryCache || []).filter(m => isModCompatible(m, engine, mc));
  subEl.textContent = `Showing ${compat.length} compatible mod${compat.length === 1 ? '' : 's'} for ${engine} ${mc || '*'}.`;
  if (!compat.length) {
    listEl.innerHTML = `<p class="hint">No uploaded library mods match <strong>${esc(engine)} ${esc(mc)}</strong> yet. Upload reusable JARs in <strong>Mod library</strong>.</p>`;
    return;
  }
  const groups = [
    ['both', 'Client + Server mods (bundled into player modpack .zip)'],
    ['server', 'Server-only mods / plugins'],
    ['client', 'Client-only mods (bundled into player modpack .zip)'],
  ];
  listEl.innerHTML = groups.map(([sideKey, heading]) => {
    const items = compat.filter(m => m.side === sideKey);
    if (!items.length) return '';
    return `
      <div class="cascade-group">
        <div class="cascade-group-head">
          <span>${esc(heading)}</span>
          <span>${items.length}</span>
        </div>
        ${items.map(m => `
          <label class="cascade-item">
            <span class="cascade-item-left">
              <input type="checkbox" class="c-lib-check" value="${esc(m.id)}" ${createSelectedMods.has(m.id) ? 'checked' : ''}>
              <span><strong>${esc(m.name)}</strong> <small class="hint">(${esc(m.filename)})</small></span>
            </span>
            <span class="row-gap">
              <span class="badge-pill">${esc((m.mc_versions || ['*']).join(', '))}</span>
              <span class="badge-pill">${fmtBytes(m.bytes)}</span>
            </span>
          </label>
        `).join('')}
      </div>
    `;
  }).join('');

  listEl.querySelectorAll('.c-lib-check').forEach(chk => {
    chk.onchange = () => {
      if (chk.checked) createSelectedMods.add(chk.value);
      else createSelectedMods.delete(chk.value);
    };
  });
}

async function openCreateDialog() {
  notice('');
  try {
    const [cat, st, slots] = await Promise.all([
      ensureCatalog(),
      api('/settings'),
      api('/storage/slots'),
      fetchLibrary(),
      ensureVersionsFeed(),
    ]);
    catalogCache = cat;
    settingsCache = st;
    $('#c-backup-interval').value = st.backup_defaults?.interval_hours ?? 0;
    $('#c-backup-keep').value = st.backup_defaults?.keep ?? 10;

    populateVersionSelect($('#c-version-select'), $('#c-version'), $('#c-engine').value, $('#c-version').value);
    autoSyncJavaForMc($('#c-version').value, $('#c-java'));

    const sel = $('#c-fixed-slot');
    sel.innerHTML = '<option value="">Create a new slot automatically</option>';
    for (const sl of slots) {
      if (!sl.server_id && sl.mounted) {
        const opt = document.createElement('option');
        opt.value = sl.name;
        opt.textContent = `${sl.name} (${fmtBytes(sl.total_bytes)})`;
        sel.append(opt);
      }
    }
    updateCreateModHint();
  } catch (err) {
    notice(err.message, true);
  }
  $('#create-dialog').showModal();
}

async function refreshCurrentView() {
  try {
    const [serversRes, diagRes] = await Promise.all([
      api('/servers'),
      api('/diagnostics').catch(() => ({ docker: { ok: false } })),
    ]);
    showAuthedChrome();
    fleet = serversRes;
    updateTopPills(fleet, diagRes);
    if (route === 'servers') {
      renderServers();
    } else if (route === 'downloads') {
      await renderDownloadsPage();
    } else if (route === 'diagnostics') {
      await renderDiagnosticsPage(diagRes);
    } else if (route === 'settings') {
      await renderSettingsPage();
    } else if (route === 'connection') {
      await renderConnectionPage();
    } else if (route === 'appearance') {
      renderAppearancePage();
    }
  } catch (err) {
    if (err.message !== 'Sign in required') notice(err.message, true);
  }
}

function engineIcon(engine) {
  const e = String(engine || '').toUpperCase();
  if (e === 'FABRIC') return '🧵';
  if (e === 'FORGE') return '⚒️';
  if (e === 'NEOFORGE') return '🦊';
  if (e === 'QUILT') return '🧶';
  if (e === 'PAPER') return '📄';
  if (e === 'SPONGEVANILLA') return '🧽';
  return '🟩';
}

const MC_ITEMS = [
  ['minecraft:diamond', '💎', 'Diamond'],
  ['minecraft:diamond_sword', '⚔️', 'Diamond Sword'],
  ['minecraft:diamond_pickaxe', '⛏️', 'Diamond Pickaxe'],
  ['minecraft:diamond_axe', '🪓', 'Diamond Axe'],
  ['minecraft:diamond_chestplate', '🛡️', 'Diamond Chestplate'],
  ['minecraft:netherite_ingot', '⬛', 'Netherite Ingot'],
  ['minecraft:netherite_sword', '🗡️', 'Netherite Sword'],
  ['minecraft:netherite_pickaxe', '⛏️', 'Netherite Pickaxe'],
  ['minecraft:iron_ingot', '⛓️', 'Iron Ingot'],
  ['minecraft:gold_ingot', '🪙', 'Gold Ingot'],
  ['minecraft:emerald', '🟢', 'Emerald'],
  ['minecraft:golden_apple', '🍎', 'Golden Apple'],
  ['minecraft:enchanted_golden_apple', '🌟', 'Enchanted Golden Apple'],
  ['minecraft:bread', '🍞', 'Bread'],
  ['minecraft:cooked_beef', '🥩', 'Steak'],
  ['minecraft:torch', '🔥', 'Torch'],
  ['minecraft:oak_log', '🪵', 'Oak Log'],
  ['minecraft:cobblestone', '🧱', 'Cobblestone'],
  ['minecraft:shield', '🛡️', 'Shield'],
  ['minecraft:bow', '🏹', 'Bow'],
  ['minecraft:arrow', '➶', 'Arrow'],
  ['minecraft:elytra', '🪽', 'Elytra'],
  ['minecraft:firework_rocket', '🚀', 'Firework Rocket'],
  ['minecraft:ender_pearl', '🔮', 'Ender Pearl'],
  ['minecraft:experience_bottle', '✨', 'Bottle o\' Enchanting'],
  ['minecraft:totem_of_undying', '🗿', 'Totem of Undying'],
  ['minecraft:water_bucket', '🪣', 'Water Bucket'],
  ['minecraft:lava_bucket', '🌋', 'Lava Bucket'],
  ['minecraft:compass', '🧭', 'Compass'],
  ['minecraft:white_bed', '🛏️', 'Bed'],
  ['minecraft:chest', '🧰', 'Chest'],
  ['minecraft:crafting_table', '🔨', 'Crafting Table'],
  ['minecraft:obsidian', '🟪', 'Obsidian'],
  ['minecraft:shulker_box', '📦', 'Shulker Box'],
  ['minecraft:nether_star', '⭐', 'Nether Star'],
  ['minecraft:apple', '🍏', 'Apple'],
  ['minecraft:coal', '⚫', 'Coal'],
  ['minecraft:redstone', '🔴', 'Redstone'],
  ['minecraft:lapis_lazuli', '🔵', 'Lapis Lazuli'],
  ['minecraft:wheat', '🌾', 'Wheat'],
];

function findMcItem(id) {
  const clean = String(id || '').trim().toLowerCase();
  return MC_ITEMS.find(([k]) => k === clean || k === `minecraft:${clean}`);
}

function renderServers() {
  const running = fleet.filter(s => s.container_status === 'running').length;
  const totalRam = fleet.reduce((acc, s) => acc + (s.spec.memory_mb || 0), 0) / 1024;
  $('#stats').innerHTML = `
    <div class="stat-card"><small>Total servers</small><strong>${fleet.length}<span>worlds</span></strong></div>
    <div class="stat-card"><small>Online now</small><strong>${running}<span>running</span></strong></div>
    <div class="stat-card"><small>Allocated memory</small><strong>${totalRam.toFixed(1)}<span>GiB RAM</span></strong></div>
  `;

  if (!fleet.length) {
    $('#servers-grid').innerHTML = `
      <div class="empty-state">
        <h2>No servers yet</h2>
        <p class="hint">Click <strong>Create server</strong> in the navigation bar to provision your first world.</p>
      </div>`;
    $('#server-detail').hidden = true;
    selected = null;
    return;
  }

  const q = ($('#server-search')?.value || '').trim().toLowerCase();
  const visibleFleet = q ? fleet.filter(s => {
    const mods = (s.resolved_mods || []).map(m => `${m.name || ''} ${m.filename || ''}`).join(' ');
    const ports = (s.spec.ports || []).map(p => `${p.host} ${p.target} ${p.protocol}`).join(' ');
    const hay = [
      s.id, s.spec.name, s.spec.engine, s.spec.version, `java ${s.spec.java}`,
      (s.spec.tags || []).join(' '), mods, ports, s.container_status, s.state,
    ].join(' ').toLowerCase();
    return hay.includes(q);
  }) : fleet;

  if (!visibleFleet.length) {
    $('#servers-grid').innerHTML = `<div class="empty-state"><h2>No matching servers</h2><p class="hint">Try clearing your search filter.</p></div>`;
    return;
  }

  $('#servers-grid').innerHTML = visibleFleet.map(s => {
    const port = s.spec.ports.find(p => p.target === 25565 && p.protocol === 'tcp')?.host ?? '—';
    const badgeCls = s.state.startsWith('error') ? 'error' : (s.container_status === 'running' ? 'running' : '');
    const selCls = selected === s.id ? 'selected' : '';
    return `
      <article class="server-card ${selCls}" data-card-color="${esc(s.spec.card_color || '')}" data-tag-color="${esc(s.spec.tag_color || '')}">
        <div class="server-card-top">
          <span class="status-badge ${badgeCls}">${esc(s.container_status)}</span>
          <span class="hint">${esc(s.state)}</span>
        </div>
        <div>
          <h3>${engineIcon(s.spec.engine)} ${esc(s.spec.name)}</h3>
          <div class="server-meta">${esc(s.spec.engine)} · ${esc(s.spec.version)} · Java ${esc(s.spec.java)}</div>
          ${(s.spec.tags || []).length ? `<div class="server-tags">${s.spec.tags.map(t => `<span class="server-tag">${esc(t)}</span>`).join('')}</div>` : ''}
        </div>
        <div class="metrics-row">
          <span>${(s.spec.memory_mb / 1024).toFixed(1)} GiB RAM</span>
          <span>${esc(s.spec.cpus)} CPU</span>
          <span>${s.spec.storage === 'fixed' ? esc(s.spec.storage_gb) + ' GiB Fixed' : 'Dynamic'}</span>
        </div>
        <div class="server-card-foot">
          <code>:${esc(port)}</code>
          <div class="row-gap">
            ${s.join?.has_modpack ? `<a class="btn sm" href="${esc(s.join.modpack_url)}" title="Download Player Pack (.zip) with engine installer + client mods">⇩ Modpack</a>` : ''}
            <button type="button" class="btn sm manage-btn" data-id="${esc(s.id)}">Manage</button>
          </div>
        </div>
      </article>
    `;
  }).join('');

  $$('#servers-grid .server-card').forEach(card => {
    const cc = card.dataset.cardColor;
    if (cc && /^#[0-9a-f]{6}$/i.test(cc)) {
      const n = parseInt(cc.slice(1), 16);
      const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
      const isGlass = document.documentElement.getAttribute('data-theme') === 'glass';
      const fg = contrastTextFor(cc);
      card.style.borderColor = cc;
      card.style.background = isGlass
        ? `linear-gradient(155deg, rgba(${r},${g},${b},0.34) 0%, rgba(${r},${g},${b},0.46) 100%)`
        : cc;
      card.style.boxShadow = `0 0 0 1px ${cc}66, 0 10px 28px ${cc}28`;
      const isBright = fg === '#0a0a0a';
      if (!isGlass) {
        card.style.color = fg;
        card.style.setProperty('--text', fg);
        card.style.setProperty('--muted', isBright ? 'rgba(10,10,10,0.72)' : 'rgba(248,250,252,0.80)');
      } else {
        card.style.color = '#f8fafc';
        card.style.setProperty('--text', '#f8fafc');
        card.style.setProperty('--muted', 'rgba(248,250,252,0.84)');
      }
      card.querySelectorAll('.btn').forEach(btn => {
        btn.style.background = !isGlass && isBright ? 'rgba(0,0,0,0.82)' : 'rgba(0,0,0,0.45)';
        btn.style.color = '#f8fafc';
        btn.style.borderColor = !isGlass && isBright ? 'rgba(0,0,0,0.9)' : 'rgba(255,255,255,0.28)';
      });
      card.querySelectorAll('.status-badge.running').forEach(b => {
        b.style.background = !isGlass && isBright ? 'rgba(0,0,0,0.82)' : '';
        b.style.color = !isGlass && isBright ? '#4ade80' : '';
      });
      card.querySelectorAll('.server-tag').forEach(t => {
        t.style.borderColor = !isGlass && isBright ? 'rgba(0,0,0,0.28)' : 'rgba(255,255,255,0.28)';
      });
    }
    const tc = card.dataset.tagColor;
    if (tc && /^#[0-9a-f]{6}$/i.test(tc)) {
      card.querySelectorAll('.server-tag').forEach(el => {
        el.style.backgroundColor = tc;
        el.style.borderColor = tc;
        el.style.color = contrastTextFor(tc);
      });
    }
  });

  $$('.manage-btn').forEach(btn => {
    btn.onclick = () => {
      selected = btn.dataset.id;
      detailTab = 'overview';
      currentPath = '.';
      renderServers();
      renderDetail();
      $('#server-detail').scrollIntoView({ behavior: 'smooth' });
    };
  });

  if (selected) {
    const exists = fleet.some(s => s.id === selected);
    if (!exists) {
      selected = null;
      $('#server-detail').hidden = true;
      stopConsolePoll();
    } else if (detailTab === 'overview') {
      const sCur = fleet.find(i => i.id === selected);
      if (sCur) updateOverviewInPlace(sCur);
    }
  }
}

async function renderDetail() {
  stopConsolePoll();
  const s = fleet.find(item => item.id === selected);
  const panel = $('#server-detail');
  if (!s) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  panel.innerHTML = `
    <div class="row-between">
      <div>
        <div class="hint" id="detail-status-line">Server ID: <code>${esc(s.id)}</code> · ${esc(s.state)} · ${esc(s.container_status)}</div>
        <h2>${engineIcon(s.spec.engine)} ${esc(s.spec.name)}</h2>
      </div>
      <div class="row-gap">
        <button type="button" class="btn sm srv-act" data-act="start">Start</button>
        <button type="button" class="btn sm srv-act" data-act="stop" title="Stops game gracefully; SFTP stays running">Stop (game)</button>
        <button type="button" class="btn sm danger srv-act" data-act="kill" title="Force kills game container immediately">Force stop</button>
        <button type="button" class="btn sm srv-act" data-act="restart">Restart</button>
        <button type="button" class="btn sm srv-act" data-act="backup">Backup</button>
        ${s.state.startsWith('error') ? '<button type="button" class="btn sm primary srv-act" data-act="retry">Retry</button>' : ''}
      </div>
    </div>
    <nav class="detail-tabs">
      ${['overview', 'monitoring', 'map', 'cctv', 'actions', 'mods', 'console', 'files', 'players', 'access', 'backups', 'settings'].map(t =>
        `<button type="button" class="detail-tab ${detailTab === t ? 'selected' : ''}" data-tab="${t}">${t === 'cctv' ? 'CCTV' : t[0].toUpperCase() + t.slice(1)}</button>`
      ).join('')}
    </nav>
    <div id="detail-body"></div>
  `;

  $$('.srv-act').forEach(btn => {
    btn.onclick = async () => {
      btn.disabled = true;
      try {
        await api(`/servers/${s.id}/actions/${btn.dataset.act}`, { method: 'POST' });
        notice(`Action queued: ${btn.dataset.act}`);
        await refreshCurrentView();
        setTimeout(() => { if (authed && route === 'servers') refreshCurrentView(); }, 1500);
        setTimeout(() => { if (authed && route === 'servers') refreshCurrentView(); }, 3500);
      } catch (err) {
        notice(err.message, true);
        btn.disabled = false;
      }
    };
  });

  $$('.detail-tab').forEach(btn => {
    btn.onclick = () => {
      detailTab = btn.dataset.tab;
      renderDetail();
    };
  });

  const body = $('#detail-body');
  try {
    if (detailTab === 'overview') await renderTabOverview(s, body);
    else if (detailTab === 'monitoring') await renderTabMonitoring(s, body);
    else if (detailTab === 'map') await renderTabMap(s, body);
    else if (detailTab === 'cctv') await renderTabCctv(s, body);
    else if (detailTab === 'actions') await renderTabActions(s, body);
    else if (detailTab === 'mods') await renderTabMods(s, body);
    else if (detailTab === 'console') await renderTabConsole(s, body);
    else if (detailTab === 'files') await renderTabFiles(s, body);
    else if (detailTab === 'players') await renderTabPlayers(s, body);
    else if (detailTab === 'access') renderTabAccess(s, body);
    else if (detailTab === 'backups') await renderTabBackups(s, body);
    else if (detailTab === 'settings') await renderTabServerSettings(s, body);
  } catch (err) {
    notice(err.message, true);
  }
}

async function updateOverviewInPlace(s) {
  const statusEl = $('#detail-status-line');
  if (statusEl) {
    statusEl.innerHTML = `Server ID: <code>${esc(s.id)}</code> · ${esc(s.state)} · ${esc(s.container_status)}`;
  }
  const logEl = $('#overview-logs');
  if (!logEl) return;
  try {
    const out = await api(`/servers/${s.id}/logs?tail=120`);
    const next = out.logs || 'No logs yet.';
    if (logEl.textContent !== next) {
      const atBottom = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 40;
      logEl.textContent = next;
      if (atBottom) logEl.scrollTop = logEl.scrollHeight;
    }
  } catch {
    if (logEl.textContent === 'Loading…') {
      logEl.textContent = 'Logs will appear once the game container starts.';
    }
  }
}

function describePort(target, protocol) {
  const p = Number(target);
  const proto = String(protocol || 'tcp').toLowerCase();
  if (p === 25565 && proto === 'tcp') return 'Minecraft Java — main game traffic';
  if (p === 25565 && proto === 'udp') return 'Minecraft Query — server list / status';
  if (p === 24454 && proto === 'udp') return 'Simple Voice Chat — proximity voice';
  if (p >= 19132 && p <= 19135 && proto === 'udp') return 'Bedrock / GeyserMC — crossplay';
  if (p === 25575 && proto === 'tcp') return 'RCON — remote console';
  if (p === 8100 && proto === 'tcp') return 'BlueMap — web map';
  if (p === 8123 && proto === 'tcp') return 'Dynmap — web map';
  if (p >= 2022 && p <= 2031 && proto === 'tcp') return 'SFTP — file transfer';
  return 'Custom / mod port';
}

async function renderTabOverview(s, body) {
  const sftpDesc = (s.spec.sftp_key || s.spec.has_sftp_password)
    ? `${s.spec.sftp_user || 'minecraft'} · port ${s.spec.sftp_port} (${s.spec.sftp_key ? 'SSH key' : ''}${s.spec.sftp_key && s.spec.has_sftp_password ? ' + ' : ''}${s.spec.has_sftp_password ? 'password' : ''})`
    : 'Not configured';
  const packJars = s.join?.modpack_jars || [];
  const inst = s.join?.installer;
  const modpackParts = [];
  if (s.join?.has_modpack) {
    const labelSuffix = `${inst ? 'Installer + ' : ''}${packJars.length} JAR${packJars.length === 1 ? '' : 's'}`;
    modpackParts.push(`<a class="btn primary sm" href="${esc(s.join.modpack_url)}">⇩ Download Player Pack (.zip) (${labelSuffix})</a>`);
  }
  if (inst && inst.url) {
    modpackParts.push(`<a class="btn sm" href="${esc(inst.url)}">⚙ ${esc(inst.label)}</a>`);
  }
  for (const j of (s.join?.client_jars || [])) {
    modpackParts.push(`<a class="btn sm" href="/downloads/${encodeURIComponent(j)}">${esc(j)}</a>`);
  }
  const modpackSection = modpackParts.length
    ? `<div class="row-gap">${modpackParts.join(' ')}</div>`
    : '<span class="hint">None required</span>';
  body.innerHTML = `
    <div class="row-between monitor-jump">
      <span class="hint">Live CPU, RAM, disk, network, tick/frame and ticket latency graphs.</span>
      <button type="button" class="btn sm" id="ov-monitoring">Open live monitoring →</button>
    </div>
    <div class="kv-grid">
      <div class="kv-box"><small>Join address</small><strong><code>${esc(s.join?.address || '')}</code></strong></div>
      <div class="kv-box"><small>Client authentication</small><strong>${s.spec.require_mod ? 'Whitelist + MinePanel mod' : 'Mojang online + whitelist'}</strong></div>
      <div class="kv-box"><small>Player modpack &amp; client JARs</small><div>${modpackSection}</div></div>
      <div class="kv-box"><small>Network &amp; SFTP</small><strong><code>mp-${esc(s.id)}</code> · ${esc(sftpDesc)}</strong></div>
      <div class="kv-box"><small>Published ports</small><div class="stack">${s.spec.ports.map(p =>
        `<div><strong><code>${esc(p.host)}→${esc(p.target)}/${esc(p.protocol)}</code></strong> <span class="hint">${esc(describePort(p.target, p.protocol))}</span></div>`
      ).join('')}</div></div>
      <div class="kv-box"><small>Storage</small><strong>${s.spec.storage === 'fixed' ? `Fixed (${esc(s.spec.fixed_slot)}, ${esc(s.spec.storage_gb)} GiB)` : 'Dynamic'}</strong></div>
    </div>
    <h3>Recent logs</h3>
    <pre class="log-box" id="overview-logs">Loading…</pre>
  `;
  const ovMon = $('#ov-monitoring');
  if (ovMon) ovMon.onclick = () => { detailTab = 'monitoring'; renderDetail(); };
  try {
    const out = await api(`/servers/${s.id}/logs?tail=120`);
    const el = $('#overview-logs');
    if (el) {
      el.textContent = out.logs || 'No logs yet.';
      el.scrollTop = el.scrollHeight;
    }
  } catch {
    const el = $('#overview-logs');
    if (el) el.textContent = 'Logs will appear once the game container starts.';
  }
}

/* ---------- Monitoring (pure SVG, CSP-safe: no inline styles) ---------- */

function fmtRate(bps) {
  const n = Number(bps || 0);
  if (n >= 1024 ** 2) return (n / 1024 ** 2).toFixed(2) + ' MiB/s';
  if (n >= 1024) return (n / 1024).toFixed(1) + ' KiB/s';
  return n.toFixed(0) + ' B/s';
}

function fmtMs(v) {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  return (n >= 100 ? n.toFixed(0) : n >= 10 ? n.toFixed(1) : n.toFixed(2)) + ' ms';
}

function fmtClock(t) {
  const d = new Date(t * 1000);
  return d.toTimeString().slice(0, 8);
}

function buildSvgChart({ points, series, yMax, yFmt, threshold, windowSec }) {
  const W = 520, H = 170, L = 56, R = 510, T = 12, B = 140;
  const pw = R - L, ph = B - T;
  const now = points.length ? points[points.length - 1].t : Date.now() / 1000;
  const t0 = now - windowSec;
  let max = yMax;
  if (!max) {
    max = 0;
    for (const sr of series) for (const p of points) { const v = p[sr.key]; if (v != null && v > max) max = v; }
    max = max > 0 ? max * 1.25 : 1;
  }
  const x = t => L + Math.max(0, Math.min(1, (t - t0) / windowSec)) * pw;
  const y = v => B - Math.max(0, Math.min(1, v / max)) * ph;
  let svg = `<svg class="metric-svg" viewBox="0 0 ${W} ${H}" role="img">`;
  for (const f of [0, 0.5, 1]) {
    const gy = (B - f * ph).toFixed(1);
    svg += `<line class="chart-grid" x1="${L}" y1="${gy}" x2="${R}" y2="${gy}"/>`;
    svg += `<text class="chart-axis-text" x="${L - 6}" y="${(Number(gy) + 3).toFixed(1)}" text-anchor="end">${esc(yFmt(max * f))}</text>`;
  }
  const labels = [[L, t0, 'start'], [L + pw / 2, t0 + windowSec / 2, 'middle'], [R, now, 'end']];
  for (const [lx, lt, anchor] of labels) {
    svg += `<text class="chart-axis-text" x="${lx}" y="${H - 12}" text-anchor="${anchor}">${esc(fmtClock(lt))}</text>`;
  }
  if (threshold && threshold.value <= max) {
    const ty = y(threshold.value).toFixed(1);
    svg += `<line class="chart-thresh-danger" x1="${L}" y1="${ty}" x2="${R}" y2="${ty}"/>`;
    svg += `<text class="chart-thresh-text" x="${R - 4}" y="${(Number(ty) - 4).toFixed(1)}" text-anchor="end">${esc(threshold.label)}</text>`;
  }
  for (const sr of series) {
    const pts = points.filter(p => p[sr.key] != null && p.t >= t0);
    if (!pts.length) continue;
    if (pts.length === 1) {
      const py = y(pts[0][sr.key]).toFixed(1);
      svg += `<line class="${sr.line}" x1="${(R - 24)}" y1="${py}" x2="${R}" y2="${py}"/>`;
      svg += `<circle class="${sr.dot || 'chart-dot'}" cx="${R}" cy="${py}" r="3.5"/>`;
      continue;
    }
    const coords = pts.map(p => `${x(p.t).toFixed(1)},${y(p[sr.key]).toFixed(1)}`);
    if (sr.area) {
      svg += `<path class="${sr.area}" d="M${x(pts[0].t).toFixed(1)},${B} L${coords.join(' L')} L${x(pts[pts.length - 1].t).toFixed(1)},${B} Z"/>`;
    }
    svg += `<polyline class="${sr.line}" points="${coords.join(' ')}"/>`;
    const last = pts[pts.length - 1];
    svg += `<circle class="${sr.dot || 'chart-dot'}" cx="${x(last.t).toFixed(1)}" cy="${y(last[sr.key]).toFixed(1)}" r="3"/>`;
  }
  return svg + '</svg>';
}

function seriesStats(points, key) {
  const vals = points.map(p => p[key]).filter(v => v != null);
  if (!vals.length) return { avg: null, peak: null };
  return { avg: vals.reduce((a, b) => a + b, 0) / vals.length, peak: Math.max(...vals) };
}

function chartCard(id, title, legend) {
  return `
    <article class="chart-card">
      <div class="chart-head">
        <h4>${esc(title)}</h4>
        <div class="chart-legend">${legend.map(([cls, label]) => `<span><i class="legend-dot ${cls}"></i>${esc(label)}</span>`).join('')}</div>
      </div>
      <div id="${id}-extra"></div>
      <div id="${id}" class="chart-body"></div>
      <div id="${id}-foot" class="chart-foot"></div>
    </article>`;
}

async function renderTabMonitoring(s, body) {
  body.innerHTML = `
    <div class="monitor-toolbar">
      <span id="mon-status" class="hint">Loading telemetry…</span>
      <div class="row-gap">
        <div class="seg-group">
          ${[[300, '5m'], [900, '15m'], [1800, '30m']].map(([w, l]) =>
            `<button type="button" class="btn sm mon-win ${metricsWindow === w ? 'primary' : ''}" data-win="${w}">${l}</button>`).join('')}
        </div>
        <button type="button" class="btn sm" id="mon-refresh">Refresh</button>
      </div>
    </div>
    <div class="monitor-kpi-grid" id="mon-kpis"></div>
    <div class="monitor-charts-grid">
      ${chartCard('ch-cpu', 'CPU usage (% of allocated cores)', [['lg-primary', 'CPU']])}
      ${chartCard('ch-mem', 'RAM usage', [['lg-green', 'Working set']])}
      ${chartCard('ch-disk', 'Disk capacity & block I/O', [['lg-blue', 'Read'], ['lg-amber', 'Write']])}
      ${chartCard('ch-net', 'Network throughput', [['lg-green', 'RX ↓'], ['lg-blue', 'TX ↑']])}
      ${chartCard('ch-tick', 'Tick & frame latency', [['lg-primary', 'Avg tick (MSPT)'], ['lg-amber', 'P95 spike']])}
      ${chartCard('ch-lat', 'Ticket & ping latency', [['lg-blue', 'Ping / probe'], ['lg-green', 'Auth ticket']])}
    </div>
  `;

  $$('.mon-win').forEach(btn => {
    btn.onclick = () => {
      metricsWindow = Number(btn.dataset.win);
      $$('.mon-win').forEach(b => b.classList.toggle('primary', b === btn));
      pull();
    };
  });
  $('#mon-refresh').onclick = () => pull();

  const setHtml = (sel, html) => { const el = $(sel); if (el) el.innerHTML = html; };

  function kpi(label, value, sub) {
    return `<div class="monitor-kpi"><small>${esc(label)}</small><strong>${esc(value)}</strong><span class="hint">${esc(sub)}</span></div>`;
  }

  async function pull() {
    let m;
    try {
      m = await api(`/servers/${s.id}/metrics?window=${metricsWindow}`);
    } catch (err) {
      setHtml('#mon-status', `<span class="text-danger">${esc(err.message)}</span>`);
      return;
    }
    if (!$('#mon-kpis')) return;
    const pts = m.points || [];
    const L = m.latest || {};
    const lim = m.limits || {};
    const running = m.status === 'running';
    const tk = m.auth_tickets || {};
    $('#mon-status').innerHTML = running
      ? `<span class="live-dot"></span> Live telemetry · ${esc(m.interval || 3)}s interval · ${pts.length} samples`
      : `Server ${esc(m.status)} — start the server to collect live CPU, RAM, network and tick telemetry.`;

    const memLimit = lim.memory_bytes || 1;
    const diskUsed = L.disk_bytes ?? lim.disk_used_bytes ?? 0;
    setHtml('#mon-kpis', [
      kpi('CPU load', running ? `${(L.cpu_pct ?? 0).toFixed(1)}%` : '—', running ? `${(L.cpu_cores ?? 0).toFixed(2)} / ${lim.cpus} cores` : `${lim.cpus} cores allocated`),
      kpi('RAM usage', running ? fmtBytes(L.mem_bytes) : '—', `${running ? (L.mem_pct ?? 0).toFixed(1) + '% of ' : 'limit '}${fmtBytes(memLimit)}`),
      kpi('Disk & I/O', fmtBytes(diskUsed), running ? `R ${fmtRate(L.disk_r_bps)} · W ${fmtRate(L.disk_w_bps)}` : `of ${fmtBytes(lim.disk_bytes)}`),
      kpi('Network', running ? `↓ ${fmtRate(L.net_rx_bps)}` : '—', running ? `↑ ${fmtRate(L.net_tx_bps)}` : 'No traffic'),
      kpi('Tick / frame', running ? fmtMs(L.tick_avg_ms) : '—', running ? `P95 ${fmtMs(L.tick_p95_ms)} · ${L.tps != null ? L.tps.toFixed(1) : '—'} TPS` : 'Budget 50 ms (20 TPS)'),
      kpi('Ticket & ping', running ? fmtMs(L.ping_ms) : '—', `Ticket ${fmtMs(tk.redeem_ms ?? tk.last_ms)} · ${tk.count || 0} auths`),
    ].join(''));

    const win = m.window || metricsWindow;
    const pctFmt = v => `${v.toFixed(0)}%`;
    const byteFmt = v => fmtBytes(v).replace(' ', '');
    const rateFmt = v => fmtRate(v).replace(' ', '');
    const msFmt = v => (v >= 10 ? v.toFixed(0) : v.toFixed(1)) + 'ms';

    const cpu = seriesStats(pts, 'cpu_pct');
    setHtml('#ch-cpu', buildSvgChart({ points: pts, windowSec: win, yMax: 100, yFmt: pctFmt,
      series: [{ key: 'cpu_pct', line: 'chart-line-primary', area: 'chart-area-primary' }] }));
    setHtml('#ch-cpu-foot', `<span>Avg ${cpu.avg != null ? cpu.avg.toFixed(1) + '%' : '—'}</span><span>Peak ${cpu.peak != null ? cpu.peak.toFixed(1) + '%' : '—'}</span><span>Throttled periods ${esc(L.throttled ?? '—')}</span>`);

    const mem = seriesStats(pts, 'mem_bytes');
    setHtml('#ch-mem', buildSvgChart({ points: pts, windowSec: win, yMax: memLimit, yFmt: byteFmt,
      series: [{ key: 'mem_bytes', line: 'chart-line-green', area: 'chart-area-green', dot: 'chart-dot-green' }] }));
    setHtml('#ch-mem-foot', `<span>Working set ${running ? fmtBytes(L.mem_bytes) : '—'}</span><span>Peak ${mem.peak != null ? fmtBytes(mem.peak) : '—'}</span><span>Limit ${fmtBytes(memLimit)}</span>`);

    const diskPct = lim.disk_bytes ? Math.min(100, diskUsed / lim.disk_bytes * 100) : 0;
    setHtml('#ch-disk-extra', `
      <div class="meter-wrap">
        <svg class="meter-svg" viewBox="0 0 400 8" preserveAspectRatio="none"><rect class="meter-track" x="0" y="0" width="400" height="8" rx="4"/><rect class="meter-fill ${diskPct > 90 ? 'danger' : diskPct > 75 ? 'warn' : ''}" x="0" y="0" width="${(diskPct * 4).toFixed(1)}" height="8" rx="4"/></svg>
        <span class="hint">${fmtBytes(diskUsed)} of ${fmtBytes(lim.disk_bytes)} (${diskPct.toFixed(1)}%) · ${esc(lim.storage_mode === 'fixed' ? 'fixed volume' : 'dynamic, host disk')}</span>
      </div>`);
    setHtml('#ch-disk', buildSvgChart({ points: pts, windowSec: win, yFmt: rateFmt,
      series: [{ key: 'disk_r_bps', line: 'chart-line-blue', dot: 'chart-dot-blue' }, { key: 'disk_w_bps', line: 'chart-line-amber', dot: 'chart-dot-amber' }] }));
    const dw = seriesStats(pts, 'disk_w_bps');
    setHtml('#ch-disk-foot', `<span>Read ${running ? fmtRate(L.disk_r_bps) : '—'}</span><span>Write ${running ? fmtRate(L.disk_w_bps) : '—'}</span><span>Peak write ${dw.peak != null ? fmtRate(dw.peak) : '—'}</span>`);

    setHtml('#ch-net', buildSvgChart({ points: pts, windowSec: win, yFmt: rateFmt,
      series: [{ key: 'net_rx_bps', line: 'chart-line-green', dot: 'chart-dot-green' }, { key: 'net_tx_bps', line: 'chart-line-blue', dot: 'chart-dot-blue' }] }));
    setHtml('#ch-net-foot', `<span>Total RX ${running ? fmtBytes(L.net_rx_total) : '—'}</span><span>Total TX ${running ? fmtBytes(L.net_tx_total) : '—'}</span><span>Players ${L.players_online ?? '—'}${L.players_max != null ? ' / ' + L.players_max : ''}</span>`);

    const tickPeak = Math.max(seriesStats(pts, 'tick_p95_ms').peak || 0, seriesStats(pts, 'tick_avg_ms').peak || 0);
    const tickMax = tickPeak > 20 ? Math.max(60, tickPeak * 1.2) : Math.max(5, tickPeak * 1.4);
    setHtml('#ch-tick', buildSvgChart({ points: pts, windowSec: win, yMax: tickMax, yFmt: msFmt,
      threshold: { value: 50, label: '50 ms budget (20 TPS)' },
      series: [{ key: 'tick_avg_ms', line: 'chart-line-primary', area: 'chart-area-primary' }, { key: 'tick_p95_ms', line: 'chart-line-amber', dot: 'chart-dot-amber' }] }));
    setHtml('#ch-tick-foot', `<span>TPS ${L.tps != null ? L.tps.toFixed(1) : '—'}</span><span>P50 ${fmtMs(L.tick_p50_ms)}</span><span>P99 ${fmtMs(L.tick_p99_ms)}</span><span>Budget 50 ms</span>`);

    setHtml('#ch-lat', buildSvgChart({ points: pts, windowSec: win, yFmt: msFmt,
      series: [{ key: 'ping_ms', line: 'chart-line-blue', dot: 'chart-dot-blue' }, { key: 'ticket_ms', line: 'chart-line-green', dot: 'chart-dot-green' }] }));
    setHtml('#ch-lat-foot', `<span>Ticket verify ${fmtMs(tk.redeem_ms)}</span><span>Login + issue ${fmtMs(tk.login_ms)}</span><span>Avg ticket ${fmtMs(tk.avg_ms)}</span><span>RCON RTT ${fmtMs(L.rcon_ms)}</span>`);

    // Attach mouse-following hover tooltip bubble to every chart
    const tip = $('#chart-tooltip') || (() => {
      const el = document.createElement('div');
      el.id = 'chart-tooltip';
      el.className = 'chart-tooltip';
      el.hidden = true;
      document.body.append(el);
      return el;
    })();
    const configs = [
      ['#ch-cpu', [{ key: 'cpu_pct', label: 'CPU', fmt: v => `${v.toFixed(1)}%` }]],
      ['#ch-mem', [{ key: 'mem_bytes', label: 'RAM', fmt: fmtBytes }]],
      ['#ch-disk', [{ key: 'disk_r_bps', label: 'Read', fmt: fmtRate }, { key: 'disk_w_bps', label: 'Write', fmt: fmtRate }]],
      ['#ch-net', [{ key: 'net_rx_bps', label: 'RX ↓', fmt: fmtRate }, { key: 'net_tx_bps', label: 'TX ↑', fmt: fmtRate }]],
      ['#ch-tick', [{ key: 'tick_avg_ms', label: 'Avg tick', fmt: fmtMs }, { key: 'tick_p95_ms', label: 'P95 spike', fmt: fmtMs }]],
      ['#ch-lat', [{ key: 'ping_ms', label: 'Ping / probe', fmt: fmtMs }, { key: 'ticket_ms', label: 'Auth ticket', fmt: fmtMs }]],
    ];
    const nowT = pts.length ? pts[pts.length - 1].t : Date.now() / 1000;
    const t0 = nowT - win;
    for (const [sel, defs] of configs) {
      const box = $(sel);
      if (!box) continue;
      const svgEl = box.querySelector('svg');
      if (!svgEl || !pts.length) continue;
      svgEl.onmousemove = ev => {
        const rect = svgEl.getBoundingClientRect();
        const vx = ((ev.clientX - rect.left) / rect.width) * 520;
        const frac = Math.max(0, Math.min(1, (vx - 56) / (510 - 56)));
        const targetT = t0 + frac * win;
        let best = pts[0], bestD = Math.abs(pts[0].t - targetT);
        for (const p of pts) {
          const d = Math.abs(p.t - targetT);
          if (d < bestD) { best = p; bestD = d; }
        }
        const lines = [`<strong>${esc(fmtClock(best.t))}</strong>`];
        for (const d of defs) {
          const val = best[d.key];
          lines.push(`${esc(d.label)}: ${val != null ? esc(d.fmt(val)) : '—'}`);
        }
        tip.innerHTML = lines.join('<br>');
        tip.hidden = false;
        const offsetX = ev.clientX + 16 + tip.offsetWidth > window.innerWidth ? -tip.offsetWidth - 14 : 14;
        tip.style.left = `${ev.clientX + offsetX}px`;
        tip.style.top = `${Math.max(8, ev.clientY - 12)}px`;
        let ch = svgEl.querySelector('.chart-crosshair');
        if (!ch) {
          ch = document.createElementNS('http://www.w3.org/2000/svg', 'line');
          ch.setAttribute('class', 'chart-crosshair');
          ch.setAttribute('y1', '12');
          ch.setAttribute('y2', '140');
          svgEl.appendChild(ch);
        }
        const cx = (56 + Math.max(0, Math.min(1, (best.t - t0) / win)) * (510 - 56)).toFixed(1);
        ch.setAttribute('x1', cx);
        ch.setAttribute('x2', cx);
      };
      svgEl.onmouseleave = () => {
        tip.hidden = true;
        svgEl.querySelector('.chart-crosshair')?.remove();
      };
    }
  }

  await pull();
  if (metricsTimer) clearInterval(metricsTimer);
  metricsTimer = setInterval(pull, 3000);
}

async function renderTabMap(s, body) {
  body.innerHTML = `
    <div class="stack">
      <div class="row-between">
        <span class="hint">Live player positions &amp; 7-day coordinate log (auto-purged older than 7 days).</span>
        <div class="row-gap">
          <button type="button" class="btn sm primary" id="map-mode-2d">2D Terrain</button>
          <button type="button" class="btn sm" id="map-mode-3d">BlueMap 3D</button>
          <button type="button" class="btn sm" id="map-refresh">Refresh</button>
          <button type="button" class="btn sm danger" id="map-purge">Purge coord logs</button>
        </div>
      </div>
      <div class="grid-2">
        <div class="card stack">
          <div class="row-between">
            <h3>Live map</h3>
            <div class="row-gap">
              <button type="button" class="btn sm" id="map-zoom-out" title="Zoom out">−</button>
              <span class="hint" id="map-zoom-val">100%</span>
              <button type="button" class="btn sm" id="map-zoom-in" title="Zoom in">＋</button>
              <button type="button" class="btn sm" id="map-zoom-reset" title="Reset zoom">Reset</button>
            </div>
          </div>
          <div id="map-canvas-box">Loading…</div>
        </div>
        <div class="card stack">
          <h3>Players &amp; Quick actions</h3>
          <div id="map-players-list" class="stack"><p class="hint">Loading…</p></div>
          <div id="map-selected-box" class="inline-edit-box hidden"></div>
        </div>
      </div>
    </div>
  `;
  let selectedPlayer = null;
  let lastData = { players: [], history: [] };
  let mapZoom = 1;
  let mapCenter = null;

  const mode2d = $('#map-mode-2d');
  const mode3d = $('#map-mode-3d');
  if (mode2d && mode3d) {
    mode2d.onclick = () => {
      mode2d.classList.add('primary');
      mode3d.classList.remove('primary');
      renderMapCanvas(lastData);
    };
    mode3d.onclick = () => {
      mode3d.classList.add('primary');
      mode2d.classList.remove('primary');
      const box = $('#map-canvas-box');
      if (box) {
        const url = `/api/servers/${s.id}/bluemap/index.html`;
        box.innerHTML = `
          <div class="stack">
            <iframe class="cctv-iframe" src="${esc(url)}" title="BlueMap 3D" loading="lazy"></iframe>
            <span class="hint">Served directly through MinePanel (no extra ports or Docker containers required).</span>
          </div>`;
      }
    };
  }

  const cctvToggle = $('#cctv-toggle');
  if (cctvToggle) cctvToggle.onclick = () => {
    const wrap = $('#cctv-frame-wrap');
    if (!wrap) return;
    if (wrap.classList.contains('hidden')) {
      const url = ($('#cctv-url')?.value || '').trim();
      if (!/^https?:\/\//i.test(url)) { notice('Enter a valid http:// or https:// viewer URL', true); return; }
      wrap.innerHTML = `<iframe class="cctv-iframe" src="${esc(url)}" title="CCTV 3D Spectator View" loading="lazy"></iframe>`;
      wrap.classList.remove('hidden');
      cctvToggle.textContent = 'Close 3D View';
    } else {
      wrap.innerHTML = '';
      wrap.classList.add('hidden');
      cctvToggle.textContent = 'Open 3D View';
    }
  };

  function renderSelected(p) {
    const box = $('#map-selected-box');
    if (!box || !p) return;
    box.classList.remove('hidden');
    box.innerHTML = `
      <div class="stack">
        <div><strong>${esc(p.player)}</strong> <span class="hint">(${esc(p.dim)})</span></div>
        <div class="row-between">
          <code>X: ${p.x}  Y: ${p.y}  Z: ${p.z}</code>
          <div class="row-gap">
            <button type="button" class="btn sm" id="qa-copy-spectate" title="Teleport yourself to this player & focus the map on them">TP to player</button>
            <button type="button" class="btn sm" id="qa-focus-player">Zoom to player</button>
          </div>
        </div>
        <div id="qa-mc-inv" class="stack"><span class="hint">Loading inventory…</span></div>
        <div class="stack">
          <span class="hint">Give item <strong id="qa-item-preview">💎 Diamond</strong></span>
          <div class="cmd-input-wrap">
            <div id="qa-item-ac" class="cmd-ac" hidden></div>
            <input id="qa-item" placeholder="Search item (e.g. diamond, elytra, torch)" value="minecraft:diamond" autocomplete="off">
          </div>
          <div class="row-gap">
            <input id="qa-count" type="number" min="1" max="640" value="1">
            <button type="button" class="btn sm primary" id="qa-give">Give</button>
          </div>
        </div>
        <div class="stack">
          <div class="row-between">
            <span class="hint">Teleport</span>
            <select id="qa-tp-mode">
              <option value="coords">To coordinates</option>
              <option value="player">To player</option>
            </select>
          </div>
          <div id="qa-tp-coords" class="row-gap">
            <label>X<input id="qa-tp-x" type="number" step="0.1" value="${p.x}"></label>
            <label>Y<input id="qa-tp-y" type="number" step="0.1" value="${p.y}"></label>
            <label>Z<input id="qa-tp-z" type="number" step="0.1" value="${p.z}"></label>
          </div>
          <div id="qa-tp-player-wrap" class="hidden">
            <select id="qa-tp-target">
              ${(lastData.players || []).filter(o => o.player !== p.player).map(o =>
                `<option value="${esc(o.player)}">${esc(o.player)} (X:${o.x} Y:${o.y} Z:${o.z})</option>`
              ).join('') || '<option value="">No other players online</option>'}
            </select>
          </div>
          <div><button type="button" class="btn sm" id="qa-tp">Teleport ${esc(p.player)}</button></div>
        </div>
        <div class="row-gap">
          <input id="qa-kick-reason" placeholder="Kick reason" value="Kicked by admin">
          <button type="button" class="btn sm danger" id="qa-kick">Kick</button>
        </div>
      </div>
    `;
    const runQa = async payload => {
      try {
        const res = await api(`/servers/${s.id}/quick-action`, { method: 'POST', body: { player: p.player, ...payload } });
        notice(`Executed: ${res.command}${res.output ? ' — ' + res.output : ''}`);
      } catch (err) {
        notice(err.message, true);
      }
    };
    const specBtn = $('#qa-copy-spectate');
    if (specBtn) specBtn.onclick = async () => {
      let me = localStorage.getItem('mp_admin_mc_user') || '';
      if (!me) {
        me = (prompt('Your Minecraft username to teleport to ' + p.player + ':') || '').trim();
        if (!me) return;
        localStorage.setItem('mp_admin_mc_user', me);
      }
      specBtn.disabled = true;
      try {
        await api(`/servers/${s.id}/quick-action`, {
          method: 'POST',
          body: { player: me, action: 'tp', target: p.player },
        });
        notice(`Teleported ${me} → ${p.player}`);
        // Also focus the map on that player (both 2D and BlueMap 3D hash)
        mapCenter = { x: p.x, z: p.z };
        const bmFrame = $('#map-canvas-box iframe');
        if (bmFrame) {
          bmFrame.src = `/api/servers/${s.id}/bluemap/index.html#world:${Math.round(p.x)}:${Math.round(p.y)}:${Math.round(p.z)}:40:0:0.5:0:0:perspective`;
        } else {
          renderMapCanvas(lastData);
        }
      } catch (err) {
        notice(err.message, true);
      } finally {
        specBtn.disabled = false;
      }
    };
    const focusBtn = $('#qa-focus-player');
    api(`/servers/${s.id}/player/${encodeURIComponent(p.player)}/hud`).then(hud => {
      const invEl = $('#qa-mc-inv');
      if (invEl) invEl.innerHTML = renderMcHudHtml(hud, true);
    }).catch(() => {
      const invEl = $('#qa-mc-inv');
      if (invEl) invEl.innerHTML = '<span class="hint">Inventory unavailable.</span>';
    });
    if (focusBtn) {
      focusBtn.onclick = () => {
        const bmFrame = $('#map-canvas-box iframe');
        if (bmFrame) {
          bmFrame.src = `/api/servers/${s.id}/bluemap/index.html#world:${Math.round(p.x)}:${Math.round(p.y)}:${Math.round(p.z)}:40:0:0.5:0:0:perspective`;
          return;
        }
        mapCenter = { x: p.x, z: p.z };
        setZoom(2.5);
      };
    }
    $('#qa-give').onclick = () => runQa({ action: 'give', item: $('#qa-item').value.trim(), count: Number($('#qa-count').value || 1) });
    const qi = $('#qa-item');
    const qaAc = $('#qa-item-ac');
    const qp = $('#qa-item-preview');
    const updatePreview = val => {
      const hit = findMcItem(val);
      if (qp) qp.textContent = hit ? `${hit[1]} ${hit[2]}` : (val ? `📦 ${val}` : '');
    };
    if (qi && qaAc) {
      qi.oninput = () => {
        const term = qi.value.trim().toLowerCase();
        updatePreview(term);
        const matches = MC_ITEMS.filter(([id, , name]) =>
          !term || id.includes(term) || name.toLowerCase().includes(term)
        ).slice(0, 10);
        if (!matches.length || (matches.length === 1 && matches[0][0] === term)) { qaAc.hidden = true; return; }
        qaAc.innerHTML = matches.map(([id, icon, name]) =>
          `<button type="button" class="cmd-ac-item" data-id="${esc(id)}">${icon} ${esc(name)} <span class="hint">${esc(id)}</span></button>`
        ).join('');
        qaAc.hidden = false;
        qaAc.querySelectorAll('.cmd-ac-item').forEach(btn => {
          btn.onmousedown = ev => {
            ev.preventDefault();
            qi.value = btn.dataset.id;
            updatePreview(qi.value);
            qaAc.hidden = true;
            qi.focus();
          };
        });
      };
      qi.onfocus = () => qi.oninput();
      qi.onblur = () => setTimeout(() => { qaAc.hidden = true; }, 120);
    }
    const tpMode = $('#qa-tp-mode');
    if (tpMode) {
      tpMode.onchange = () => {
        const toPlayer = tpMode.value === 'player';
        $('#qa-tp-coords')?.classList.toggle('hidden', toPlayer);
        $('#qa-tp-player-wrap')?.classList.toggle('hidden', !toPlayer);
      };
    }
    $('#qa-tp').onclick = () => {
      if (tpMode && tpMode.value === 'player') {
        const tgt = ($('#qa-tp-target')?.value || '').trim();
        if (!tgt) { notice('No target player selected.', true); return; }
        runQa({ action: 'tp', target: tgt });
      } else {
        runQa({ action: 'tp', x: Number($('#qa-tp-x').value), y: Number($('#qa-tp-y').value), z: Number($('#qa-tp-z').value) });
      }
    };
    $('#qa-kick').onclick = () => runQa({ action: 'kick', reason: $('#qa-kick-reason').value.trim() });
  }

  async function loadMap() {
    try {
      lastData = await api(`/servers/${s.id}/map`);
    } catch (err) {
      notice(err.message, true);
      return;
    }
    const pts = lastData.players || [];
    const hist = lastData.history || [];
    const terrain = lastData.terrain || null;
    const allPts = pts.length ? pts : hist.slice(0, 100);
    const minX = terrain ? terrain.minX : (allPts.length ? Math.min(...allPts.map(p => p.x)) - 40 : -100);
    const maxX = terrain ? terrain.maxX : (allPts.length ? Math.max(...allPts.map(p => p.x)) + 40 : 100);
    const minZ = terrain ? terrain.minZ : (allPts.length ? Math.min(...allPts.map(p => p.z)) - 40 : -100);
    const maxZ = terrain ? terrain.maxZ : (allPts.length ? Math.max(...allPts.map(p => p.z)) + 40 : 100);
    const spanX = Math.max(20, maxX - minX);
    const spanZ = Math.max(20, maxZ - minZ);
    const sx = x => (24 + ((x - minX) / spanX) * 472).toFixed(1);
    const sz = z => (24 + ((z - minZ) / spanZ) * 292).toFixed(1);
    const terrainImg = terrain
      ? `<image href="/api/servers/${encodeURIComponent(s.id)}/map/terrain.png?t=${encodeURIComponent(terrain.updatedAt || Date.now())}" x="24" y="24" width="472" height="292" preserveAspectRatio="none"/>`
      : '';
    const trailSvg = hist.slice(0, 200).map(h => `<circle class="chart-dot-blue" cx="${sx(h.x)}" cy="${sz(h.z)}" r="1.8" opacity="0.35"/>`).join('');
    const liveSvg = pts.map(p => `
      <g class="map-player-dot" data-player="${esc(p.player)}">
        <circle class="chart-dot-green" cx="${sx(p.x)}" cy="${sz(p.z)}" r="5.5"/>
        <text class="chart-axis-text" x="${(Number(sx(p.x)) + 8).toFixed(1)}" y="${(Number(sz(p.z)) + 4).toFixed(1)}">${esc(p.player)}</text>
      </g>`).join('');
    const box = $('#map-canvas-box');
    if (box) {
      const vw = 520 / mapZoom;
      const vh = 340 / mapZoom;
      let cx = 260, cy = 170;
      if (mapCenter) {
        cx = Math.max(24, Math.min(496, Number(sx(mapCenter.x))));
        cy = Math.max(24, Math.min(316, Number(sz(mapCenter.z))));
      }
      const vx = Math.max(0, Math.min(520 - vw, cx - vw / 2));
      const vy = Math.max(0, Math.min(340 - vh, cy - vh / 2));
      const clampX = x => Math.max(24, Math.min(496, Number(sx(x))));
      const clampZ = z => Math.max(24, Math.min(316, Number(sz(z))));
      const markerSvg = pts.map(p => {
        const out = p.x < minX || p.x > maxX || p.z < minZ || p.z > maxZ;
        const cx = clampX(p.x).toFixed(1);
        const cz = clampZ(p.z).toFixed(1);
        return `<g class="map-player-dot" data-player="${esc(p.player)}">
          <circle class="${out ? 'chart-dot-amber' : 'chart-dot-green'}" cx="${cx}" cy="${cz}" r="6" stroke="#0a0a0a" stroke-width="1.5"/>
          <text class="chart-axis-text" x="${(Number(cx) + 8).toFixed(1)}" y="${(Number(cz) + 4).toFixed(1)}">${esc(p.player)}${out ? ' (edge)' : ''}</text>
        </g>`;
      }).join('');
      const bedSvg = pts.filter(p => p.bed).map(p => {
        const bx = clampX(p.bed.x).toFixed(1);
        const bz = clampZ(p.bed.z).toFixed(1);
        return `<text x="${bx}" y="${bz}" text-anchor="middle" font-size="12">🛏️</text>`;
      }).join('');
      box.innerHTML = `<svg class="metric-svg" viewBox="${vx.toFixed(1)} ${vy.toFixed(1)} ${vw.toFixed(1)} ${vh.toFixed(1)}" role="img">
        <rect class="meter-track" x="0" y="0" width="520" height="340" rx="10"/>
        ${terrainImg}
        <line class="chart-grid" x1="130" y1="0" x2="130" y2="340" opacity="0.35"/>
        <line class="chart-grid" x1="260" y1="0" x2="260" y2="340"/>
        <line class="chart-grid" x1="390" y1="0" x2="390" y2="340"/>
        <line class="chart-grid" x1="0" y1="85" x2="520" y2="85"/>
        <line class="chart-grid" x1="0" y1="170" x2="520" y2="170"/>
        <line class="chart-grid" x1="0" y1="255" x2="520" y2="255"/>
        <text class="chart-axis-text" x="8" y="16">Z: ${minZ.toFixed(0)}</text>
        <text class="chart-axis-text" x="8" y="330">Z: ${maxZ.toFixed(0)}</text>
        <text class="chart-axis-text" x="260" y="330" text-anchor="middle">X: ${minX.toFixed(0)} … ${maxX.toFixed(0)}</text>
        ${trailSvg}${bedSvg}${markerSvg}
      </svg><p class="hint">Shaded terrain snapshot + live player markers (amber = player is outside snapshot bounds). Use ＋ / − to zoom.</p>`;
    }
    const listEl = $('#map-players-list');
    if (listEl) {
      const seen = new Map();
      for (const p of pts) seen.set(p.player, { ...p, online: true });
      for (const h of hist) if (!seen.has(h.player)) seen.set(h.player, { ...h, online: false });
      const items = [...seen.values()];
      listEl.innerHTML = items.length ? items.map(p => `
        <button type="button" class="btn sm map-pick" data-player="${esc(p.player)}">
          ${p.online ? '🟢 ' : '⚪ '}${esc(p.player)} — X:${p.x} Y:${p.y} Z:${p.z}${p.bed ? ` · 🛏️ ${p.bed.x}, ${p.bed.y}, ${p.bed.z}` : ''}
        </button>`).join('') : '<p class="hint">No player coordinates recorded yet. Join the server and click Refresh.</p>';
      listEl.querySelectorAll('.map-pick').forEach(btn => {
        btn.onclick = () => {
          selectedPlayer = items.find(i => i.player === btn.dataset.player);
          renderSelected(selectedPlayer);
        };
      });
    }
  }

  const setZoom = z => {
    mapZoom = Math.max(1, Math.min(4, z));
    const zv = $('#map-zoom-val');
    if (zv) zv.textContent = `${Math.round(mapZoom * 100)}%`;
    loadMap();
  };
  $('#map-zoom-in').onclick = () => setZoom(mapZoom * 1.35);
  $('#map-zoom-out').onclick = () => setZoom(mapZoom / 1.35);
  $('#map-zoom-reset').onclick = () => { mapCenter = null; setZoom(1); };
  $('#map-refresh').onclick = loadMap;
  $('#map-purge').onclick = async () => {
    try {
      const res = await api(`/servers/${s.id}/map/purge`, { method: 'POST' });
      notice(`Purged ${res.removed} coordinate log entries.`);
      await loadMap();
    } catch (err) {
      notice(err.message, true);
    }
  };
  await loadMap();
}

async function renderTabMods(s, body) {
  await fetchLibrary();
  const engine = s.spec.engine;
  const mc = s.spec.version;
  const attached = new Set(s.spec.library_mods || []);
  const compat = (libraryCache || []).filter(m => isModCompatible(m, engine, mc));
  const packJars = s.join?.modpack_jars || [];
  const inst = s.join?.installer;

  body.innerHTML = `
    <div class="stack">
      <div class="card stack">
        <div class="row-between">
          <div>
            <h3>Player Pack (.zip) &amp; Engine Installer</h3>
            <p class="hint">Bundles <code>installer/${esc(inst ? inst.filename : '<loader>-installer.jar')}</code>, all required client mods in <code>mods/</code>, and <code>HOW-TO-INSTALL.txt</code> so players have everything needed to join <strong>${esc(s.spec.name)}</strong>.</p>
          </div>
          <div class="row-gap">
            ${inst && inst.url ? `<a class="btn sm" href="${esc(inst.url)}">⚙ ${esc(inst.label)}</a>` : ''}
            ${s.join?.has_modpack
              ? `<a class="btn primary" href="${esc(s.join.modpack_url)}">⇩ Download Player Pack (.zip)</a>`
              : '<span class="badge-pill">No client JARs installed</span>'}
          </div>
        </div>
        ${(packJars.length || inst)
          ? `<div class="row-gap">
               ${inst ? `<span class="badge-pill allow"><code>installer/${esc(inst.filename)}</code></span>` : ''}
               ${packJars.map(j => `<span class="badge-pill"><code>mods/${esc(j)}</code></span>`).join('')}
             </div>`
          : '<p class="hint">Attach client mods below or upload JARs in the Files tab to generate a downloadable player pack.</p>'}
      </div>

      ${engine === 'VANILLA'
        ? '<p class="hint">Vanilla servers cannot load mods or plugins.</p>'
        : `
          <form id="srv-mods-form" class="card stack">
            <div class="row-between">
              <div>
                <h3>Compatible library mods for ${esc(engine)} ${esc(mc)}</h3>
                <p class="hint">Toggle library mods attached to this server. Restart the game server after changing server-side mods so the loader picks them up.</p>
              </div>
              <button type="button" class="btn sm" id="go-mod-lib">Open Mod library</button>
            </div>
            ${compat.length ? `
              <div class="cascade-group">
                ${compat.map(m => `
                  <label class="cascade-item">
                    <span class="cascade-item-left">
                      <input type="checkbox" class="srv-mod-chk" value="${esc(m.id)}" ${attached.has(m.id) ? 'checked' : ''}>
                      <span><strong>${esc(m.name)}</strong> <small class="hint">(${esc(m.filename)})</small></span>
                    </span>
                    <span class="row-gap">
                      <span class="badge-pill">${esc(sideLabel(m.side))}</span>
                      <span class="badge-pill">${esc((m.mc_versions || ['*']).join(', '))}</span>
                      <span class="badge-pill">${fmtBytes(m.bytes)}</span>
                    </span>
                  </label>
                `).join('')}
              </div>
            ` : `<p class="hint">No mods in your library match <strong>${esc(engine)} ${esc(mc)}</strong> yet. Upload JARs on the Mod library tab.</p>`}
            <div><button class="btn primary" type="submit">Save server mods</button></div>
          </form>
        `}
    </div>
  `;

  const goBtn = $('#go-mod-lib');
  if (goBtn) {
    goBtn.onclick = () => {
      setRoute('downloads');
      refreshCurrentView();
    };
  }

  const form = $('#srv-mods-form');
  if (form) {
    form.onsubmit = async e => {
      e.preventDefault();
      const ids = [...form.querySelectorAll('.srv-mod-chk:checked')].map(c => c.value);
      try {
        await api(`/servers/${s.id}/mods`, { method: 'PUT', body: { library_mods: ids } });
        notice('Server mods synced. Restart the server if running to load newly added JARs.');
        await refreshCurrentView();
        await renderDetail();
      } catch (err) {
        notice(err.message, true);
      }
    };
  }
}

async function renderTabConsole(s, body) {
  body.innerHTML = `
    <div class="stack">
      <pre class="log-box" id="console-logs">Loading console…</pre>
      <form id="console-form" class="row-gap">
        <div class="cmd-input-wrap">
          <div id="console-ac" class="cmd-ac" hidden></div>
          <input id="console-cmd" placeholder="Enter server command (e.g. list, whitelist list, say hello)" maxlength="512" autocomplete="off" required>
        </div>
        <button class="btn primary" type="submit">Send</button>
      </form>
      <pre class="log-box hidden" id="console-reply"></pre>
    </div>
  `;

  async function pullLogs() {
    try {
      const out = await api(`/servers/${s.id}/logs?tail=300`);
      const el = $('#console-logs');
      if (el) {
        const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
        el.textContent = out.logs || 'No logs yet.';
        if (atBottom) el.scrollTop = el.scrollHeight;
      }
    } catch {
      const el = $('#console-logs');
      if (el) el.textContent = 'Container logs unavailable.';
    }
  }

  $('#console-form').onsubmit = async e => {
    e.preventDefault();
    const cmdInput = $('#console-cmd');
    const cmd = cmdInput.value.trim();
    if (!cmd) return;
    try {
      const res = await api(`/servers/${s.id}/console`, { method: 'POST', body: { command: cmd } });
      cmdInput.value = '';
      const rep = $('#console-reply');
      rep.classList.remove('hidden');
      rep.textContent = `> ${cmd}\n${res.output || '(no output)'}`;
      await pullLogs();
    } catch (err) {
      notice(err.message, true);
    }
  };

  await pullLogs();
  let allCommands = [];
  let allPlayers = [];
  let onlineSet = new Set();
  let acMatches = [];
  let acIdx = -1;
  const cmdInput = $('#console-cmd');
  const acBox = $('#console-ac');

  function hideAc() {
    if (acBox) acBox.hidden = true;
    acIdx = -1;
  }

  function applyAc(val, isArg = false) {
    if (!cmdInput) return;
    if (isArg) {
      const idx = cmdInput.value.lastIndexOf(' ');
      cmdInput.value = (idx >= 0 ? cmdInput.value.slice(0, idx + 1) : '') + val;
    } else {
      cmdInput.value = val;
    }
    hideAc();
    cmdInput.focus();
  }

  function renderAc(q) {
    if (!acBox) return;
    const raw = q || '';
    const hasSpace = raw.includes(' ');
    if (hasSpace) {
      const lastToken = raw.slice(raw.lastIndexOf(' ') + 1).toLowerCase();
      const sorted = [...allPlayers].sort((a, b) => (onlineSet.has(b) ? 1 : 0) - (onlineSet.has(a) ? 1 : 0) || a.localeCompare(b));
      const matches = sorted.filter(p => !lastToken || p.toLowerCase().includes(lastToken)).slice(0, 12);
      acMatches = matches.map(p => ({ value: p, label: onlineSet.has(p) ? `${p}  (online)` : p, isArg: true }));
      if (!acMatches.length) { hideAc(); return; }
    } else {
      const term = raw.trim().toLowerCase();
      if (!term) { hideAc(); return; }
      const starts = allCommands.filter(c => c.toLowerCase().startsWith(term));
      const contains = allCommands.filter(c => !c.toLowerCase().startsWith(term) && c.toLowerCase().includes(term));
      const list = [...starts, ...contains].slice(0, 12);
      if (!list.length || (list.length === 1 && list[0].toLowerCase() === term)) { hideAc(); return; }
      acMatches = list.map(c => ({ value: c, label: c, isArg: false }));
    }
    acIdx = 0;
    acBox.innerHTML = acMatches.map((m, i) =>
      `<button type="button" class="cmd-ac-item ${i === 0 ? 'active' : ''}" data-val="${esc(m.value)}" data-arg="${m.isArg ? '1' : '0'}">${esc(m.label)}</button>`
    ).join('');
    acBox.hidden = false;
    acBox.querySelectorAll('.cmd-ac-item').forEach(btn => {
      btn.onmousedown = ev => { ev.preventDefault(); applyAc(btn.dataset.val, btn.dataset.arg === '1'); };
    });
  }

  function updateAcHighlight() {
    if (!acBox) return;
    acBox.querySelectorAll('.cmd-ac-item').forEach((btn, i) => {
      btn.classList.toggle('active', i === acIdx);
      if (i === acIdx) btn.scrollIntoView({ block: 'nearest' });
    });
  }

  if (cmdInput) {
    cmdInput.oninput = () => renderAc(cmdInput.value);
    cmdInput.onblur = () => setTimeout(hideAc, 120);
    cmdInput.onkeydown = ev => {
      if (acBox.hidden || !acMatches.length) return;
      if (ev.key === 'ArrowDown') {
        ev.preventDefault();
        acIdx = (acIdx + 1) % acMatches.length;
        updateAcHighlight();
      } else if (ev.key === 'ArrowUp') {
        ev.preventDefault();
        acIdx = (acIdx - 1 + acMatches.length) % acMatches.length;
        updateAcHighlight();
      } else if (ev.key === 'Tab') {
        ev.preventDefault();
        if (acIdx >= 0 && acMatches[acIdx]) applyAc(acMatches[acIdx].value, acMatches[acIdx].isArg);
      } else if (ev.key === 'Escape') {
        hideAc();
      }
    };
  }

  api(`/servers/${s.id}/commands`).then(res => {
    if (Array.isArray(res.commands)) allCommands = res.commands;
    if (Array.isArray(res.players)) allPlayers = res.players;
    if (Array.isArray(res.online)) onlineSet = new Set(res.online);
  }).catch(() => {});
  consoleTimer = setInterval(pullLogs, 5000);
}

async function renderTabFiles(s, body) {
  body.innerHTML = `
    <div class="stack">
      <p class="hint">Uploads work while running. Note: Cloudflare free tier limits single HTTP requests to 100 MB; use SFTP (port ${esc(s.spec.sftp_port)}) for larger modpacks.</p>
      <div class="row-between">
        <div class="row-gap">
          <button type="button" class="btn sm" id="f-parent">↑ Parent</button>
          <input id="f-path" aria-label="Directory path" value="${esc(currentPath)}">
          <button type="button" class="btn sm" id="f-go">Open</button>
        </div>
        <button type="button" class="btn sm" id="f-mkdir">＋ New folder</button>
      </div>
      <form id="f-mkdir-form" class="inline-bar hidden">
        <input id="f-mkdir-input" placeholder="New folder name (e.g. configs)" required>
        <button class="btn primary sm" type="submit">Create folder</button>
        <button type="button" class="btn sm" id="f-mkdir-cancel">Cancel</button>
      </form>
      <div id="f-drop" class="drop-zone">
        <strong>Drop files here or click to upload into <code id="f-cur-label">${esc(currentPath)}</code></strong>
        <input type="file" id="f-input" class="hidden" multiple>
      </div>
      <form id="f-search-form" class="row-gap">
        <input id="f-search-q" type="search" placeholder="🔍 Search inside config/text files (e.g. seed, motd, max-players)" minlength="2" required>
        <button type="submit" class="btn sm">Search content</button>
        <button type="button" class="btn sm hidden" id="f-search-clear">Clear</button>
      </form>
      <div id="f-search-results" class="hidden stack"></div>
      <div id="f-list"></div>
    </div>
  `;

  async function uploadFiles(fileList) {
    if (!fileList || !fileList.length) return;
    const fd = new FormData();
    for (const file of fileList) fd.append('files', file, file.name);
    try {
      const res = await api(`/servers/${s.id}/files/upload?dir=${encodeURIComponent(currentPath)}`, { method: 'POST', body: fd });
      notice(`Uploaded ${res.uploaded.length} file(s).`);
      await loadDir();
    } catch (err) {
      notice(err.message, true);
    }
  }

  async function loadDir() {
    currentPath = ($('#f-path').value || '.').trim() || '.';
    $('#f-cur-label').textContent = currentPath;
    const entries = await api(`/servers/${s.id}/files?path=${encodeURIComponent(currentPath)}`);
    const listEl = $('#f-list');
    listEl.replaceChildren();
    if (!entries.length) {
      listEl.innerHTML = '<p class="hint">Directory is empty.</p>';
      return;
    }
    for (const f of entries) {
      const rel = currentPath === '.' ? f.name : `${currentPath}/${f.name}`;
      const row = document.createElement('div');
      row.className = 'file-row';

      const nameWrap = document.createElement('div');
      nameWrap.className = 'file-name';
      if (f.directory) {
        const b = document.createElement('button');
        b.type = 'button';
        b.textContent = '📁 ' + f.name;
        b.onclick = () => { $('#f-path').value = rel; loadDir().catch(e => notice(e.message, true)); };
        nameWrap.append(b);
      } else {
        const sp = document.createElement('span');
        sp.textContent = '📄 ' + f.name;
        nameWrap.append(sp);
      }
      const sz = document.createElement('small');
      sz.className = 'hint';
      sz.textContent = f.directory ? 'Folder' : fmtBytes(f.bytes);
      nameWrap.append(sz);
      row.append(nameWrap);

      const acts = document.createElement('div');
      acts.className = 'row-gap';

      if (!f.directory) {
        const dl = document.createElement('a');
        dl.className = 'btn sm';
        dl.textContent = 'Download';
        dl.href = `/api/servers/${s.id}/file?path=${encodeURIComponent(rel)}`;
        acts.append(dl);

        const ed = document.createElement('button');
        ed.type = 'button';
        ed.className = 'btn sm';
        ed.textContent = 'Edit';
        ed.onclick = async () => {
          try {
            const doc = await api(`/servers/${s.id}/files/text?path=${encodeURIComponent(rel)}`);
            $('#text-dialog-title').textContent = f.name;
            $('#text-path-label').textContent = rel;
            $('#text-editor').value = doc.content;
            $('#text-form').dataset.sid = s.id;
            $('#text-form').dataset.path = rel;
            $('#text-dialog').showModal();
          } catch (err) {
            notice(err.message, true);
          }
        };
        acts.append(ed);

        if (f.name.toLowerCase().endsWith('.zip')) {
          const ex = document.createElement('button');
          ex.type = 'button';
          ex.className = 'btn sm';
          ex.textContent = 'Extract';
          ex.onclick = async () => {
            try {
              const res = await api(`/servers/${s.id}/files/extract?path=${encodeURIComponent(rel)}`, { method: 'POST' });
              notice(`Extracted ${res.extracted} file(s).`);
              await loadDir();
            } catch (err) {
              notice(err.message, true);
            }
          };
          acts.append(ex);
        }
      }

      const ren = document.createElement('button');
      ren.type = 'button';
      ren.className = 'btn sm';
      ren.textContent = 'Rename';
      ren.onclick = () => {
        if (row.querySelector('.file-rename-form')) return;
        acts.classList.add('hidden');
        const rForm = document.createElement('form');
        rForm.className = 'row-gap file-rename-form';
        const rIn = document.createElement('input');
        rIn.value = rel;
        rIn.required = true;
        rIn.setAttribute('aria-label', 'New file path');
        const rSave = document.createElement('button');
        rSave.type = 'submit';
        rSave.className = 'btn primary sm';
        rSave.textContent = 'Save';
        const rCancel = document.createElement('button');
        rCancel.type = 'button';
        rCancel.className = 'btn sm';
        rCancel.textContent = 'Cancel';
        rCancel.onclick = () => {
          rForm.remove();
          acts.classList.remove('hidden');
        };
        rForm.onsubmit = async e => {
          e.preventDefault();
          const next = rIn.value.trim();
          if (!next || next === rel) {
            rForm.remove();
            acts.classList.remove('hidden');
            return;
          }
          try {
            await api(`/servers/${s.id}/files/rename`, { method: 'POST', body: { source: rel, target: next } });
            await loadDir();
          } catch (err) {
            notice(err.message, true);
          }
        };
        rForm.append(rIn, rSave, rCancel);
        row.append(rForm);
        rIn.focus();
        rIn.select();
      };
      acts.append(ren);

      const del = document.createElement('button');
      del.type = 'button';
      del.className = 'btn sm danger';
      del.textContent = 'Delete';
      del.onclick = async () => {
        if (!confirm(`Delete ${rel}?`)) return;
        try {
          await api(`/servers/${s.id}/files?path=${encodeURIComponent(rel)}`, { method: 'DELETE' });
          await loadDir();
        } catch (err) {
          notice(err.message, true);
        }
      };
      acts.append(del);

      row.append(acts);
      listEl.append(row);
    }
  }

  $('#f-go').onclick = () => loadDir().catch(e => notice(e.message, true));
  $('#f-parent').onclick = () => {
    $('#f-path').value = currentPath.split('/').slice(0, -1).join('/') || '.';
    loadDir().catch(e => notice(e.message, true));
  };
  $('#f-mkdir').onclick = () => {
    const form = $('#f-mkdir-form');
    form.classList.remove('hidden');
    $('#f-mkdir-input').value = '';
    $('#f-mkdir-input').focus();
  };
  $('#f-mkdir-cancel').onclick = () => {
    $('#f-mkdir-form').classList.add('hidden');
  };
  $('#f-mkdir-form').onsubmit = async e => {
    e.preventDefault();
    const name = $('#f-mkdir-input').value.trim();
    if (!name) return;
    const rel = currentPath === '.' ? name : `${currentPath}/${name}`;
    try {
      await api(`/servers/${s.id}/files/mkdir?path=${encodeURIComponent(rel)}`, { method: 'POST' });
      $('#f-mkdir-form').classList.add('hidden');
      await loadDir();
    } catch (err) {
      notice(err.message, true);
    }
  };

  const drop = $('#f-drop');
  const fin = $('#f-input');
  drop.onclick = () => fin.click();
  fin.onchange = () => uploadFiles(fin.files);
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('drag-over'); };
  drop.ondragleave = () => drop.classList.remove('drag-over');
  drop.ondrop = e => {
    e.preventDefault();
    drop.classList.remove('drag-over');
    uploadFiles(e.dataTransfer.files);
  };

  await loadDir();
  const fSearchForm = $('#f-search-form');
  const fSearchRes = $('#f-search-results');
  const fSearchClear = $('#f-search-clear');
  if (fSearchForm && fSearchRes) {
    fSearchForm.onsubmit = async ev => {
      ev.preventDefault();
      const q = ($('#f-search-q')?.value || '').trim();
      if (q.length < 2) return;
      fSearchRes.classList.remove('hidden');
      fSearchRes.innerHTML = '<p class="hint">Searching…</p>';
      try {
        const res = await api(`/servers/${s.id}/files/search?q=${encodeURIComponent(q)}`);
        fSearchClear?.classList.remove('hidden');
        if (!res.matches.length) {
          fSearchRes.innerHTML = `<p class="hint">No matches found for "${esc(q)}".</p>`;
          return;
        }
        fSearchRes.innerHTML = `<div class="table-wrap"><table>
          <thead><tr><th>File</th><th>Line</th><th>Match</th></tr></thead>
          <tbody>
            ${res.matches.map(m => `<tr>
              <td><code>${esc(m.path)}</code></td>
              <td class="hint">${m.line}</td>
              <td><code>${esc(m.snippet)}</code></td>
            </tr>`).join('')}
          </tbody>
        </table></div>`;
      } catch (err) {
        fSearchRes.innerHTML = `<p class="text-danger">${esc(err.message)}</p>`;
      }
    };
    if (fSearchClear) {
      fSearchClear.onclick = () => {
        $('#f-search-q').value = '';
        fSearchRes.classList.add('hidden');
        fSearchRes.innerHTML = '';
        fSearchClear.classList.add('hidden');
      };
    }
  }
}

async function renderTabPlayers(s, body) {
  const players = await api(`/servers/${s.id}/players`);
  body.innerHTML = `
    <div class="stack">
      <p class="hint">Add or remove whitelisted players anytime. When the server is running, MinePanel reloads the whitelist automatically.</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Username</th><th>UUID</th><th>Email</th><th>Actions</th></tr></thead>
          <tbody id="players-tbody">
            ${players.length ? players.map(p => `
              <tr>
                <td><strong>${esc(p.name)}</strong></td>
                <td><code>${esc(p.uuid)}</code></td>
                <td>${esc(p.email)}</td>
                <td class="row-gap">
                  <button type="button" class="btn sm p-edit" data-uuid="${esc(p.uuid)}">Edit</button>
                  <button type="button" class="btn sm danger p-del" data-uuid="${esc(p.uuid)}" data-name="${esc(p.name)}">Remove</button>
                </td>
              </tr>
              <tr class="inline-edit-row hidden" data-edit-for="${esc(p.uuid)}">
                <td colspan="4">
                  <form class="inline-edit-box stack p-edit-form" data-orig-uuid="${esc(p.uuid)}" data-orig-name="${esc(p.name)}">
                    <div class="grid-2">
                      <label>Minecraft username
                        <input class="pe-name" value="${esc(p.name)}" required pattern="[A-Za-z0-9_]{3,16}" autocomplete="off">
                      </label>
                      <label>
                        <span class="row-between">
                          <span>UUID (auto-updates if username changes)</span>
                          <button type="button" class="link-btn pe-resolve">↻ Resolve from Mojang</button>
                        </span>
                        <input class="pe-uuid" value="${esc(p.uuid)}" placeholder="Leave blank to auto-resolve via Mojang" autocomplete="off">
                      </label>
                      <label>Email
                        <input class="pe-email" type="email" value="${esc(p.email)}" required autocomplete="off">
                      </label>
                      <label>New server password (optional)
                        <input class="pe-pw" type="password" minlength="12" placeholder="Leave blank to keep current password" autocomplete="new-password">
                      </label>
                    </div>
                    <div class="row-gap">
                      <button class="btn primary sm" type="submit">Save changes</button>
                      <button type="button" class="btn sm pe-cancel">Cancel</button>
                    </div>
                  </form>
                </td>
              </tr>
            `).join('') : '<tr><td colspan="4" class="hint">No whitelisted players yet.</td></tr>'}
          </tbody>
        </table>
      </div>
      <form id="add-player-form" class="card stack">
        <h3>Add player</h3>
        <div class="grid-2">
          <label>Minecraft username<input id="ap-name" required pattern="[A-Za-z0-9_]{3,16}"></label>
          <label>UUID (auto-resolved on blur)<input id="ap-uuid" placeholder="Optional: blank resolves via Mojang"></label>
          <label>Email<input id="ap-email" type="email" required></label>
          <label>Server password (12+ chars)<input id="ap-pw" type="password" minlength="12" required autocomplete="new-password"></label>
        </div>
        <label class="check">
          <input type="checkbox" id="ap-offline">
          Non-premium (offline player — skips Mojang lookup &amp; generates offline UUID)
        </label>
        <div><button class="btn primary" type="submit">Add player</button></div>
      </form>
    </div>
  `;

  attachMojangBlur($('#ap-name'), $('#ap-uuid'));

  $('#add-player-form').onsubmit = async e => {
    e.preventDefault();
    try {
      await api(`/servers/${s.id}/players`, {
        method: 'POST',
        body: {
          name: $('#ap-name').value.trim(),
          uuid: $('#ap-uuid').value.trim(),
          email: $('#ap-email').value.trim(),
          password: $('#ap-pw').value,
          offline: Boolean($('#ap-offline')?.checked),
        },
      });
      notice('Player added to whitelist.');
      await refreshCurrentView();
      await renderDetail();
    } catch (err) {
      notice(err.message, true);
    }
  };

  $$('.p-edit').forEach(btn => {
    btn.onclick = () => {
      const targetUuid = btn.dataset.uuid;
      $$('#players-tbody .inline-edit-row').forEach(r => {
        if (r.dataset.editFor === targetUuid) {
          const willShow = r.classList.contains('hidden');
          r.classList.toggle('hidden');
          if (willShow) r.querySelector('.pe-name')?.focus();
        } else {
          r.classList.add('hidden');
        }
      });
    };
  });

  $$('#players-tbody .p-edit-form').forEach(form => {
    const origUuid = form.dataset.origUuid;
    const origName = form.dataset.origName;
    const nameIn = form.querySelector('.pe-name');
    const uuidIn = form.querySelector('.pe-uuid');
    const emailIn = form.querySelector('.pe-email');
    const pwIn = form.querySelector('.pe-pw');
    const resolveBtn = form.querySelector('.pe-resolve');
    const cancelBtn = form.querySelector('.pe-cancel');

    const resolveNameUuid = async (force = false) => {
      const n = nameIn.value.trim();
      if (!/^[A-Za-z0-9_]{3,16}$/.test(n)) return;
      const curUuid = uuidIn.value.trim();
      if (!force && n === origName) return;
      if (!force && curUuid && curUuid !== origUuid) return;
      try {
        const res = await api(`/mojang/${encodeURIComponent(n)}`);
        if (res.uuid) uuidIn.value = res.uuid;
      } catch (err) {
        if (force) notice(err.message, true);
      }
    };

    nameIn.addEventListener('blur', () => resolveNameUuid(false));
    resolveBtn.onclick = () => resolveNameUuid(true);
    cancelBtn.onclick = () => {
      form.closest('.inline-edit-row').classList.add('hidden');
    };

    form.onsubmit = async e => {
      e.preventDefault();
      const payload = {
        name: nameIn.value.trim(),
        uuid: uuidIn.value.trim(),
        email: emailIn.value.trim(),
      };
      if (payload.name !== origName && payload.uuid === origUuid) {
        // User changed the username without manually changing UUID; let backend auto-resolve new Mojang UUID
        payload.uuid = '';
      }
      if (pwIn.value) payload.password = pwIn.value;
      try {
        await api(`/servers/${s.id}/players/${encodeURIComponent(origUuid)}`, { method: 'PUT', body: payload });
        notice('Player updated and whitelist synced.');
        await refreshCurrentView();
        await renderDetail();
      } catch (err) {
        notice(err.message, true);
      }
    };
  });

  $$('.p-del').forEach(btn => {
    btn.onclick = async () => {
      if (!confirm(`Remove ${btn.dataset.name} from whitelist?`)) return;
      try {
        await api(`/servers/${s.id}/players/${encodeURIComponent(btn.dataset.uuid)}`, { method: 'DELETE' });
        notice(`Removed ${btn.dataset.name}.`);
        await refreshCurrentView();
        await renderDetail();
      } catch (err) {
        notice(err.message, true);
      }
    };
  });
}

function renderTabAccess(s, body) {
  body.innerHTML = `
    <form id="srv-rules-form" class="stack">
      <p class="hint">Accepts IPs, CIDRs (<code>10.0.0.0/24</code>), and IP ranges (<code>10.0.0.10-10.0.0.50</code>). Global rules from Settings &amp; Access also apply (deny always wins).</p>
      <div class="grid-2">
        <label>Allowed IPs / CIDRs / ranges<textarea id="sr-allow"></textarea></label>
        <label>Blocked IPs / CIDRs / ranges<textarea id="sr-deny"></textarea></label>
      </div>
      <div><button class="btn primary" type="submit">Save access rules</button></div>
    </form>
  `;
  $('#sr-allow').value = (s.spec.rules?.allow || []).join('\n');
  $('#sr-deny').value = (s.spec.rules?.deny || []).join('\n');
  $('#srv-rules-form').onsubmit = async e => {
    e.preventDefault();
    try {
      await api(`/servers/${s.id}/rules`, {
        method: 'PUT',
        body: { allow: cidrs($('#sr-allow').value), deny: cidrs($('#sr-deny').value) },
      });
      notice('Server access rules updated.');
      await refreshCurrentView();
    } catch (err) {
      notice(err.message, true);
    }
  };
}

async function renderTabBackups(s, body) {
  const list = await api(`/servers/${s.id}/backups`);
  const bcfg = s.spec.backup || { interval_hours: 0, keep: 10 };
  body.innerHTML = `
    <div class="stack">
      <p class="hint">Schedule: <strong>${bcfg.interval_hours > 0 ? `Every ${esc(bcfg.interval_hours)}h` : 'Manual only'}</strong> · Retention: keep newest <strong>${esc(bcfg.keep)}</strong>. Online backups freeze world saving via RCON without stopping players.</p>
      <div id="bk-list">
        ${list.length ? list.map(b => `
          <div class="file-row">
            <span><code>${esc(b.name)}</code></span>
            <div class="row-gap">
              <small class="hint">${fmtBytes(b.bytes)}</small>
              <a class="btn sm" href="/api/servers/${s.id}/backups/${encodeURIComponent(b.name)}">Download</a>
              <button type="button" class="btn sm bk-rest" data-name="${esc(b.name)}">Restore</button>
              <button type="button" class="btn sm danger bk-del" data-name="${esc(b.name)}">Delete</button>
            </div>
          </div>
        `).join('') : '<p class="hint">No backups yet. Click Backup above to create one.</p>'}
      </div>
    </div>
  `;

  $$('.bk-rest').forEach(btn => {
    btn.onclick = async () => {
      if (!confirm(`Restore ${btn.dataset.name}? Stop the server first.`)) return;
      try {
        await api(`/servers/${s.id}/backups/${encodeURIComponent(btn.dataset.name)}/restore`, { method: 'POST' });
        notice('Restore queued. Server will stay stopped until started.');
        await refreshCurrentView();
      } catch (err) {
        notice(err.message, true);
      }
    };
  });

  $$('.bk-del').forEach(btn => {
    btn.onclick = async () => {
      if (!confirm(`Delete backup ${btn.dataset.name}?`)) return;
      try {
        await api(`/servers/${s.id}/backups/${encodeURIComponent(btn.dataset.name)}`, { method: 'DELETE' });
        notice('Backup deleted.');
        await renderDetail();
      } catch (err) {
        notice(err.message, true);
      }
    };
  });
}

async function renderTabServerSettings(s, body) {
  await ensureVersionsFeed().catch(() => null);
  const bcfg = s.spec.backup || { interval_hours: 0, keep: 10 };
  const bMeta = getEngineBuildMeta(s.spec.engine, s.spec.version);
  body.innerHTML = `
    <form id="srv-patch-form" class="stack">
      <p class="hint">Changing only Name or Backup schedule applies immediately. Changing RAM, CPU, Java, versions, ports, or SFTP requires the game server to be stopped first.</p>
      <div class="grid-2">
        <label class="full">Server name<input id="sp-name" value="${esc(s.spec.name)}" required maxlength="64"></label>
        <label>RAM limit (MiB)<input id="sp-mem" type="number" value="${esc(s.spec.memory_mb)}" min="1024" max="262144" required></label>
        <label>CPU cores<input id="sp-cpu" type="number" value="${esc(s.spec.cpus)}" min="0.5" max="128" step="0.5" required></label>
        <label>Java runtime
          <select id="sp-java">
            ${[25, 21, 17, 11, 8].map(j => `<option value="${j}" ${s.spec.java === j ? 'selected' : ''}>Java ${j}</option>`).join('')}
          </select>
        </label>
        <label>Minecraft version
          <select id="sp-ver-select"></select>
          <input id="sp-ver" value="${esc(s.spec.version)}" class="hidden" required>
        </label>
        <label>
          <span id="sp-ever-label">${esc(bMeta.label)}</span>
          <input id="sp-ever" value="${esc(s.spec.engine_version || '')}" placeholder="${esc(bMeta.placeholder)}" ${bMeta.disabled ? 'disabled' : ''}>
          <small class="hint-inline" id="sp-ever-hint">${esc(bMeta.hint)}</small>
        </label>
        <label class="full">Tags (comma-separated, e.g. survival, voice, friends)<input id="sp-tags" value="${esc((s.spec.tags || []).join(', '))}" placeholder="survival, voice, friends"></label>
        <div class="stack">
          <span class="hint">Card accent color</span>
          <div class="accent-row">
            <input type="color" id="sp-card-color" value="${esc(s.spec.card_color || '#a3e635')}" aria-label="Card accent color">
            <button type="button" class="btn sm" id="sp-card-color-clear">Default</button>
          </div>
        </div>
        <div class="stack">
          <span class="hint">Tag pill color</span>
          <div class="accent-row">
            <input type="color" id="sp-tag-color" value="${esc(s.spec.tag_color || '#a3e635')}" aria-label="Tag pill color">
            <button type="button" class="btn sm" id="sp-tag-color-clear">Default</button>
          </div>
        </div>
        <label>SFTP username<input id="sp-sftp-user" value="${esc(s.spec.sftp_user || 'minecraft')}" pattern="[a-z][a-z0-9_-]{2,31}" maxlength="32"></label>
        <label>SFTP port<input id="sp-sftp-port" type="number" value="${esc(s.spec.sftp_port)}" min="1024" max="65535" required></label>
        <label>Backup interval (hours, 0=off)<input id="sp-bint" type="number" value="${esc(bcfg.interval_hours)}" min="0" max="720" required></label>
        <label>Keep newest backups<input id="sp-bkeep" type="number" value="${esc(bcfg.keep)}" min="1" max="100" required></label>
        <label class="full">SFTP OpenSSH public key<textarea id="sp-sftp-key">${esc(s.spec.sftp_key || '')}</textarea></label>
        <label>New SFTP password (leave blank to keep)<input id="sp-sftp-pw" type="password" minlength="8" autocomplete="new-password"></label>
        <label class="check"><input id="sp-clear-pw" type="checkbox"> Clear stored SFTP password</label>
        <label class="check full"><input id="sp-online-mode" type="checkbox" ${s.spec.online_mode !== false ? 'checked' : ''}> Online mode (verify Mojang accounts — uncheck for non-premium players &amp; CCTV bot; whitelist + email/password login mod stay active)</label>
      </div>
      <div>
        <h3>Published ports</h3>
        <div id="sp-ports"></div>
        <button type="button" class="btn sm" id="sp-add-port">＋ Add port</button>
      </div>
      <div><button class="btn primary" type="submit">Save server settings</button></div>
    </form>

    <div class="danger-zone stack">
      <h3>Danger zone — Delete server</h3>
      <p class="hint">Removes all containers, isolated network, and server data directory. Auto-provisioned fixed slots are also removed.</p>
      <label class="check"><input type="checkbox" id="del-keep-bk" checked> Keep backup archives</label>
      <label>Type <code>${esc(s.spec.name)}</code> to confirm deletion<input id="del-confirm"></label>
      <div><button type="button" class="btn danger" id="del-btn">Delete server permanently</button></div>
    </div>
  `;

  const spSel = $('#sp-ver-select');
  const spIn = $('#sp-ver');
  populateVersionSelect(spSel, spIn, s.spec.engine, s.spec.version);
  if (spSel.value !== s.spec.version) {
    spSel.value = '__custom__';
    spIn.value = s.spec.version;
    spIn.classList.remove('hidden');
  }
  spSel.onchange = () => {
    if (spSel.value === '__custom__') {
      spIn.classList.remove('hidden');
      spIn.focus();
    } else {
      spIn.classList.add('hidden');
      spIn.value = spSel.value;
      autoSyncJavaForMc(spIn.value, $('#sp-java'));
      const m = getEngineBuildMeta(s.spec.engine, spIn.value);
      $('#sp-ever').placeholder = m.placeholder;
      $('#sp-ever-hint').textContent = m.hint;
    }
  };

  const pWrap = $('#sp-ports');
  for (const p of s.spec.ports) addPortRow(pWrap, p);
  $('#sp-add-port').onclick = () => addPortRow(pWrap);

  $('#srv-patch-form').onsubmit = async e => {
    e.preventDefault();
    const tagList = ($('#sp-tags')?.value || '').split(',').map(t => t.trim()).filter(Boolean).slice(0, 12);
    const payload = {
      name: $('#sp-name').value.trim(),
      tags: tagList,
      card_color: $('#sp-card-color')?.dataset.cleared ? '' : ($('#sp-card-color')?.value || ''),
      tag_color: $('#sp-tag-color')?.dataset.cleared ? '' : ($('#sp-tag-color')?.value || ''),
      memory_mb: Number($('#sp-mem').value),
      cpus: Number($('#sp-cpu').value),
      java: Number($('#sp-java').value),
      version: $('#sp-ver').value.trim(),
      engine_version: $('#sp-ever').value.trim(),
      sftp_user: ($('#sp-sftp-user').value || 'minecraft').trim(),
      online_mode: $('#sp-online-mode').checked,
      sftp_port: Number($('#sp-sftp-port').value),
      sftp_key: $('#sp-sftp-key').value.trim(),
      ports: portsFrom(pWrap),
      backup: { interval_hours: Number($('#sp-bint').value), keep: Number($('#sp-bkeep').value) },
    };
    const pw = $('#sp-sftp-pw').value;
    if ($('#sp-clear-pw').checked) payload.clear_sftp_password = true;
    else if (pw) payload.sftp_password = pw;

    try {
      await api(`/servers/${s.id}`, { method: 'PATCH', body: payload });
      notice('Server settings saved.');
      await refreshCurrentView();
    } catch (err) {
      notice(err.message, true);
    }
  };

  $('#del-btn').onclick = async () => {
    if ($('#del-confirm').value !== s.spec.name) {
      notice('Server name confirmation did not match.', true);
      return;
    }
    const keep = $('#del-keep-bk').checked;
    try {
      await api(`/servers/${s.id}?keep_backups=${keep ? 'true' : 'false'}`, { method: 'DELETE' });
      notice(`Deleting ${s.spec.name}…`);
      selected = null;
      await refreshCurrentView();
    } catch (err) {
      notice(err.message, true);
    }
  };
}

const LIB_ENGINES = ['FABRIC', 'FORGE', 'NEOFORGE', 'QUILT', 'PAPER', 'SPONGEVANILLA'];

async function renderDownloadsPage() {
  const [cat] = await Promise.all([ensureCatalog(), fetchLibrary()]);
  const entries = cat.entries || [];
  const unsupported = cat.unsupported || [];
  const groups = {};
  for (const e of entries) (groups[e.loader] ||= []).push(e);

  const visibleLib = libraryFilterEngine
    ? libraryCache.filter(m => (m.engines || []).includes(libraryFilterEngine))
    : libraryCache;

  $('#page-downloads').innerHTML = `
    <div class="stack">
      <section class="card stack">
        <div class="row-between">
          <div>
            <h2>Upload Mod / Plugin to Library</h2>
            <p class="hint">Upload a <code>.jar</code> once to make it selectable in the cascading checkbox menu whenever you create or configure a compatible server.</p>
          </div>
          <a class="btn sm" href="/join.html" target="_blank" rel="noopener">Open public /join.html</a>
        </div>
        <form id="lib-upload-form" class="stack">
          <div id="lib-drop" class="drop-zone">
            <strong id="lib-drop-label">Drop a .jar mod or plugin here, or click to select (auto-detects loader &amp; Minecraft version)</strong>
            <input type="file" id="lib-file" accept=".jar" class="hidden">
          </div>
          <div class="grid-2">
            <label>Display name<input id="lib-name" placeholder="e.g. Simple Voice Chat" maxlength="80" required></label>
            <label>Install side
              <select id="lib-side">
                <option value="both">Client + Server (included in server &amp; player modpack .zip)</option>
                <option value="server">Server only (installed on server, excluded from player .zip)</option>
                <option value="client">Client only (included in player modpack .zip only)</option>
              </select>
            </label>
            <label class="full">Compatible engines
              <div class="engine-checks" id="lib-engines">
                ${LIB_ENGINES.map(eng => `
                  <label class="engine-check">
                    <input type="checkbox" value="${eng}" ${eng === 'FABRIC' ? 'checked' : ''}>
                    <span>${eng}</span>
                  </label>
                `).join('')}
              </div>
            </label>
            <label class="full">Compatible Minecraft versions <span class="hint-inline">(comma-separated: <code>*</code> for any, <code>1.21.*</code>, or exact versions like <code>1.21.1, 1.21.4</code>)</span>
              <input id="lib-mc" value="*" placeholder="*, 1.21.*, 1.21.1" required>
            </label>
          </div>
          <div><button class="btn primary" type="submit" id="lib-submit">Upload to Mod Library</button></div>
        </form>
      </section>

      <section class="card stack">
        <div class="row-between">
          <div>
            <h2>Custom Mod Library (${libraryCache.length})</h2>
            <p class="hint">Reusable JARs available in Create Server and Server Detail → Mods.</p>
          </div>
          <div class="row-gap">
            <select id="lib-filter-engine" aria-label="Filter by engine">
              <option value="">All engines</option>
              ${LIB_ENGINES.map(eng => `<option value="${eng}" ${libraryFilterEngine === eng ? 'selected' : ''}>${eng}</option>`).join('')}
            </select>
          </div>
        </div>
        ${visibleLib.length ? `
          <div class="table-wrap"><table>
            <thead><tr><th>Mod / Plugin</th><th>Compatible engines</th><th>MC versions</th><th>Side</th><th>Size</th><th>Actions</th></tr></thead>
            <tbody>
              ${visibleLib.map(m => `<tr>
                <td><strong>${esc(m.name)}</strong><br><small class="hint"><code>${esc(m.filename)}</code></small></td>
                <td>${(m.engines || []).map(e => `<span class="badge-pill">${esc(e)}</span>`).join(' ')}</td>
                <td><code>${esc((m.mc_versions || ['*']).join(', '))}</code></td>
                <td><span class="badge-pill">${esc(sideLabel(m.side))}</span></td>
                <td class="hint">${fmtBytes(m.bytes)}</td>
                <td class="row-gap">
                  <a class="btn sm" href="/api/library/mods/${encodeURIComponent(m.id)}/jar">JAR</a>
                  <button type="button" class="btn sm lib-edit" data-id="${esc(m.id)}">Edit</button>
                  <button type="button" class="btn sm danger lib-del" data-id="${esc(m.id)}" data-name="${esc(m.name)}">Delete</button>
                </td>
              </tr>
              <tr class="inline-edit-row hidden" data-lib-edit="${esc(m.id)}">
                <td colspan="6">
                  <form class="inline-edit-box stack lib-edit-form" data-id="${esc(m.id)}">
                    <div class="grid-2">
                      <label>Display name
                        <input class="le-name" value="${esc(m.name)}" maxlength="80" required>
                      </label>
                      <label>Install side
                        <select class="le-side">
                          <option value="both" ${m.side === 'both' ? 'selected' : ''}>Client + Server</option>
                          <option value="server" ${m.side === 'server' ? 'selected' : ''}>Server only</option>
                          <option value="client" ${m.side === 'client' ? 'selected' : ''}>Client only</option>
                        </select>
                      </label>
                      <label class="full">Compatible engines
                        <div class="engine-checks">
                          ${LIB_ENGINES.map(eng => `
                            <label class="engine-check">
                              <input type="checkbox" class="le-eng" value="${eng}" ${(m.engines || []).includes(eng) ? 'checked' : ''}>
                              <span>${eng}</span>
                            </label>
                          `).join('')}
                        </div>
                      </label>
                      <label class="full">Compatible Minecraft versions
                        <input class="le-mc" value="${esc((m.mc_versions || ['*']).join(', '))}" placeholder="*, 1.21.*, 1.21.1" required>
                      </label>
                    </div>
                    <div class="row-gap">
                      <button class="btn primary sm" type="submit">Save changes</button>
                      <button type="button" class="btn sm le-cancel">Cancel</button>
                    </div>
                  </form>
                </td>
              </tr>`).join('')}
            </tbody>
          </table></div>
        ` : '<p class="hint">No custom mods uploaded to the library yet.</p>'}
      </section>

      <section class="card stack">
        <div class="row-between">
          <div>
            <h2>Native MinePanel Login Mod Catalog</h2>
            <p class="hint">Built-in authentication mods &amp; server plugins automatically installed when <strong>MinePanel email &amp; password login</strong> is enabled on a server, and bundled into that server's Player Modpack (.zip).</p>
          </div>
          <a class="btn primary sm" href="/join.html" target="_blank" rel="noopener">Player Download Page (/join.html)</a>
        </div>
        ${Object.keys(groups).length ? Object.entries(groups).map(([loader, items]) => `
          <div>
            <h3>${esc(loader.toUpperCase())}</h3>
            <div class="table-wrap"><table>
              <thead><tr><th>Minecraft versions</th><th>Client mod</th><th>Min Java</th><th>Jars</th></tr></thead>
              <tbody>
                ${items.map(item => `<tr>
                  <td>${esc(item.mc ? item.mc.join(', ') : ('>= ' + item.mc_min))}${item.api ? ` (API ${esc(item.api)})` : ''}</td>
                  <td>${item.client ? 'Yes (client + server)' : 'Server plugin (use Fabric client)'}</td>
                  <td>Java ${esc(item.min_java || 17)}</td>
                  <td>${(item.jars || []).map(j => `<a class="btn sm" href="/downloads/${encodeURIComponent(j)}">${esc(j)}</a>`).join(' ')}</td>
                </tr>`).join('')}
              </tbody>
            </table></div>
          </div>
        `).join('') : '<p class="hint">No adapters built yet.</p>'}
      </section>

      ${unsupported.length ? `
        <section class="card">
          <h2>Unsupported combinations</h2>
          <div class="table-wrap"><table>
            <thead><tr><th>Loader</th><th>Minecraft</th><th>Reason</th></tr></thead>
            <tbody>
              ${unsupported.map(u => `<tr><td>${esc(u.loader)}</td><td>${esc(u.mc)}</td><td class="hint">${esc(u.reason)}</td></tr>`).join('')}
            </tbody>
          </table></div>
        </section>
      ` : ''}
    </div>
  `;

  let stagedFile = null;
  const drop = $('#lib-drop');
  const fileIn = $('#lib-file');
  const dropLabel = $('#lib-drop-label');

  async function handleJarFile(file) {
    if (!file) return;
    stagedFile = file;
    dropLabel.textContent = `Inspecting ${file.name} (${fmtBytes(file.size)})…`;
    const fd = new FormData();
    fd.append('file', file, file.name);
    try {
      const meta = await api('/library/mods/inspect', { method: 'POST', body: fd });
      dropLabel.textContent = `Selected: ${meta.filename} (${fmtBytes(file.size)})`;
      $('#lib-name').value = meta.name || file.name.replace(/\.jar$/i, '');
      $('#lib-side').value = meta.side || 'both';
      $('#lib-mc').value = (meta.mc_versions || ['*']).join(', ');
      const detEngines = new Set(meta.engines || []);
      $$('#lib-engines input[type="checkbox"]').forEach(chk => {
        chk.checked = detEngines.has(chk.value);
      });
    } catch (err) {
      dropLabel.textContent = `Selected: ${file.name}`;
      notice(err.message, true);
    }
  }

  drop.onclick = () => fileIn.click();
  fileIn.onchange = () => { if (fileIn.files?.length) handleJarFile(fileIn.files[0]); };
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('drag-over'); };
  drop.ondragleave = () => drop.classList.remove('drag-over');
  drop.ondrop = e => {
    e.preventDefault();
    drop.classList.remove('drag-over');
    if (e.dataTransfer.files?.length) handleJarFile(e.dataTransfer.files[0]);
  };

  $('#lib-upload-form').onsubmit = async e => {
    e.preventDefault();
    const chosenFile = stagedFile || (fileIn.files && fileIn.files[0]);
    if (!chosenFile) {
      notice('Select a .jar file to upload first.', true);
      return;
    }
    const engines = $$('#lib-engines input[type="checkbox"]:checked').map(c => c.value);
    if (!engines.length) {
      notice('Select at least one compatible engine.', true);
      return;
    }
    const btn = $('#lib-submit');
    btn.disabled = true;
    const fd = new FormData();
    fd.append('file', chosenFile, chosenFile.name);
    fd.append('name', $('#lib-name').value.trim());
    fd.append('engines', engines.join(','));
    fd.append('mc_versions', $('#lib-mc').value.trim() || '*');
    fd.append('side', $('#lib-side').value);
    try {
      const created = await api('/library/mods', { method: 'POST', body: fd });
      notice(`Added "${created.name}" to Mod Library.`);
      await renderDownloadsPage();
    } catch (err) {
      notice(err.message, true);
      btn.disabled = false;
    }
  };

  $('#lib-filter-engine').onchange = e => {
    libraryFilterEngine = e.target.value;
    renderDownloadsPage();
  };

  $$('.lib-edit').forEach(btn => {
    btn.onclick = () => {
      const targetId = btn.dataset.id;
      $$('.inline-edit-row[data-lib-edit]').forEach(r => {
        if (r.dataset.libEdit === targetId) {
          const willShow = r.classList.contains('hidden');
          r.classList.toggle('hidden');
          if (willShow) r.querySelector('.le-name')?.focus();
        } else {
          r.classList.add('hidden');
        }
      });
    };
  });

  $$('.lib-edit-form').forEach(form => {
    const mid = form.dataset.id;
    form.querySelector('.le-cancel').onclick = () => {
      form.closest('.inline-edit-row').classList.add('hidden');
    };
    form.onsubmit = async e => {
      e.preventDefault();
      const engines = [...form.querySelectorAll('.le-eng:checked')].map(c => c.value);
      if (!engines.length) {
        notice('Select at least one compatible engine.', true);
        return;
      }
      const mcList = form.querySelector('.le-mc').value.split(/[,\s]+/).map(x => x.trim()).filter(Boolean);
      try {
        await api(`/library/mods/${encodeURIComponent(mid)}`, {
          method: 'PATCH',
          body: {
            name: form.querySelector('.le-name').value.trim(),
            engines,
            mc_versions: mcList.length ? mcList : ['*'],
            side: form.querySelector('.le-side').value,
          },
        });
        notice('Library mod metadata updated.');
        await renderDownloadsPage();
      } catch (err) {
        notice(err.message, true);
      }
    };
  });

  $$('.lib-del').forEach(btn => {
    btn.onclick = async () => {
      if (!confirm(`Delete "${btn.dataset.name}" from the Mod Library?`)) return;
      try {
        await api(`/library/mods/${encodeURIComponent(btn.dataset.id)}`, { method: 'DELETE' });
        createSelectedMods.delete(btn.dataset.id);
        notice(`Deleted "${btn.dataset.name}".`);
        await renderDownloadsPage();
      } catch (err) {
        notice(err.message, true);
      }
    };
  });
}

function widthBucketClass(ratio) {
  const pct = Math.max(5, Math.min(100, Math.round((ratio * 100) / 5) * 5));
  return `w-${pct}`;
}

async function renderDiagnosticsPage(diag) {
  const d = diag || await api('/diagnostics');
  const memUsed = d.memory?.total_bytes ? d.memory.total_bytes - d.memory.available_bytes : 0;
  if (!diagEdgeSid && fleet.length) diagEdgeSid = fleet[0].id;
  const st = d.storage || { state: 'healthy', reclaimable_bytes: 0, categories: [], config: { warn_free_gb: 6, crit_free_gb: 3 } };
  const usedPct = d.disk?.total ? widthBucketClass(d.disk.used / d.disk.total) : 'w-50';
  const badgeCls = st.state === 'critical' ? 'error' : (st.state === 'warning' ? '' : 'running');

  $('#page-diagnostics').innerHTML = `
    <div class="stack">
      <div class="stats-row">
        <div class="stat-card"><small>Docker engine</small><strong>${d.docker?.ok ? esc(d.docker.version || 'OK') : 'Unreachable'}</strong></div>
        <div class="stat-card"><small>Data disk free</small><strong>${fmtBytes(d.disk?.free)}<span>of ${fmtBytes(d.disk?.total)}</span></strong></div>
        <div class="stat-card"><small>Host memory</small><strong>${fmtBytes(memUsed)}<span>used of ${fmtBytes(d.memory?.total_bytes)}</span></strong></div>
      </div>

      <section class="card stack">
        <div class="row-between">
          <div>
            <h2>Storage Watchdog &amp; Disk Breakdown</h2>
            <p class="hint">Monitors free space against your warning (${esc(st.config?.warn_free_gb ?? 6)} GiB) and critical (${esc(st.config?.crit_free_gb ?? 3)} GiB) thresholds, and shows what is occupying the host disk.</p>
          </div>
          <div class="row-gap">
            <span class="status-badge ${badgeCls}">Watchdog: ${esc(st.state)}</span>
            <button type="button" class="btn primary sm" id="btn-prune-docker">Reclaim unused Docker caches (${fmtBytes(st.reclaimable_bytes)})</button>
          </div>
        </div>
        <div class="storage-meter"><span class="${usedPct}"></span></div>
        <div class="table-wrap"><table>
          <thead><tr><th>Storage consumer</th><th>Occupied</th><th>Share of used</th><th>Reclaimable</th></tr></thead>
          <tbody>
            ${(st.categories || []).map(cat => {
              const share = d.disk?.used ? ((cat.bytes / d.disk.used) * 100).toFixed(1) + '%' : '0%';
              return `<tr>
                <td><strong>${esc(cat.label)}</strong></td>
                <td>${fmtBytes(cat.bytes)}</td>
                <td class="hint">${esc(share)}</td>
                <td>${cat.reclaimable > 0 ? `<span class="badge-pill allow">${fmtBytes(cat.reclaimable)}</span>` : '<span class="hint">—</span>'}</td>
              </tr>`;
            }).join('')}
          </tbody>
        </table></div>
      </section>

      <section class="card">
        <h2>Managed containers</h2>
        <div class="table-wrap"><table>
          <thead><tr><th>Container</th><th>Status</th><th>Started at</th></tr></thead>
          <tbody>
            ${(d.containers || []).map(c => `<tr>
              <td><code>${esc(c.name)}</code></td>
              <td><span class="status-badge ${c.status === 'running' ? 'running' : ''}">${esc(c.status)}</span></td>
              <td class="hint">${esc(c.started || '—')}</td>
            </tr>`).join('') || '<tr><td colspan="3" class="hint">No managed containers.</td></tr>'}
          </tbody>
        </table></div>
      </section>

      <section class="card stack">
        <div class="row-between">
          <h2>Edge gateway connection logs</h2>
          <select id="diag-edge-sel">
            ${fleet.map(s => `<option value="${esc(s.id)}" ${diagEdgeSid === s.id ? 'selected' : ''}>${esc(s.spec.name)} (${esc(s.id)})</option>`).join('')}
          </select>
        </div>
        <div id="diag-edge-out"><p class="hint">Select a server to inspect allowed/denied peer connections.</p></div>
      </section>

      <section class="card stack">
        <h2>Cloudflare tunnel logs</h2>
        <pre class="log-box" id="diag-tunnel-logs">Loading…</pre>
      </section>
    </div>
  `;

  async function loadEdgeLogs() {
    const sel = $('#diag-edge-sel');
    if (!sel || !sel.value) return;
    diagEdgeSid = sel.value;
    try {
      const res = await api(`/servers/${diagEdgeSid}/edge-logs?tail=100`);
      const lines = (res.logs || '').trim().split(/\r?\n/).filter(Boolean).reverse();
      if (!lines.length) {
        $('#diag-edge-out').innerHTML = '<p class="hint">No gateway connections recorded yet.</p>';
        return;
      }
      const parsed = lines.map(l => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean);
      if (parsed.length) {
        $('#diag-edge-out').innerHTML = `
          <div class="table-wrap"><table>
            <thead><tr><th>Time (UTC)</th><th>Action</th><th>Proto / Port</th><th>Peer IP</th></tr></thead>
            <tbody>
              ${parsed.slice(0, 60).map(ev => `<tr>
                <td class="hint">${esc(ev.t)}</td>
                <td><span class="badge-pill ${ev.action === 'allow' ? 'allow' : 'deny'}">${esc(ev.action)}</span></td>
                <td><code>${esc(ev.proto)}/${esc(ev.port)}</code></td>
                <td><code>${esc(ev.peer)}</code></td>
              </tr>`).join('')}
            </tbody>
          </table></div>
        `;
      } else {
        $('#diag-edge-out').innerHTML = `<pre class="log-box">${esc(res.logs)}</pre>`;
      }
    } catch {
      $('#diag-edge-out').innerHTML = '<p class="hint">Edge container logs unavailable.</p>';
    }
  }

  $('#diag-edge-sel')?.addEventListener('change', loadEdgeLogs);
  await loadEdgeLogs();

  const pruneBtn = $('#btn-prune-docker');
  if (pruneBtn) {
    pruneBtn.onclick = async () => {
      pruneBtn.disabled = true;
      pruneBtn.textContent = 'Pruning unused images & caches…';
      try {
        const out = await api('/diagnostics/prune-docker', { method: 'POST' });
        notice(`Reclaimed ${fmtBytes(out.reclaimed_bytes)} (${out.removed_images} unused images, ${out.removed_volumes} build volumes removed). Free disk: ${fmtBytes(out.disk?.free)}.`);
        await refreshCurrentView();
      } catch (err) {
        notice(err.message, true);
        pruneBtn.disabled = false;
      }
    };
  }

  try {
    const t = await api('/diagnostics/tunnel-logs?tail=80');
    $('#diag-tunnel-logs').textContent = t.logs || 'No tunnel logs yet.';
  } catch {
    $('#diag-tunnel-logs').textContent = 'Tunnel container not found or logs unavailable.';
  }
}

async function renderSettingsPage() {
  const [st, slots] = await Promise.all([api('/settings'), api('/storage/slots')]);
  settingsCache = st;
  const themeChoice = localStorage.getItem('mp-theme') || 'system';
  const contrastChoice = localStorage.getItem('mp-contrast') || 'standard';
  const accentChoice = localStorage.getItem('mp-accent') || '';
  const bgChoice = localStorage.getItem('mp-bg') || '';
  const textChoice = localStorage.getItem('mp-text') || '';
  const surfaceChoice = localStorage.getItem('mp-surface') || '';
  const glassAlphaChoice = localStorage.getItem('mp-glass-alpha') || '14';

  $('#page-settings').innerHTML = `
    <div class="grid-2">
      <section class="card stack">
        <h2>Administrator</h2>
        <form id="pw-form" class="stack">
          <label>Current password<input id="pw-cur" type="password" required autocomplete="current-password"></label>
          <label>New password (16+ characters)<input id="pw-new" type="password" minlength="16" required autocomplete="new-password"></label>
          <label>Confirm new password<input id="pw-conf" type="password" minlength="16" required autocomplete="new-password"></label>
          <div class="row-gap">
            <button class="btn primary" type="submit">Update password</button>
            <button type="button" class="btn" id="revoke-btn">Sign out all sessions</button>
          </div>
        </form>
      </section>

      <section class="card stack">
        <h2>Global network access</h2>
        <p class="hint">Applied to every server's edge gateway. Deny rules always win; server allow rules override global allow when non-empty.</p>
        <form id="global-rules-form" class="stack">
          <label>Global allowed IPs / CIDRs / ranges<textarea id="gr-allow">${esc((st.global_rules?.allow || []).join('\n'))}</textarea></label>
          <label>Global blocked IPs / CIDRs / ranges<textarea id="gr-deny">${esc((st.global_rules?.deny || []).join('\n'))}</textarea></label>
          <div><button class="btn primary" type="submit">Save global rules</button></div>
        </form>
      </section>

      <section class="card stack">
        <h2>Backup defaults &amp; Storage watchdog</h2>
        <p class="hint">Default backup schedule for new servers, plus free-space alerts and automatic Docker build-cache pruning.</p>
        <form id="bdef-form" class="stack">
          <div class="grid-2">
            <label>Default backup interval (hours, 0=off)<input id="bd-int" type="number" min="0" max="720" value="${esc(st.backup_defaults?.interval_hours ?? 0)}" required></label>
            <label>Keep newest backups<input id="bd-keep" type="number" min="1" max="100" value="${esc(st.backup_defaults?.keep ?? 10)}" required></label>
          </div>
          <div><button class="btn primary sm" type="submit">Save backup defaults</button></div>
        </form>
        <form id="watchdog-form" class="stack">
          <div class="grid-2">
            <label>Warning threshold (GiB free)<input id="wd-warn" type="number" step="0.5" min="1" max="500" value="${esc(st.storage_watchdog?.warn_free_gb ?? 6)}" required></label>
            <label>Critical threshold (GiB free)<input id="wd-crit" type="number" step="0.5" min="0.5" max="250" value="${esc(st.storage_watchdog?.crit_free_gb ?? 3)}" required></label>
          </div>
          <label class="check">
            <input type="checkbox" id="wd-autoprune" ${st.storage_watchdog?.auto_prune_docker ? 'checked' : ''}>
            Automatically prune unused Docker build images &amp; caches when free space drops below Warning
          </label>
          <div><button class="btn primary sm" type="submit">Save storage watchdog</button></div>
        </form>
      </section>

      <section class="card stack full">
        <h2>Panel users &amp; permissions</h2>
        <p class="hint">Create additional panel accounts with scoped permissions. Leave server IDs blank to allow all servers.</p>
        <div id="users-list" class="table-wrap"><p class="hint">Loading users…</p></div>
        <form id="user-create-form" class="stack">
          <div class="grid-2">
            <label>Username<input id="pu-name" placeholder="moderator" pattern="[a-z][a-z0-9_-]{2,31}" required></label>
            <label>Password (8+ chars)<input id="pu-pass" type="password" minlength="8" autocomplete="new-password" required></label>
          </div>
          <div class="row-gap">
            ${[['view', 'View'], ['modify', 'Modify / actions'], ['create', 'Create'], ['delete', 'Delete'], ['manage_ips', 'IP rules'], ['manage_users', 'Manage users']].map(([k, l]) =>
              `<label class="check"><input type="checkbox" class="pu-perm" value="${k}" ${k === 'view' ? 'checked' : ''}> ${l}</label>`
            ).join('')}
          </div>
          <label>Allowed server IDs (comma-separated, blank = all)<input id="pu-servers" placeholder="e.g. e68b678c2dd0"></label>
          <div><button class="btn primary sm" type="submit">Add panel user</button></div>
        </form>
      </section>

      <section class="card stack full">
        <h2>Fixed storage slots</h2>
        <p class="hint">Pre-allocated ext4 loopback volumes enforced at the Linux filesystem level.</p>
        <div class="table-wrap"><table>
          <thead><tr><th>Slot</th><th>Status</th><th>Usage</th><th>Assigned server</th><th>Action</th></tr></thead>
          <tbody>
            ${slots.length ? slots.map(sl => `<tr>
              <td><code>${esc(sl.name)}</code></td>
              <td>${sl.mounted ? 'Mounted' : 'Unmounted'}</td>
              <td>${sl.mounted ? `${fmtBytes(sl.used_bytes)} / ${fmtBytes(sl.total_bytes)}` : '—'}</td>
              <td>${sl.server_name ? esc(sl.server_name) : '<span class="hint">Free</span>'}</td>
              <td><button type="button" class="btn sm danger slot-del" data-name="${esc(sl.name)}" ${sl.server_id ? 'disabled' : ''}>Delete</button></td>
            </tr>`).join('') : '<tr><td colspan="5" class="hint">No fixed storage slots provisioned yet.</td></tr>'}
          </tbody>
        </table></div>
        <form id="slot-create-form" class="row-gap">
          <input id="sl-name" placeholder="Slot name (e.g. survival)" pattern="[a-z0-9][a-z0-9-]{0,63}" required>
          <input id="sl-gb" type="number" min="2" max="10000" value="20" required>
          <button class="btn primary" type="submit">Create slot (GiB)</button>
        </form>
      </section>
    </div>
  `;

  const loadPanelUsers = async () => {
    const box = $('#users-list');
    if (!box) return;
    try {
      const users = await api('/users');
      box.innerHTML = users.length ? `<table>
        <thead><tr><th>Username</th><th>Permissions</th><th>Servers</th><th>Action</th></tr></thead>
        <tbody>
          ${users.map(u => `<tr>
            <td><strong>${esc(u.username)}</strong></td>
            <td class="hint">${esc((u.permissions || []).join(', ') || 'none')}</td>
            <td class="hint">${esc((u.server_ids || []).length ? u.server_ids.join(', ') : 'All servers')}</td>
            <td><button type="button" class="btn sm danger pu-del" data-user="${esc(u.username)}">Remove</button></td>
          </tr>`).join('')}
        </tbody>
      </table>` : '<p class="hint">Only the primary admin account exists.</p>';
      box.querySelectorAll('.pu-del').forEach(btn => {
        btn.onclick = async () => {
          try {
            await api(`/users/${encodeURIComponent(btn.dataset.user)}`, { method: 'DELETE' });
            notice(`Removed user ${btn.dataset.user}.`);
            await loadPanelUsers();
          } catch (err) { notice(err.message, true); }
        };
      });
    } catch (err) {
      box.innerHTML = `<p class="hint">${esc(err.message)}</p>`;
    }
  };
  await loadPanelUsers();
  $('#user-create-form').onsubmit = async e => {
    e.preventDefault();
    const perms = [...document.querySelectorAll('.pu-perm:checked')].map(c => c.value);
    const sids = ($('#pu-servers').value || '').split(',').map(x => x.trim()).filter(Boolean);
    try {
      await api('/users', {
        method: 'POST',
        body: { username: $('#pu-name').value.trim(), password: $('#pu-pass').value, permissions: perms, server_ids: sids },
      });
      e.target.reset();
      notice('Panel user created.');
      await loadPanelUsers();
    } catch (err) { notice(err.message, true); }
  };

  $('#pw-form').onsubmit = async e => {
    e.preventDefault();
    if ($('#pw-new').value !== $('#pw-conf').value) {
      notice('New passwords do not match.', true);
      return;
    }
    try {
      await api('/settings/admin-password', {
        method: 'POST',
        body: { current: $('#pw-cur').value, new: $('#pw-new').value },
      });
      e.target.reset();
      notice('Administrator password updated and other sessions revoked.');
      await renderSettingsPage();
    } catch (err) {
      notice(err.message, true);
    }
  };

  $('#revoke-btn').onclick = async () => {
    try {
      await api('/settings/sessions/revoke', { method: 'POST' });
      showLogin();
      notice('All sessions signed out.');
    } catch (err) {
      notice(err.message, true);
    }
  };

  $('#global-rules-form').onsubmit = async e => {
    e.preventDefault();
    try {
      await api('/settings/rules', {
        method: 'PUT',
        body: { allow: cidrs($('#gr-allow').value), deny: cidrs($('#gr-deny').value) },
      });
      notice('Global network rules saved and applied to all servers.');
    } catch (err) {
      notice(err.message, true);
    }
  };

  $('#bdef-form').onsubmit = async e => {
    e.preventDefault();
    try {
      await api('/settings/backup-defaults', {
        method: 'PUT',
        body: { interval_hours: Number($('#bd-int').value), keep: Number($('#bd-keep').value) },
      });
      notice('Backup defaults saved.');
    } catch (err) {
      notice(err.message, true);
    }
  };

  $('#watchdog-form').onsubmit = async e => {
    e.preventDefault();
    try {
      await api('/settings/storage-watchdog', {
        method: 'PUT',
        body: {
          warn_free_gb: Number($('#wd-warn').value),
          crit_free_gb: Number($('#wd-crit').value),
          auto_prune_docker: $('#wd-autoprune').checked,
        },
      });
      notice('Storage watchdog thresholds saved.');
      await refreshCurrentView();
    } catch (err) {
      notice(err.message, true);
    }
  };

  $('#slot-create-form').onsubmit = async e => {
    e.preventDefault();
    try {
      await api('/storage/slots', {
        method: 'POST',
        body: { name: $('#sl-name').value.trim(), gb: Number($('#sl-gb').value) },
      });
      notice('Fixed storage slot created.');
      await renderSettingsPage();
    } catch (err) {
      notice(err.message, true);
    }
  };

  $$('.slot-del').forEach(btn => {
    btn.onclick = async () => {
      if (!confirm(`Delete fixed storage slot ${btn.dataset.name}?`)) return;
      try {
        await api(`/storage/slots/${encodeURIComponent(btn.dataset.name)}`, { method: 'DELETE' });
        notice('Storage slot deleted.');
        await renderSettingsPage();
      } catch (err) {
        notice(err.message, true);
      }
    };
  });
}

const SERVER_TEMPLATES = {
  'survival-voice': {
    engine: 'FABRIC', version: '1.21.1', java: '21', memory_mb: 4096, cpus: 2,
    ports: [{ host: 25565, target: 25565, protocol: 'tcp' }, { host: 24454, target: 24454, protocol: 'udp' }],
    tags: ['survival', 'voice'], card_color: '#22c55e',
  },
  industrial: {
    engine: 'NEOFORGE', version: '1.21.1', java: '21', memory_mb: 6144, cpus: 4,
    ports: [{ host: 25565, target: 25565, protocol: 'tcp' }],
    tags: ['industrial', 'tech'], card_color: '#f59e0b',
  },
  horror: {
    engine: 'FORGE', version: '1.20.1', java: '17', memory_mb: 4096, cpus: 2,
    ports: [{ host: 25565, target: 25565, protocol: 'tcp' }, { host: 24454, target: 24454, protocol: 'udp' }],
    tags: ['horror', 'voice'], card_color: '#dc2626',
  },
  psychological: {
    engine: 'FABRIC', version: '1.21.1', java: '21', memory_mb: 4096, cpus: 2,
    ports: [{ host: 25565, target: 25565, protocol: 'tcp' }, { host: 24454, target: 24454, protocol: 'udp' }],
    tags: ['psychological', 'atmosphere'], card_color: '#8b5cf6',
  },
  'vanilla-plus': {
    engine: 'PAPER', version: '1.21.1', java: '21', memory_mb: 3072, cpus: 2,
    ports: [{ host: 25565, target: 25565, protocol: 'tcp' }],
    tags: ['vanilla+', 'survival'], card_color: '#38bdf8',
  },
};

const _tplSel = $('#c-template');
if (_tplSel) {
  _tplSel.onchange = () => {
    const t = SERVER_TEMPLATES[_tplSel.value];
    if (!t) return;
    const form = $('#create-form');
    if (!form) return;
    $('#c-engine').value = t.engine;
    $('#c-version').value = t.version;
    $('#c-java').value = t.java;
    if (form.memory_mb) form.memory_mb.value = t.memory_mb;
    if (form.cpus) form.cpus.value = t.cpus;
    const portsBox = $('#create-ports');
    if (portsBox) {
      portsBox.innerHTML = '';
      t.ports.forEach(p => addPortRow(portsBox, p));
    }
    populateVersionSelect($('#c-version-select'), $('#c-version'), t.engine, t.version);
    updateCreateModHint();
    notice(`Applied template: ${_tplSel.options[_tplSel.selectedIndex].text}`);
  };
}

// Live server search filter
const _srvSearch = $('#server-search');
if (_srvSearch) _srvSearch.oninput = () => renderServers();

// Liquid Glass mouse-proximity edge sheen / refraction effect (single active element, no inheritance bleed)
let _lastGlassEl = null;
document.addEventListener('pointermove', ev => {
  if (document.documentElement.getAttribute('data-theme') !== 'glass') return;
  const el = ev.target?.closest?.('.card, .server-card, .stat-card, .chart-card, .monitor-kpi, .kv-box');
  if (_lastGlassEl && _lastGlassEl !== el) {
    _lastGlassEl.classList.remove('glass-lit');
    _lastGlassEl.style.removeProperty('--mx');
    _lastGlassEl.style.removeProperty('--my');
    _lastGlassEl = null;
  }
  if (!el) return;
  const r = el.getBoundingClientRect();
  el.style.setProperty('--mx', `${(ev.clientX - r.left).toFixed(0)}px`);
  el.style.setProperty('--my', `${(ev.clientY - r.top).toFixed(0)}px`);
  el.classList.add('glass-lit');
  _lastGlassEl = el;
}, { passive: true });
document.addEventListener('pointerleave', () => {
  if (_lastGlassEl) {
    _lastGlassEl.classList.remove('glass-lit');
    _lastGlassEl.style.removeProperty('--mx');
    _lastGlassEl.style.removeProperty('--my');
    _lastGlassEl = null;
  }
});

// Settings cascade dropdown menu wiring
const _settingsBtn = $('#nav-settings-btn');
const _settingsMenu = $('#settings-menu');
if (_settingsBtn && _settingsMenu) {
  _settingsBtn.onclick = ev => {
    ev.stopPropagation();
    const open = _settingsMenu.hidden;
    _settingsMenu.hidden = !open;
    _settingsBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  };
  document.addEventListener('click', ev => {
    if (!_settingsMenu.hidden && !ev.target.closest?.('#settings-dropdown')) {
      _settingsMenu.hidden = true;
      _settingsBtn.setAttribute('aria-expanded', 'false');
    }
  });
  $$('.nav-menu-item[data-route]').forEach(btn => {
    btn.onclick = () => {
      setRoute(btn.dataset.route);
      refreshCurrentView();
    };
  });
}

async function renderConnectionPage() {
  const st = await api('/settings');
  settingsCache = st;
  $('#page-connection').innerHTML = `
    <section class="card stack">
      <h2>Connection info</h2>
      <div class="kv-grid">
        <div class="kv-box"><small>Public HTTPS URL</small><strong><code>${esc(st.public_url)}</code></strong></div>
        <div class="kv-box"><small>Public game host</small><strong><code>${esc(st.public_game_host)}</code></strong></div>
        <div class="kv-box"><small>Version &amp; upload cap</small><strong>v${esc(st.version)} · ${esc(st.upload_max_mb)} MiB</strong></div>
        <div class="kv-box"><small>Password source</small><strong>${esc(st.admin_password_source)}</strong></div>
      </div>
    </section>
  `;
}

function renderAppearancePage() {
  const themeChoice = localStorage.getItem('mp-theme') || 'system';
  const contrastChoice = localStorage.getItem('mp-contrast') || 'standard';
  const accentChoice = localStorage.getItem('mp-accent') || '';
  const bgChoice = localStorage.getItem('mp-bg') || '';
  const textChoice = localStorage.getItem('mp-text') || '';
  const surfaceChoice = localStorage.getItem('mp-surface') || '';
  const glassAlphaChoice = localStorage.getItem('mp-glass-alpha') || '14';
  $('#page-appearance').innerHTML = `
    <section class="card stack">
      <h2>Theme &amp; Appearance</h2>
      <div class="grid-2">
        <label>Theme appearance
          <select id="appearance-select">
            <option value="system" ${themeChoice === 'system' ? 'selected' : ''}>System default</option>
            <option value="light" ${themeChoice === 'light' ? 'selected' : ''}>Light</option>
            <option value="dark" ${themeChoice === 'dark' ? 'selected' : ''}>Dark</option>
            <option value="glass" ${themeChoice === 'glass' ? 'selected' : ''}>Liquid Glass</option>
          </select>
        </label>
        <label>Contrast
          <select id="contrast-select">
            <option value="standard" ${contrastChoice === 'standard' ? 'selected' : ''}>Standard</option>
            <option value="high" ${contrastChoice === 'high' ? 'selected' : ''}>High contrast</option>
          </select>
        </label>
        <div class="stack">
          <span class="hint">Main accent color</span>
          <div class="accent-row">
            <input type="color" id="accent-color-picker" value="${esc(accentChoice || '#a3e635')}" aria-label="Main accent color">
            <button type="button" class="btn sm" id="accent-reset">Reset default</button>
          </div>
        </div>
        <div class="stack">
          <span class="hint">Background color</span>
          <div class="accent-row">
            <input type="color" id="bg-color-picker" value="${esc(bgChoice || '#05080f')}" aria-label="Background color">
            <button type="button" class="btn sm" id="bg-reset">Reset default</button>
          </div>
        </div>
        <div class="stack">
          <span class="hint">Text color</span>
          <div class="accent-row">
            <input type="color" id="text-color-picker" value="${esc(textChoice || '#f8fafc')}" aria-label="Text color">
            <button type="button" class="btn sm" id="text-reset">Reset default</button>
          </div>
        </div>
        <div class="stack">
          <span class="hint">Card / glass surface tint</span>
          <div class="accent-row">
            <input type="color" id="surface-color-picker" value="${esc(surfaceChoice || '#141414')}" aria-label="Card surface tint">
            <button type="button" class="btn sm" id="surface-reset">Reset default</button>
          </div>
        </div>
        <div class="stack full">
          <span class="hint">Liquid Glass opacity (<strong id="glass-opacity-val">${esc(glassAlphaChoice)}%</strong>)</span>
          <div class="accent-row">
            <input type="range" id="glass-opacity-slider" min="4" max="85" value="${esc(glassAlphaChoice)}" aria-label="Liquid Glass opacity">
          </div>
        </div>
        <div class="stack full">
          <span class="hint">Background image (PNG, JPG, WEBP — max 15 MiB)</span>
          <div class="accent-row">
            <input type="file" id="bg-img-input" accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp">
            <button type="button" class="btn sm" id="bg-img-remove">Remove image</button>
          </div>
        </div>
      </div>
      <div>
        <button type="button" class="btn sm" id="theme-reset-all">Reset all theme colors</button>
      </div>
    </section>
  `;
  $('#appearance-select').onchange = e => { localStorage.setItem('mp-theme', e.target.value); applyTheme(); };
  $('#contrast-select').onchange = e => { localStorage.setItem('mp-contrast', e.target.value); applyTheme(); };
  $('#accent-color-picker').oninput = e => { localStorage.setItem('mp-accent', e.target.value); applyTheme(); };
  $('#accent-reset').onclick = () => { localStorage.removeItem('mp-accent'); applyTheme(); };
  $('#bg-color-picker').oninput = e => { localStorage.setItem('mp-bg', e.target.value); applyTheme(); };
  $('#bg-reset').onclick = () => { localStorage.removeItem('mp-bg'); applyTheme(); };
  $('#text-color-picker').oninput = e => { localStorage.setItem('mp-text', e.target.value); applyTheme(); };
  $('#text-reset').onclick = () => { localStorage.removeItem('mp-text'); applyTheme(); };
  $('#surface-color-picker').oninput = e => { localStorage.setItem('mp-surface', e.target.value); applyTheme(); };
  $('#surface-reset').onclick = () => { localStorage.removeItem('mp-surface'); applyTheme(); };
  $('#glass-opacity-slider').oninput = e => { localStorage.setItem('mp-glass-alpha', e.target.value); applyTheme(); };
  $('#bg-img-input').onchange = async e => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file, file.name);
    try {
      const res = await api('/settings/background', { method: 'POST', body: fd });
      localStorage.setItem('mp-bg-img', res.url);
      applyTheme();
      notice('Background image uploaded.');
    } catch (err) {
      notice(err.message, true);
    }
  };
  $('#bg-img-remove').onclick = async () => {
    try {
      await api('/settings/background', { method: 'DELETE' });
      localStorage.removeItem('mp-bg-img');
      if (document.body) {
        document.body.style.backgroundImage = '';
        document.body.style.backgroundSize = '';
        document.body.style.backgroundPosition = '';
      }
      applyTheme();
      notice('Background image removed.');
    } catch (err) {
      notice(err.message, true);
    }
  };
  $('#theme-reset-all').onclick = () => {
    ['mp-accent', 'mp-bg', 'mp-text', 'mp-surface', 'mp-glass-alpha'].forEach(k => localStorage.removeItem(k));
    applyTheme();
  };
}

// Wire top-bar, nav, dialogs, and forms
$('#theme-toggle').onclick = () => {
  const current = document.documentElement.getAttribute('data-theme') || 'light';
  const next = current === 'light' ? 'dark' : (current === 'dark' ? 'glass' : 'light');
  localStorage.setItem('mp-theme', next);
  applyTheme();
};

$('#pill-signout').onclick = async () => {
  try {
    await api('/session', { method: 'DELETE' });
    showLogin();
  } catch (err) {
    notice(err.message, true);
  }
};

$('#login-form').onsubmit = async e => {
  e.preventDefault();
  const btn = e.submitter;
  const errBox = $('#login-error');
  const setLoginErr = msg => {
    if (errBox) {
      errBox.textContent = msg || '';
      errBox.hidden = !msg;
    } else {
      notice(msg, true);
    }
  };
  btn.disabled = true;
  setLoginErr('');
  try {
    const res = await fetch('/api/session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: new FormData(e.target).get('password') }),
    });
    let body = {};
    try { body = await res.json(); } catch {}
    if (!res.ok) {
      if (res.status === 401) {
        setLoginErr('Invalid administrator password.');
      } else if (res.status === 403) {
        setLoginErr(body.detail || 'Blocked by Origin check. Open MinePanel via its configured PANEL_PUBLIC_URL.');
      } else if (res.status === 429) {
        setLoginErr('Too many login attempts. Wait a minute and try again.');
      } else {
        setLoginErr(body.detail || `Sign-in failed (HTTP ${res.status}).`);
      }
      return;
    }
    // Verify the session cookie actually stuck (common issue: COOKIE_SECURE=true over plain http://)
    const check = await fetch('/api/servers');
    if (check.status === 401) {
      setLoginErr(
        location.protocol === 'http:'
          ? 'Password accepted, but the browser did not store the session cookie over HTTP. Set COOKIE_SECURE=false in .env or open the HTTPS URL.'
          : 'Password accepted, but the session cookie was rejected. Check your browser cookie settings and panel URL.'
      );
      return;
    }
    e.target.reset();
    notice('');
    await refreshCurrentView();
  } catch (err) {
    setLoginErr(err.message || 'Network error while signing in.');
  } finally {
    btn.disabled = false;
  }
};

$$('.nav-item[data-route]').forEach(btn => {
  btn.onclick = () => {
    setRoute(btn.dataset.route);
    refreshCurrentView();
  };
});

$('#nav-create').onclick = openCreateDialog;
$('#close-create').onclick = () => $('#create-dialog').close();
$('#close-text').onclick = () => $('#text-dialog').close();
$('#btn-refresh').onclick = () => refreshCurrentView();

$('#add-port').onclick = () => addPortRow($('#port-rows'));
$('#add-player').onclick = () => addPlayerRow($('#player-rows'));
$('#c-storage').onchange = () => {
  $('#c-slot-wrap').hidden = $('#c-storage').value !== 'fixed';
};
$('#c-engine').onchange = () => {
  const prevEngine = $('#c-engine').dataset.prev || '';
  if (prevEngine === 'SPONGEVANILLA' && $('#c-engine').value !== 'SPONGEVANILLA') {
    $('#c-engine-version').value = '';
  }
  $('#c-engine').dataset.prev = $('#c-engine').value;
  populateVersionSelect($('#c-version-select'), $('#c-version'), $('#c-engine').value, $('#c-version').value);
  autoSyncJavaForMc($('#c-version').value, $('#c-java'));
  updateCreateModHint();
};
$('#c-version-select').onchange = () => {
  const sel = $('#c-version-select');
  const inp = $('#c-version');
  if (sel.value === '__custom__') {
    inp.classList.remove('hidden');
    inp.focus();
  } else {
    inp.classList.add('hidden');
    inp.value = sel.value;
    autoSyncJavaForMc(inp.value, $('#c-java'));
    if ($('#c-engine').value === 'SPONGEVANILLA') $('#c-engine-version').value = '';
    updateCreateModHint();
  }
};
$('#c-ver-refresh').onclick = async () => {
  const btn = $('#c-ver-refresh');
  btn.disabled = true;
  btn.textContent = 'Refreshing…';
  try {
    await ensureVersionsFeed(true);
    populateVersionSelect($('#c-version-select'), $('#c-version'), $('#c-engine').value, $('#c-version').value);
    autoSyncJavaForMc($('#c-version').value, $('#c-java'));
    updateCreateModHint();
    notice('Refreshed live Minecraft & loader releases.');
  } catch (err) {
    notice(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = '↻ Refresh releases';
  }
};
$('#c-version').oninput = updateCreateModHint;
$('#c-auth-yes').onchange = updateCreateModHint;
$('#c-auth-no').onchange = updateCreateModHint;
$('#c-mods-all').onclick = () => {
  const engine = $('#c-engine').value;
  const mc = $('#c-version').value.trim();
  for (const m of libraryCache) {
    if (isModCompatible(m, engine, mc)) createSelectedMods.add(m.id);
  }
  renderCreateCascadeMenu(engine, mc);
};
$('#c-mods-none').onclick = () => {
  createSelectedMods.clear();
  renderCreateCascadeMenu($('#c-engine').value, $('#c-version').value.trim());
};

$('#text-form').onsubmit = async e => {
  e.preventDefault();
  const sid = e.target.dataset.sid;
  const path = e.target.dataset.path;
  try {
    await api(`/servers/${sid}/files/text`, {
      method: 'PUT',
      body: { path, content: $('#text-editor').value },
    });
    $('#text-dialog').close();
    notice(`Saved ${path}.`);
  } catch (err) {
    notice(err.message, true);
  }
};

$('#create-form').onsubmit = async e => {
  e.preventDefault();
  const form = e.target;
  const fd = new FormData(form);
  const btn = e.submitter;
  const spec = {
    name: fd.get('name').trim(),
    engine: fd.get('engine'),
    version: fd.get('version').trim(),
    engine_version: fd.get('engine_version').trim(),
    java: Number(fd.get('java')),
    memory_mb: Number(fd.get('memory_mb')),
    cpus: Number(fd.get('cpus')),
    storage: fd.get('storage'),
    storage_gb: Number(fd.get('storage_gb')),
    fixed_slot: fd.get('fixed_slot') || '',
    sftp_user: (fd.get('sftp_user') || 'minecraft').trim(),
    sftp_port: fd.get('sftp_port') ? Number(fd.get('sftp_port')) : null,
    sftp_key: fd.get('sftp_key').trim(),
    sftp_password: fd.get('sftp_password') || '',
    require_mod: fd.get('auth_choice') === 'yes',
    library_mods: [...$('#c-library-mods').querySelectorAll('.c-lib-check:checked')].map(c => c.value),
    eula: fd.has('eula'),
    ports: portsFrom($('#port-rows')),
    players: playersFrom($('#player-rows')),
    rules: { allow: cidrs(fd.get('allow')), deny: cidrs(fd.get('deny')) },
    backup: { interval_hours: Number(fd.get('backup_interval')), keep: Number(fd.get('backup_keep')) },
  };
  btn.disabled = true;
  try {
    const res = await api('/servers', { method: 'POST', body: spec });
    selected = res.id;
    detailTab = 'overview';
    $('#create-dialog').close();
    form.reset();
    createSelectedMods.clear();
    $('#port-rows').replaceChildren();
    addPortRow($('#port-rows'));
    $('#player-rows').replaceChildren();
    $('#c-slot-wrap').hidden = true;
    setRoute('servers');
    notice('Server provisioning queued.');
    await refreshCurrentView();
  } catch (err) {
    notice(err.message, true);
  } finally {
    btn.disabled = false;
  }
};

function renderMcHudHtml(hud, includeMain = true) {
  if (!hud || !hud.online) return '<span class="hint">Player offline.</span>';
  const hearts = `❤️ ${hud.health}/20`;
  const food = `🍗 ${hud.food}/20`;
  const xp = `⭐ Lv ${hud.xp}`;
  const gm = esc((hud.gamemode || 'survival').toUpperCase());
  const bySlot = {};
  (hud.inventory || []).forEach(it => { bySlot[it.slot] = it; });
  const EXTRA_ICONS = {
    stick: '🥢', oak_log: '🪵', spruce_log: '🪵', birch_log: '🪵', dark_oak_log: '🪵', oak_planks: '🪵',
    dirt: '🟫', grass_block: '🟩', cobblestone: '🪨', stone: '🪨', sand: '🟨', gravel: '⬜',
    coal: '⚫', charcoal: '⚫', raw_iron: '🪨', iron_ingot: '🔩', gold_ingot: '🥇', diamond: '💎', emerald: '💚',
    torch: '🔦', bread: '🍞', apple: '🍎', golden_apple: '🍏', cooked_beef: '🥩', beef: '🥩', porkchop: '🍖',
    crafting_table: '🧰', furnace: '🔥', chest: '📦', bed: '🛏️', bow: '🏹', arrow: '➹', shield: '🛡️',
    bucket: '🪣', water_bucket: '💧', lava_bucket: '🌋', bone: '🦴', string: '🧵', feather: '🪶', leather: '🟫',
    red_mushroom: '🍄', brown_mushroom: '🍄', wheat_seeds: '🌱', wheat: '🌾', sapling: '🌿',
  };
  const iconFor = (rawId) => {
    const clean = String(rawId || '').replace(/^minecraft:/, '');
    const hit = typeof findMcItem === 'function' ? findMcItem(rawId) : null;
    if (hit && hit[1]) return hit[1];
    if (EXTRA_ICONS[clean]) return EXTRA_ICONS[clean];
    if (clean.includes('sword')) return '⚔️';
    if (clean.includes('pickaxe')) return '⛏️';
    if (clean.includes('axe')) return '🪓';
    if (clean.includes('shovel')) return '🥄';
    if (clean.includes('hoe')) return '🌿';
    if (clean.includes('helmet') || clean.includes('chestplate') || clean.includes('leggings') || clean.includes('boots')) return '🛡️';
    if (clean.includes('bed')) return '🛏️';
    if (clean.includes('planks') || clean.includes('log')) return '🪵';
    if (clean.includes('sapling') || clean.includes('leaves')) return '🌿';
    return '📦';
  };
  const slotHtml = (slot) => {
    const it = bySlot[slot];
    const sel = (slot >= 0 && slot <= 8 && slot === hud.selected_slot) ? ' sel' : '';
    if (!it) return `<div class="mc-slot${sel}" title="Empty"></div>`;
    const short = esc(String(it.id || '').replace(/^minecraft:/, '').replace(/_/g, ' '));
    const ico = iconFor(it.id);
    const cnt = it.count > 1 ? `<span class="cnt">${it.count}</span>` : '';
    return `<div class="mc-slot${sel}" title="${esc(it.id)} ×${it.count}"><span class="mc-ico">${ico}</span>${cnt}</div>`;
  };
  const mainRows = includeMain ? `<div class="mc-grid">${Array.from({ length: 27 }, (_, i) => slotHtml(i + 9)).join('')}</div>` : '';
  const hotbar = `<div class="mc-grid">${Array.from({ length: 9 }, (_, i) => slotHtml(i)).join('')}</div>`;
  return `
    <div class="mc-hud">
      <span>${hearts}</span><span>${food}</span><span>${xp}</span><span class="badge muted">${gm}</span>
    </div>
    <div class="mc-inv-wrap">
      ${mainRows}
      ${hotbar}
    </div>
  `;
}

async function renderTabCctv(s, body) {
  body.innerHTML = `
    <div class="stack">
      <div class="row-between">
        <span class="hint">Live 3D spectator feed powered by an optional per-server bot container (<code>MinePanelCCTV</code>).</span>
        <div class="row-gap">
          <select id="cctv-cam-mode" class="input" aria-label="Camera mode">
            <option value="first">1st person</option>
            <option value="third">3rd person</option>
          </select>
          <button type="button" class="btn sm" id="cctv-tab-refresh">Refresh</button>
          <button type="button" class="btn sm primary" id="cctv-tab-toggle">Enable CCTV</button>
        </div>
      </div>
      <div class="grid-2">
        <div class="card stack">
          <div class="row-between">
            <h3>Live feed</h3>
            <span id="cctv-tab-status" class="badge muted">Disabled</span>
          </div>
          <div id="cctv-tab-viewer"><p class="hint">Enable CCTV to spin up the spectator container and start the live feed.</p></div>
          <div id="cctv-tab-hud" class="hidden"></div>
        </div>
        <div class="card stack">
          <h3>Cameras (online players)</h3>
          <p class="hint">Click a player to switch the spectator camera to them via RCON.</p>
          <div id="cctv-tab-players" class="stack"><p class="hint">Loading…</p></div>
        </div>
      </div>
    </div>
  `;
  const load = async () => {
    const st = await api(`/servers/${s.id}/cctv`);
    const badge = $('#cctv-tab-status');
    const toggle = $('#cctv-tab-toggle');
    const viewer = $('#cctv-tab-viewer');
    const list = $('#cctv-tab-players');
    if (!badge || !toggle || !viewer || !list) return;
    if (st.enabled) {
      badge.textContent = `Live :${st.port}`;
      badge.className = 'badge';
      toggle.textContent = 'Disable CCTV';
      toggle.className = 'btn sm danger';
      const url = `http://${location.hostname}:${st.port}`;
      if (!viewer.querySelector('iframe')) {
        viewer.innerHTML = `<iframe class="cctv-iframe" src="${esc(url)}" title="CCTV Live Feed" loading="lazy"></iframe>`;
      }
    } else {
      badge.textContent = 'Disabled';
      badge.className = 'badge muted';
      toggle.textContent = 'Enable CCTV';
      toggle.className = 'btn sm primary';
      viewer.innerHTML = '<p class="hint">CCTV container is stopped (0 CPU / RAM). Click <strong>Enable CCTV</strong> to start it automatically.</p>';
    }
    const players = st.players || [];
    if (!players.length) {
      list.innerHTML = '<p class="hint">No players online right now.</p>';
    } else {
      list.innerHTML = players.map(p =>
        `<button type="button" class="btn sm cctv-cam-btn" data-player="${esc(p)}">CAM — ${esc(p)}</button>`
      ).join('');
      $$('.cctv-cam-btn').forEach(btn => {
        btn.onclick = async () => {
          btn.disabled = true;
          try {
            const firstPerson = ($('#cctv-cam-mode')?.value || 'first') === 'first';
            await api(`/servers/${s.id}/cctv/focus`, { method: 'POST', body: { player: btn.dataset.player, first_person: firstPerson } });
            notice(`CCTV live-tracking ${btn.dataset.player} (${firstPerson ? '1st' : '3rd'} person)`);
            const hudEl = $('#cctv-tab-hud');
            if (hudEl) {
              hudEl.classList.remove('hidden');
              api(`/servers/${s.id}/player/${encodeURIComponent(btn.dataset.player)}/hud`).then(hud => {
                hudEl.innerHTML = renderMcHudHtml(hud, false);
              }).catch(() => {});
            }
          } catch (err) {
            notice(err.message, true);
          } finally {
            btn.disabled = false;
          }
        };
      });
    }
    toggle.onclick = async () => {
      toggle.disabled = true;
      try {
        if (st.enabled) {
          await api(`/servers/${s.id}/cctv/stop`, { method: 'POST' });
          notice('CCTV disabled and container removed');
        } else {
          if (!confirm("Enabling CCTV will automatically add 'MinePanelCCTV' to this server's whitelist and start the spectator bot container. Proceed?")) {
            toggle.disabled = false;
            return;
          }
          const firstPerson = ($('#cctv-cam-mode')?.value || 'first') === 'first';
          await api(`/servers/${s.id}/cctv/start`, { method: 'POST', body: { first_person: firstPerson } });
          notice(`CCTV enabled (${firstPerson ? '1st' : '3rd'} person) — MinePanelCCTV whitelisted & starting`);
        }
        await load();
      } catch (err) {
        notice(err.message, true);
      } finally {
        toggle.disabled = false;
      }
    };
  };
  $('#cctv-tab-refresh').onclick = load;
  await load();
}

async function renderTabActions(s, body) {
  body.innerHTML = `
    <div class="section-bar">
      <div class="hint">Scrollable log of player, operator, and admin actions.</div>
      <div class="row-actions">
        <input id="act-search" class="input" type="search" placeholder="Search player, admin, command, or event..." autocomplete="off">
        <button type="button" class="btn sm act-filter primary" data-at="all">All</button>
        <button type="button" class="btn sm act-filter" data-at="admin">Admins / Ops</button>
        <button type="button" class="btn sm act-filter" data-at="player">Players</button>
        <button type="button" id="act-refresh" class="btn sm">Refresh</button>
      </div>
    </div>
    <div class="card actions-scroll">
      <table class="data-table">
        <thead>
          <tr><th>Time</th><th>Actor</th><th>Type</th><th>Action</th><th>Details</th></tr>
        </thead>
        <tbody id="act-tbody"><tr><td colspan="5" class="hint">Loading...</td></tr></tbody>
      </table>
    </div>
  `;
  let curFilter = 'all';
  const load = async () => {
    const q = encodeURIComponent($('#act-search')?.value.trim() || '');
    const data = await api(`/servers/${s.id}/actions?q=${q}&actor_type=${curFilter}&limit=200`);
    const rows = data.actions || [];
    const tb = $('#act-tbody');
    if (!tb) return;
    if (!rows.length) {
      tb.innerHTML = '<tr><td colspan="5" class="hint">No matching actions found.</td></tr>';
      return;
    }
    tb.innerHTML = rows.map(a => {
      const ts = a.t ? new Date(a.t * 1000).toLocaleString() : (a.time_label || '-');
      const det = [a.target, a.details].filter(Boolean).join(' — ');
      const badgeCls = (a.actor_type === 'admin' || a.actor_type === 'operator') ? 'badge' : 'badge muted';
      return `<tr>
        <td class="mono">${esc(ts)}</td>
        <td><strong>${esc(a.actor || '-')}</strong></td>
        <td><span class="${badgeCls}">${esc(a.actor_type || 'system')}</span></td>
        <td class="mono">${esc(a.action || '-')}</td>
        <td>${esc(det || '-')}</td>
      </tr>`;
    }).join('');
  };
  let timer = null;
  $('#act-search').oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(load, 220);
  };
  $('#act-refresh').onclick = load;
  $$('.act-filter').forEach(btn => {
    btn.onclick = () => {
      curFilter = btn.dataset.at;
      $$('.act-filter').forEach(b => b.classList.toggle('primary', b === btn));
      load();
    };
  });
  await load();
}

window.addEventListener('hashchange', () => {
  setRoute(parseRoute());
  if (authed) refreshCurrentView();
});

addPortRow($('#port-rows'));
setRoute(parseRoute());
loadHealth();
refreshCurrentView();
setInterval(() => {
  if (authed && route === 'servers' && !$('#create-dialog').open && !$('#text-dialog').open && !document.hidden) {
    refreshCurrentView();
  }
}, 7000);
