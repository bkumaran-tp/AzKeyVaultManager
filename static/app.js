let rowsCache = [];
let currentSort = { col: null, dir: 1 };

function showSpinner(msg) {
  const s = document.getElementById('spinner');
  if (s) s.style.display = 'inline-block';
  const st = document.getElementById('status');
  if (st && msg !== undefined) st.textContent = msg;
}

function hideSpinner(msg) {
  const s = document.getElementById('spinner');
  if (s) s.style.display = 'none';
  const st = document.getElementById('status');
  if (st && msg !== undefined) st.textContent = msg;
}

async function fetchSecrets() {
  const rg = document.getElementById('rg').value || '';
  const vault = document.getElementById('vault').value || '';
  const showValues = document.getElementById('show_values').checked;
  const parallel = document.getElementById('parallel').value || '8';
  let url = `/api/secrets?parallel=${encodeURIComponent(parallel)}`;
  if (showValues) url += `&show_values=1`;
  if (rg) url += `&rg=${encodeURIComponent(rg)}`;
  if (vault) url += `&vault=${encodeURIComponent(vault)}`;
  showSpinner('Loading...');
  try {
    const res = await fetch(url);
    const data = await res.json();
    if (data.error) {
      hideSpinner('Error: ' + (data.stderr || data.error));
      return [];
    }
    hideSpinner(`Loaded ${data.length} rows`);
    rowsCache = data;
    return data;
  } catch (e) {
    hideSpinner('Fetch error: ' + e);
    return [];
  }
}

// Fetch minimal inventory (no values) to populate dropdowns
async function fetchMetadata() {
  const parallel = 4;
  const url = `/api/rgstats?parallel=${parallel}`;
  try {
    const res = await fetch(url);
    const data = await res.json();
    if (data && !data.error) populateDropdowns(data);
  } catch (e) {
    console.warn('Failed to fetch metadata for dropdowns', e);
  }
}

function populateDropdowns(rows) {
  const rgSel = document.getElementById('rg');
  const vaultSel = document.getElementById('vault');
  const rgs = new Set();
  for (const r of rows) {
    const rg = r.resourceGroup || '';
    if (rg) rgs.add(rg);
  }

  const prevRg = rgSel.value || '';
  const prevVault = vaultSel.value || '';

  rgSel.innerHTML = '<option value="">All</option>';
  Array.from(rgs).sort().forEach(g => {
    const count = rows.find(r => r.resourceGroup === g)?.count || 0;
    const opt = document.createElement('option'); opt.value = g; opt.textContent = `${g} (${count})`; rgSel.appendChild(opt);
  });

  // reset vault select to just "All" until a resource group is chosen
  vaultSel.innerHTML = '<option value="">All</option>';

  if (prevRg && Array.from(rgSel.options).some(o => o.value === prevRg)) rgSel.value = prevRg;
  if (prevVault && Array.from(vaultSel.options).some(o => o.value === prevVault)) vaultSel.value = prevVault;

  rgSel.onchange = async () => {
    const chosenRg = rgSel.value || '';
    // show loading spinner and disable until loaded
    showSpinner('Loading vaults...');
    vaultSel.disabled = true;
    if (chosenRg) {
      // lazy-load vaults for this resource group
      try {
        const res = await fetch(`/api/vaults?rg=${encodeURIComponent(chosenRg)}`);
        const data = await res.json();
        vaultSel.innerHTML = '<option value="">All</option>';
        if (Array.isArray(data)) {
          data.sort((a,b) => (a.name||'').localeCompare(b.name||''));
          data.forEach(v => { if (v && v.name) { const opt = document.createElement('option'); opt.value = v.name; opt.textContent = v.name; vaultSel.appendChild(opt); } });
        }
        hideSpinner();
      } catch (e) {
        console.warn('Failed to fetch vaults for rg', chosenRg, e);
        vaultSel.innerHTML = '<option value="">All</option>';
        hideSpinner();
      }
    } else {
      // no rg chosen -> reset vault select
      vaultSel.innerHTML = '<option value="">All</option>';
    }
    vaultSel.disabled = false;
    refresh();
  };

  vaultSel.onchange = () => refresh();
}

