const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function resolveTheme(choice) {
  if (choice === 'dark' || choice === 'light') return choice;
  return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function applyTheme() {
  const choice = localStorage.getItem('mp-theme') || 'system';
  const mode = resolveTheme(choice);
  document.documentElement.setAttribute('data-theme', mode);
  const btn = document.getElementById('theme-toggle');
  if (btn) btn.textContent = mode === 'dark' ? '☀ Theme' : '☾ Theme';
}

applyTheme();
document.getElementById('theme-toggle')?.addEventListener('click', () => {
  const current = document.documentElement.getAttribute('data-theme') || 'light';
  localStorage.setItem('mp-theme', current === 'dark' ? 'light' : 'dark');
  applyTheme();
});

async function loadPublicDownloads() {
  try {
    const h = await fetch('/api/health').then(r => r.json());
    const ver = document.getElementById('join-version');
    if (ver && h.version) ver.textContent = 'v' + h.version;
  } catch {}

  try {
    const servers = await fetch('/api/public/servers').then(r => r.json());
    const sBody = document.getElementById('servers-modpacks-body');
    if (!Array.isArray(servers) || !servers.length) {
      sBody.innerHTML = '<p class="hint">No servers have been provisioned yet.</p>';
    } else {
      sBody.innerHTML = `
        <div class="table-wrap"><table>
          <thead><tr><th>Server</th><th>Engine &amp; Version</th><th>Join address</th><th>Status</th><th>Player pack &amp; Engine installer</th></tr></thead>
          <tbody>
            ${servers.map(s => {
              const acts = [];
              if (s.modpack_url) {
                const countText = `${s.installer ? 'Installer + ' : ''}${esc(s.client_jar_count)} Mod${s.client_jar_count === 1 ? '' : 's'}`;
                acts.push(`<a class="btn primary sm" href="${esc(s.modpack_url)}">⇩ Player Pack (.zip) (${countText})</a>`);
              }
              if (s.installer && s.installer.url) {
                acts.push(`<a class="btn sm" href="${esc(s.installer.url)}">⚙ ${esc(s.installer.label)}</a>`);
              }
              return `<tr>
                <td><strong>${esc(s.name)}</strong></td>
                <td>${esc(s.engine)} · ${esc(s.version)}</td>
                <td><code>${esc(s.address)}</code></td>
                <td><span class="status-badge ${s.status === 'running' ? 'running' : ''}">${esc(s.status)}</span></td>
                <td>
                  ${acts.length ? `<div class="row-gap">${acts.join('')}</div>` : '<span class="hint">Vanilla client (no mods needed)</span>'}
                </td>
              </tr>`;
            }).join('')}
          </tbody>
        </table></div>
      `;
    }
  } catch {
    const sBody = document.getElementById('servers-modpacks-body');
    if (sBody) sBody.textContent = 'Failed to load server modpacks.';
  }

  try {
    const data = await fetch('/api/downloads').then(r => r.json());
    const clientEntries = (data.entries || []).filter(e => e.client);
    const body = document.getElementById('catalog-body');
    if (!clientEntries.length) {
      body.innerHTML = '<p class="hint">No client mods built yet.</p>';
      return;
    }
    const groups = {};
    for (const e of clientEntries) {
      (groups[e.loader] ||= []).push(e);
    }
    body.innerHTML = Object.entries(groups).map(([loader, items]) => `
      <div>
        <h3>${esc(loader.toUpperCase())}</h3>
        <div class="table-wrap"><table>
          <thead><tr><th>Minecraft version</th><th>Min Java</th><th>Downloads</th></tr></thead>
          <tbody>
            ${items.map(item => `<tr>
              <td>${esc(item.mc ? item.mc.join(', ') : ('>= ' + item.mc_min))}</td>
              <td>Java ${esc(item.min_java || 17)}</td>
              <td>${(item.jars || []).map(j => `<a class="btn sm" href="/downloads/${encodeURIComponent(j)}">${esc(j)}</a>`).join(' ')}</td>
            </tr>`).join('')}
          </tbody>
        </table></div>
      </div>
    `).join('');
  } catch (err) {
    document.getElementById('catalog-body').textContent = 'Failed to load downloads.';
  }
}

loadPublicDownloads();