function escapeHtml(s) {
  if (s === null || s === undefined) return '';
  return String(s).replace(/[&<>\"]/g, function (c) { return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]; });
}

function applyClientFilter(rows) {
  const term = document.getElementById('search').value.trim().toLowerCase();
  if (!term) return rows;
  return rows.filter(r => {
    return (String(r.resourceGroup||'') + ' ' + String(r.vault||'') + ' ' + String(r.secret||'')).toLowerCase().includes(term);
  });
}

function applySort(rows) {
  if (!currentSort.col) return rows;
  const col = currentSort.col;
  const dir = currentSort.dir;
  return rows.slice().sort((a,b) => {
    const va = (a[col] === null || a[col] === undefined) ? '' : String(a[col]).toLowerCase();
    const vb = (b[col] === null || b[col] === undefined) ? '' : String(b[col]).toLowerCase();
    if (va < vb) return -1 * dir;
    if (va > vb) return 1 * dir;
    return 0;
  });
}

function renderTable(rows) {
  const tbody = document.querySelector('#tbl tbody');
  tbody.innerHTML = '';
  const pageSize = Math.max(1, parseInt(document.getElementById('pagesize').value || '100', 10));
  const filtered = applyClientFilter(rows);
  const sorted = applySort(filtered);
  const toRender = sorted.slice(0, pageSize);
  const compact = !!(document.getElementById('compact') && document.getElementById('compact').checked);
  const cellBaseClass = compact ? 'px-3 py-2 whitespace-nowrap text-sm text-gray-900' : 'px-6 py-4 whitespace-nowrap text-sm text-gray-900';
  const cellMutedClass = compact ? 'px-3 py-2 whitespace-nowrap text-sm text-gray-500' : 'px-6 py-4 whitespace-nowrap text-sm text-gray-500';
  for (const r of toRender) {
    const tr = document.createElement('tr');
    tr.className = 'bg-white odd:bg-gray-50 hover:bg-gray-100';

    const td1 = document.createElement('td'); td1.className = cellBaseClass; td1.innerHTML = escapeHtml(r.resourceGroup || '');
    const td2 = document.createElement('td'); td2.className = cellBaseClass; td2.innerHTML = escapeHtml(r.vault || '');
    const td3 = document.createElement('td'); td3.className = cellBaseClass; td3.innerHTML = escapeHtml(r.secret || '');
    const td4 = document.createElement('td'); td4.className = cellBaseClass; td4.innerHTML = escapeHtml(r.enabled || '');
    const td5 = document.createElement('td'); td5.className = cellMutedClass; td5.innerHTML = escapeHtml(r.expires || '');
    const td6 = document.createElement('td'); td6.className = cellBaseClass + ' value'; td6.innerHTML = escapeHtml(r.value || '');

    tr.appendChild(td1);
    tr.appendChild(td2);
    tr.appendChild(td3);
    tr.appendChild(td4);
    tr.appendChild(td5);
    tr.appendChild(td6);
    tbody.appendChild(tr);
  }
}

async function refresh() {
  // populate dropdown metadata first (non-blocking if already populated)
  await fetchMetadata();
  await fetchSecrets();
  renderTable(rowsCache);
}

document.getElementById('refresh').addEventListener('click', refresh);
document.getElementById('search').addEventListener('input', () => renderTable(rowsCache));
document.getElementById('pagesize').addEventListener('change', () => renderTable(rowsCache));

// sorting on header click
document.querySelectorAll('#tbl thead th').forEach(th => {
  th.style.userSelect = 'none';
  th.addEventListener('click', () => {
    const col = th.getAttribute('data-col');
    if (!col) return;
    if (currentSort.col === col) currentSort.dir = -currentSort.dir; else { currentSort.col = col; currentSort.dir = 1; }
    renderTable(rowsCache);
  });
});

document.getElementById('export').addEventListener('click', async () => {
  // export the currently displayed rows (filtered/sorted, up to pagesize)
  const filtered = applyClientFilter(rowsCache);
  const sorted = applySort(filtered);
  const pageSize = Math.max(1, parseInt(document.getElementById('pagesize').value || '100', 10));
  const toExport = sorted.slice(0, pageSize);
  if (!toExport || toExport.length === 0) return;
  const cols = ['resourceGroup','vault','secret','enabled','expires','value'];
  const csv = [cols.join(',')].concat(toExport.map(r => cols.map(c => '"'+String(r[c]||'').replace(/"/g,'""')+'"').join(','))).join('\n');
  const blob = new Blob([csv], {type: 'text/csv'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'keyvault_secrets.csv';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
});

// initial load
refresh();

// re-render when compact toggle changes
const compactEl = document.getElementById('compact');
if (compactEl) compactEl.addEventListener('change', () => renderTable(rowsCache));
