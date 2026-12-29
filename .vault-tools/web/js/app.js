/**
 * AI Notes — Apple HIG / Liquid Glass Web Application
 * Supports both live local server mode (full read/write + 3-way merge sync)
 * and standalone static snapshot export mode (window.__AI_NOTES_SNAPSHOT__).
 */

import { escapeHtml, renderMarkdown } from './markdown.js';
import { renderNeighborGraph } from './graph.js';

const ICONS = {
  all: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 4h11a3 3 0 0 1 3 3v13l-4-2.5L11 20l-4-2.5L3 20V7a3 3 0 0 1 2-3z"/></svg>',
  inbox: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 13h4l2 3h4l2-3h4"/><path d="M5.5 5h13l1.5 8v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-5z"/></svg>',
  notes: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 4h9l4 4v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/><path d="M14 4v5h5M8 13h8M8 17h5"/></svg>',
  projects: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/></svg>',
  people: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="3.5"/><path d="M5 19.5c1.2-3.2 4-4.5 7-4.5s5.8 1.3 7 4.5"/></svg>',
  system: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M9 9h6M9 13h6M9 17h4"/></svg>',
  check: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m4.5 10.5 3.5 3.5 7.5-8"/></svg>',
  alert: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 3.2 17.5 16H2.5L10 3.2z"/><path d="M10 8v3.5M10 14h.01"/></svg>',
  link: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8.5 11.5 11.5 8.5"/><path d="M7.5 14.5 6 16a2.8 2.8 0 0 1-4-4l1.5-1.5M12.5 5.5 14 4a2.8 2.8 0 1 1 4 4l-1.5 1.5"/></svg>',
  clock: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="M10 6v4l2.5 1.5"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/><path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12"/></svg>',
};

const STATIC_SNAPSHOT = typeof window !== 'undefined' ? window.__AI_NOTES_SNAPSHOT__ || null : null;
const IS_STATIC = Boolean(STATIC_SNAPSHOT);

const state = {
  view: 'notes',            // 'notes' | 'graph' | 'vault' | 'trash'
  folder: '__all__',        // '__all__' | '00-inbox' | '10-notes' | ... | ''
  tag: null,
  sort: 'updated',
  query: '',
  mode: 'read',             // 'read' | 'edit'
  inspectorOpen: false,
  vault: null,
  notes: [],
  allNotesLookup: new Map(),
  selectedPath: null,
  detail: null,
  draftContent: '',
  graphDepth: 2,
  graphLimit: 40,
  graphCenter: null,
  graphData: null,
  validation: null,
  trash: null,
  activeTrashPreview: null,
  pendingPurge: null,       // { mode: 'single', item } | { mode: 'empty' }
  activeConflict: null,
  statusTimer: null,
};

const el = (id) => document.getElementById(id);

function folderIcon(key) {
  if (key === '__all__') return ICONS.all;
  if (key === '00-inbox') return ICONS.inbox;
  if (key === '10-notes') return ICONS.notes;
  if (key === '20-projects') return ICONS.projects;
  if (key === '30-people') return ICONS.people;
  return ICONS.system;
}

function folderLabel(key) {
  if (key === '__all__') return 'All Notes';
  const match = (state.vault?.folders || []).find((f) => f.key === key);
  return match ? match.label : key || 'System';
}

function showStatus(message, tone = 'ok', action = null) {
  const banner = el('status-banner');
  if (!banner) return;
  clearTimeout(state.statusTimer);
  banner.className = `status-banner status-banner--${tone}`;
  const actionBtn = action
    ? `<button type="button" class="btn btn--tinted btn--compact" id="btn-status-action">${escapeHtml(action.label)}</button>`
    : '';
  banner.innerHTML = `
    <span>${escapeHtml(message)}</span>
    <div class="status-banner-actions">
      ${actionBtn}
      <button type="button" class="btn btn--plain btn--inline" id="btn-dismiss-status">Done</button>
    </div>
  `;
  banner.hidden = false;
  if (action) {
    el('btn-status-action')?.addEventListener('click', () => {
      banner.hidden = true;
      action.onClick();
    });
  }
  el('btn-dismiss-status')?.addEventListener('click', () => {
    banner.hidden = true;
  });
  state.statusTimer = setTimeout(() => {
    banner.hidden = true;
  }, action ? 8000 : 5500);
}

/* ---------- Data Client (Live API + Static Snapshot Fallback) ---------- */

async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  return { ok: res.ok, status: res.status, data };
}

function buildStaticGraph(centerTitle, depth, limit) {
  const notes = STATIC_SNAPSHOT.notes || [];
  const edges = STATIC_SNAPSHOT.edges || [];
  const adj = new Map();
  notes.forEach((n) => adj.set(n.title, new Set()));
  edges.forEach((e) => {
    if (adj.has(e.from) && adj.has(e.to) && e.from !== e.to) {
      adj.get(e.from).add(e.to);
      adj.get(e.to).add(e.from);
    }
  });
  const byTitle = new Map(notes.map((n) => [n.title, n]));
  const focal = centerTitle && byTitle.has(centerTitle)
    ? centerTitle
    : (notes.find((n) => n.path === 'INDEX.md')?.title || notes[0]?.title || null);

  const selected = [];
  const visited = new Set();
  if (focal) {
    const queue = [[focal, 0]];
    visited.add(focal);
    while (queue.length && selected.length < limit) {
      const [t, d] = queue.shift();
      selected.push([t, d]);
      if (d >= depth) continue;
      for (const nb of adj.get(t) || []) {
        if (!visited.has(nb) && visited.size < limit) {
          visited.add(nb);
          queue.push([nb, d + 1]);
        }
      }
    }
  }
  const set = new Set(selected.map(([t]) => t));
  return {
    center: focal,
    depth,
    limit,
    total_eligible: notes.length,
    truncated: notes.length > selected.length,
    nodes: selected.map(([t, d]) => {
      const n = byTitle.get(t);
      return {
        id: n.title,
        path: n.path,
        title: n.title,
        folder: n.folder,
        tags: n.tags,
        degree: adj.get(t)?.size || 0,
        distance: d,
        is_center: t === focal,
      };
    }),
    edges: edges.filter((e) => set.has(e.from) && set.has(e.to)),
  };
}

async function fetchVaultSummary() {
  if (IS_STATIC) return STATIC_SNAPSHOT.vault;
  const res = await apiFetch('/api/vault');
  if (!res.ok) throw new Error(res.data.error || 'Unable to load vault summary');
  return res.data;
}

async function fetchNotes() {
  if (IS_STATIC) {
    let list = [...(STATIC_SNAPSHOT.notes || [])];
    if (state.folder !== '__all__') list = list.filter((n) => n.folder === state.folder);
    if (state.tag) list = list.filter((n) => (n.tags || []).includes(state.tag));
    if (state.query.trim()) {
      const q = state.query.trim().toLowerCase();
      list = list.filter((n) => {
        const content = STATIC_SNAPSHOT.contents?.[n.path]?.body || '';
        return (
          n.title.toLowerCase().includes(q) ||
          (n.tags || []).some((t) => t.toLowerCase().includes(q)) ||
          content.toLowerCase().includes(q)
        );
      });
    }
    if (state.sort === 'title') list.sort((a, b) => a.title.localeCompare(b.title));
    else list.sort((a, b) => (b.updated || '').localeCompare(a.updated || ''));
    return list;
  }

  if (state.query.trim()) {
    const params = new URLSearchParams({ q: state.query.trim() });
    if (state.folder !== '__all__') params.set('folder', state.folder);
    if (state.tag) params.set('tag', state.tag);
    const res = await apiFetch(`/api/search?${params}`);
    if (!res.ok) throw new Error(res.data.error || 'Search failed');
    return (res.data.hits || []).map((h) => ({
      path: h.path,
      title: h.title,
      folder: h.folder,
      tags: h.tags,
      excerpt: h.snippet,
      updated: h.updated,
      score: h.score,
    }));
  }

  const params = new URLSearchParams({ sort: state.sort });
  if (state.folder !== '__all__') params.set('folder', state.folder);
  if (state.tag) params.set('tag', state.tag);
  const res = await apiFetch(`/api/notes?${params}`);
  if (!res.ok) throw new Error(res.data.error || 'Unable to load notes');
  return res.data.notes || [];
}

async function fetchAllNotesLookup() {
  const list = IS_STATIC
    ? STATIC_SNAPSHOT.notes || []
    : (await apiFetch('/api/notes')).data.notes || [];
  const map = new Map();
  for (const n of list) {
    map.set(n.title, n.path);
    for (const alias of n.aliases || []) {
      if (!map.has(alias)) map.set(alias, n.path);
    }
  }
  state.allNotesLookup = map;
}

async function fetchNoteDetail(relPath) {
  if (IS_STATIC) {
    const note = (STATIC_SNAPSHOT.notes || []).find((n) => n.path === relPath);
    if (!note) throw new Error('Note not found');
    const c = STATIC_SNAPSHOT.contents?.[relPath] || { raw: '', body: '', hash: note.hash, frontmatter: {} };
    const outgoing = (note.links || []).map((t) => ({
      title: t,
      path: state.allNotesLookup.get(t) || null,
      exists: state.allNotesLookup.has(t),
    }));
    const backlinks = (STATIC_SNAPSHOT.backlinks?.[note.title] || []).map((t) => ({
      title: t,
      path: state.allNotesLookup.get(t) || '',
    }));
    return {
      note,
      frontmatter: c.frontmatter,
      raw: c.raw,
      body: c.body,
      hash: c.hash,
      outgoing_links: outgoing,
      backlinks,
      conflict: null,
      neighbor_graph: buildStaticGraph(note.title, 2, 24),
    };
  }
  const encoded = relPath.split('/').map(encodeURIComponent).join('/');
  const res = await apiFetch(`/api/notes/${encoded}`);
  if (!res.ok) throw new Error(res.data.error || 'Unable to load note');
  return res.data;
}

async function fetchGraph() {
  if (IS_STATIC) {
    return buildStaticGraph(state.graphCenter, state.graphDepth, state.graphLimit);
  }
  const params = new URLSearchParams({
    depth: String(state.graphDepth),
    limit: String(state.graphLimit),
  });
  if (state.graphCenter) params.set('center', state.graphCenter);
  const res = await apiFetch(`/api/graph?${params}`);
  if (!res.ok) throw new Error(res.data.error || 'Unable to load graph');
  return res.data;
}

async function fetchValidation() {
  if (IS_STATIC) return STATIC_SNAPSHOT.validation;
  const res = await apiFetch('/api/validate');
  if (!res.ok) throw new Error(res.data.error || 'Validation failed');
  return res.data;
}

async function fetchTrashList() {
  if (IS_STATIC) return STATIC_SNAPSHOT.trash || { retention_days: 30, count: 0, items: [] };
  const res = await apiFetch('/api/trash');
  if (!res.ok) throw new Error(res.data.error || 'Unable to load Recently Deleted');
  return res.data;
}

async function fetchTrashDetail(trashId) {
  if (IS_STATIC) {
    const item = (STATIC_SNAPSHOT.trash?.items || []).find((i) => i.id === trashId);
    const c = STATIC_SNAPSHOT.trash_contents?.[trashId] || { raw: '', body: '', frontmatter: {} };
    return { item, ...c };
  }
  const res = await apiFetch(`/api/trash/${encodeURIComponent(trashId)}`);
  if (!res.ok) throw new Error(res.data.error || 'Unable to open deleted note');
  return res.data;
}

/* ---------- Rendering ---------- */

function syncBadges() {
  const inboxCount = state.vault?.inbox_count || 0;
  const conflictCount = state.vault?.conflict_count || 0;
  const brokenCount = state.vault?.broken_link_count || 0;
  const alertTotal = conflictCount + brokenCount;

  const tabInbox = el('tab-inbox-badge');
  if (tabInbox) {
    tabInbox.textContent = String(inboxCount);
    tabInbox.hidden = inboxCount === 0;
  }

  const tabVault = el('tab-vault-badge');
  if (tabVault) {
    tabVault.textContent = String(alertTotal);
    tabVault.hidden = alertTotal === 0;
  }

  const sbHealth = el('sidebar-health-badge');
  if (sbHealth) {
    sbHealth.textContent = String(alertTotal);
    sbHealth.hidden = alertTotal === 0;
  }

  const sbTrash = el('sidebar-trash-count');
  if (sbTrash) {
    sbTrash.textContent = String(state.vault?.trash_count || 0);
  }
}

function renderSidebar() {
  const v = state.vault;
  if (!v) return;

  el('vault-title').textContent = v.vault_name === 'ai-notes' ? 'AI Notes' : v.vault_name;
  el('vault-subtitle').textContent = IS_STATIC
    ? `Snapshot · ${v.note_count} notes`
    : `${v.note_count} notes · ${v.edge_count} links`;

  const foldersEl = el('sidebar-folders');
  const items = [
    { key: '__all__', label: 'All Notes', count: v.note_count },
    ...(v.folders || []),
  ];

  foldersEl.innerHTML = items
    .map((f) => {
      const current = state.view === 'notes' && state.folder === f.key && !state.tag;
      return `
        <button class="sidebar-item" type="button" data-folder="${escapeHtml(f.key)}" ${current ? 'aria-current="page"' : ''}>
          ${folderIcon(f.key)}
          <span class="sidebar-item-label">${escapeHtml(f.label)}</span>
          <span class="sidebar-count">${f.count}</span>
        </button>
      `;
    })
    .join('');

  foldersEl.querySelectorAll('[data-folder]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.view = 'notes';
      state.folder = btn.dataset.folder;
      state.tag = null;
      state.mode = 'read';
      el('app-root').dataset.mobileDetail = 'false';
      refreshView();
    });
  });

  // Explore active state
  document.querySelectorAll('#sidebar [data-nav]').forEach((btn) => {
    const active = state.view === btn.dataset.nav;
    if (active) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  });

  // Tags
  const tagsEl = el('sidebar-tags');
  const tags = v.tags || [];
  if (!tags.length) {
    tagsEl.innerHTML = '<span class="t-footnote t-secondary">No tags yet</span>';
  } else {
    tagsEl.innerHTML = tags
      .map((t) => {
        const active = state.view === 'notes' && state.tag === t.name;
        return `<button type="button" class="chip chip-touch ${active ? 'chip--active' : ''}" data-tag="${escapeHtml(t.name)}">#${escapeHtml(t.name)} <span>${t.count}</span></button>`;
      })
      .join('');
    tagsEl.querySelectorAll('[data-tag]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextTag = btn.dataset.tag;
        state.view = 'notes';
        state.folder = '__all__';
        state.tag = state.tag === nextTag ? null : nextTag;
        el('app-root').dataset.mobileDetail = 'false';
        refreshView();
      });
    });
  }

  // Tab bar sync (compact widths)
  document.querySelectorAll('#tabbar .tab').forEach((tab) => {
    const t = tab.dataset.tab;
    const isCurrent =
      (t === 'notes' && state.view === 'notes' && state.folder !== '00-inbox') ||
      (t === 'inbox' && state.view === 'notes' && state.folder === '00-inbox') ||
      (t === 'graph' && state.view === 'graph') ||
      (t === 'vault' && (state.view === 'vault' || state.view === 'trash'));
    if (isCurrent) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  });

  syncBadges();
}

function renderNoteList() {
  const listEl = el('note-list');
  const heading = state.tag ? `#${state.tag}` : folderLabel(state.folder);
  el('list-heading').textContent = heading;
  el('list-count').textContent = `${state.notes.length} ${state.notes.length === 1 ? 'note' : 'notes'}`;

  const filterRow = el('active-filter-row');
  if (state.tag || state.query.trim()) {
    const parts = [];
    if (state.tag) parts.push(`Tag #${state.tag}`);
    if (state.query.trim()) parts.push(`Query "${state.query.trim()}"`);
    el('active-filter-label').textContent = parts.join(' · ');
    filterRow.hidden = false;
  } else {
    filterRow.hidden = true;
  }

  if (!state.notes.length) {
    const emptyTitle = state.query.trim()
      ? 'No Matching Notes'
      : state.folder === '00-inbox'
        ? 'Inbox Is Clear'
        : `No Notes in ${heading}`;
    const emptyDesc = state.query.trim()
      ? 'Try a different term or clear your active filter.'
      : state.folder === '00-inbox'
        ? 'Capture new ideas here and archive them into Notes, Projects, or People.'
        : 'Create a note with valid frontmatter and connect it with [[wikilinks]].';
    const actionBtn = IS_STATIC
      ? ''
      : `<button class="btn btn--tinted btn--compact" type="button" id="btn-empty-create">Create Note</button>`;

    listEl.innerHTML = `
      <div class="empty-state list-empty-desktop-minimal">
        <span class="empty-state-icon">${folderIcon(state.folder)}</span>
        <h2 class="t-title-3">${escapeHtml(emptyTitle)}</h2>
        <p class="t-subhead t-secondary">${escapeHtml(emptyDesc)}</p>
        ${actionBtn}
      </div>
    `;
    el('btn-empty-create')?.addEventListener('click', () => openNewNoteSheet());
    return;
  }

  listEl.innerHTML = `
    <div class="list">
      ${state.notes
        .map((n) => {
          const selected = n.path === state.selectedPath;
          const dateLabel = n.updated || n.created || '';
          const tagsPreview = (n.tags || []).slice(0, 3).map((t) => `#${escapeHtml(t)}`).join(' ');
          const conflictTag = n.has_conflict
            ? `<span class="status-pill status-pill--error">${ICONS.alert}Conflict</span>`
            : '';
          return `
            <button
              type="button"
              class="list-row note-row"
              role="option"
              data-path="${escapeHtml(n.path)}"
              aria-selected="${selected ? 'true' : 'false'}"
            >
              <div class="note-row-top">
                <span class="note-row-title">${escapeHtml(n.title)}</span>
                ${conflictTag}
              </div>
              ${n.excerpt ? `<span class="note-row-excerpt">${escapeHtml(n.excerpt)}</span>` : ''}
              <div class="note-row-meta">
                <span>${escapeHtml(folderLabel(n.folder))}</span>
                ${dateLabel ? `<span>· ${escapeHtml(dateLabel)}</span>` : ''}
                ${tagsPreview ? `<span>· ${tagsPreview}</span>` : ''}
              </div>
            </button>
          `;
        })
        .join('')}
    </div>
  `;

  listEl.querySelectorAll('[data-path]').forEach((row) => {
    row.addEventListener('click', () => openNote(row.dataset.path, true));
  });
}

function updateDetailToolbar() {
  const isNoteView = state.view === 'notes';
  const hasNote = isNoteView && Boolean(state.detail);
  const editing = hasNote && state.mode === 'edit' && !IS_STATIC;
  const hasConflict = hasNote && Boolean(state.detail?.conflict);

  // Hide Read/Edit segmented toggle during Edit mode (Cancel + Save Changes already govern exit)
  el('detail-mode-wrap').hidden = !hasNote || IS_STATIC || editing;
  el('btn-toggle-inspector').hidden = !hasNote;
  el('btn-toggle-inspector').setAttribute('aria-pressed', String(state.inspectorOpen));

  const canArchive = hasNote && !editing && !IS_STATIC && state.detail.note.folder === '00-inbox';
  el('btn-archive-note').hidden = !canArchive;

  el('btn-cancel-edit').hidden = !editing;
  el('btn-save-note').hidden = !editing;
  // Keep <= 1 prominent CTA per screen: hide toolbar New Note in Edit, Vault Health, and Trash;
  // demote New Note to tinted when a note's Conflict Resolution callout holds the primary focus.
  const newBtn = el('btn-new-note');
  newBtn.hidden = editing || IS_STATIC || state.view === 'vault' || state.view === 'trash';
  newBtn.classList.toggle('btn--prominent', !hasConflict);
  newBtn.classList.toggle('btn--tinted', hasConflict);

  if (state.view === 'graph') {
    el('detail-toolbar-title').textContent = 'Neighbor Graph';
  } else if (state.view === 'vault') {
    el('detail-toolbar-title').textContent = 'Vault Health';
  } else if (state.view === 'trash') {
    el('detail-toolbar-title').textContent = 'Recently Deleted';
  } else if (hasNote) {
    el('detail-toolbar-title').textContent = state.detail.note.title;
  } else {
    el('detail-toolbar-title').textContent = folderLabel(state.folder);
  }

  document.querySelectorAll('#mode-segmented button').forEach((b) => {
    b.setAttribute('aria-pressed', String(b.dataset.mode === state.mode));
  });
}

function renderInspector() {
  const col = el('inspector-column');
  if (!state.detail || !state.inspectorOpen) {
    col.hidden = true;
    return;
  }
  col.hidden = false;
  const d = state.detail;
  const n = d.note;

  const backlinksHtml = d.backlinks.length
    ? `<div class="list">${d.backlinks
        .map(
          (b) =>
            `<button type="button" class="list-row" data-jump-path="${escapeHtml(b.path)}"><span>${escapeHtml(b.title)}</span><span class="chevron" aria-hidden="true">›</span></button>`
        )
        .join('')}</div>`
    : '<p class="t-footnote t-secondary" style="padding: 0 12px 16px;">No incoming links yet.</p>';

  const outgoingHtml = d.outgoing_links.length
    ? `<div class="list">${d.outgoing_links
        .map(
          (o) =>
            `<button type="button" class="list-row" data-jump-link="${escapeHtml(o.title)}" data-jump-path="${escapeHtml(o.path || '')}">
              <span class="${o.exists ? '' : 'status-pill--error'}">${escapeHtml(o.title)}</span>
              <span class="t-caption-1 t-secondary">${o.exists ? '›' : 'Missing'}</span>
            </button>`
        )
        .join('')}</div>`
    : '<p class="t-footnote t-secondary" style="padding: 0 12px 16px;">No outgoing links.</p>';

  col.innerHTML = `
    <p class="list-section-header">Metadata</p>
    <div class="list">
      <div class="list-row"><span class="t-footnote t-secondary">File</span><span class="t-footnote">${escapeHtml(n.path)}</span></div>
      <div class="list-row"><span class="t-footnote t-secondary">Updated</span><span class="t-footnote">${escapeHtml(n.updated || '—')}</span></div>
      <div class="list-row"><span class="t-footnote t-secondary">Words</span><span class="t-footnote">${n.words}</span></div>
      <div class="list-row"><span class="t-footnote t-secondary">Base Hash</span><span class="t-footnote" style="font-family:var(--font-mono)">${escapeHtml(d.hash.slice(0, 10))}</span></div>
    </div>

    <p class="list-section-header">Backlinks (${d.backlinks.length})</p>
    ${backlinksHtml}

    <p class="list-section-header">Outgoing Links (${d.outgoing_links.length})</p>
    ${outgoingHtml}

    <div style="padding: 8px 4px;">
      <button type="button" class="btn btn--tinted btn--block btn--compact" id="btn-open-note-graph">Explore Local Graph</button>
    </div>
  `;

  col.querySelectorAll('[data-jump-path]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetPath = btn.dataset.jumpPath;
      const targetTitle = btn.dataset.jumpLink;
      if (targetPath) openNote(targetPath, true);
      else if (targetTitle && !IS_STATIC) openNewNoteSheet({ title: targetTitle, folder: '10-notes' });
    });
  });

  el('btn-open-note-graph')?.addEventListener('click', () => {
    state.graphCenter = n.title;
    state.view = 'graph';
    refreshView();
  });
}

function renderNoteDetail() {
  const container = el('note-column');
  updateDetailToolbar();

  if (!state.detail) {
    el('inspector-column').hidden = true;
    const isEmptyFolder = state.notes.length === 0;
    const folderTitle = state.tag ? `#${state.tag}` : folderLabel(state.folder);
    const emptyTitle = isEmptyFolder
      ? (state.query.trim()
          ? 'No Matching Notes'
          : state.folder === '00-inbox'
            ? 'Inbox Is Clear'
            : `No Notes in ${folderTitle}`)
      : 'Select a Note';
    const emptyDesc = isEmptyFolder
      ? (state.query.trim()
          ? 'Try another search query or clear your active filter.'
          : state.folder === '00-inbox'
            ? 'New ideas captured here can be archived into Notes, Projects, or People.'
            : 'Use New Note in the toolbar to start writing with frontmatter and [[wikilinks]].')
      : 'Choose a note from the list to read its content, follow [[wikilinks]], or inspect backlinks.';
    container.innerHTML = `
      <div class="empty-state">
        <span class="empty-state-icon">${isEmptyFolder ? folderIcon(state.folder) : ICONS.notes}</span>
        <h2 class="t-title-2">${escapeHtml(emptyTitle)}</h2>
        <p class="t-subhead t-secondary">${escapeHtml(emptyDesc)}</p>
      </div>
    `;
    return;
  }

  const d = state.detail;
  const n = d.note;
  const syncPill = d.conflict
    ? `<span class="status-pill status-pill--error">${ICONS.alert}Sync Conflict</span>`
    : IS_STATIC
      ? `<span class="status-pill status-pill--info">${ICONS.link}Read-Only Snapshot</span>`
      : `<span class="status-pill status-pill--ok">${ICONS.check}Synced</span>`;

  const capSentence = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : '');
  const conflictCallout = d.conflict
    ? `
      <div class="note-conflict-callout">
        <div>
          <p class="t-headline">Three-Way Merge Conflict</p>
          <p class="t-footnote t-secondary">${escapeHtml(capSentence(d.conflict.reason))}. Both versions are preserved.</p>
        </div>
        <button type="button" class="btn btn--prominent btn--compact" id="btn-open-conflict">Resolve Conflict</button>
      </div>
    `
    : '';

  if (state.mode === 'edit' && !IS_STATIC) {
    container.innerHTML = `
      ${conflictCallout}
      <div class="editor-shell">
        <div class="note-meta-bar">
          <span class="t-footnote t-secondary">${escapeHtml(n.path)}</span>
          ${syncPill}
          <span class="t-caption-1 t-secondary">Base: <code>${escapeHtml(d.hash.slice(0, 10))}</code></span>
        </div>
        <label class="visually-hidden" for="note-editor-textarea">Markdown Source</label>
        <textarea class="editor-textarea" id="note-editor-textarea" spellcheck="true">${escapeHtml(state.draftContent)}</textarea>
        <p class="t-footnote t-secondary">Three-way merge protects this file: if it changes on disk while you edit, both versions are preserved for explicit resolution. Press ⌘S to save.</p>
      </div>
    `;
    const textarea = el('note-editor-textarea');
    textarea.addEventListener('input', () => {
      state.draftContent = textarea.value;
    });
    textarea.focus();
    el('btn-open-conflict')?.addEventListener('click', () => openConflictSheet(d.conflict));
    renderInspector();
    return;
  }

  const tagsHtml = (n.tags || []).length
    ? `<div class="note-tags-row">${n.tags
        .map((t) => `<button type="button" class="chip chip-touch" data-inline-tag="${escapeHtml(t)}">#${escapeHtml(t)}</button>`)
        .join('')}</div>`
    : '';

  const bodyWithoutDupH1 = d.body.replace(
    new RegExp(`^\\s*#\\s+${n.title.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*(?:\\r?\\n|$)`),
    ''
  );
  const renderedHtml = renderMarkdown(bodyWithoutDupH1, state.allNotesLookup);
  const backlinksSection = d.backlinks.length
    ? `
      <div class="note-footer-section">
        <p class="list-section-header" style="padding-left:0">Linked From (${d.backlinks.length})</p>
        <div class="list">
          ${d.backlinks
            .map(
              (b) =>
                `<button type="button" class="list-row" data-backlink-path="${escapeHtml(b.path)}">
                  <span>${escapeHtml(b.title)}</span>
                  <span class="chevron" aria-hidden="true">›</span>
                </button>`
            )
            .join('')}
        </div>
      </div>
    `
    : '';

  const footerActions = IS_STATIC
    ? ''
    : `
      <div class="note-footer-section">
        <div class="note-footer-actions">
          <button type="button" class="btn btn--tinted btn--compact" id="btn-footer-edit">Edit Note</button>
          ${n.folder === '00-inbox' ? '<button type="button" class="btn btn--tinted btn--compact" id="btn-footer-archive">Archive Note</button>' : ''}
          <button type="button" class="btn btn--tinted btn--compact" id="btn-footer-graph">Show in Graph</button>
          ${n.path !== 'INDEX.md' && n.path !== 'ARCHITECTURE.md' ? '<button type="button" class="btn btn--plain btn--compact" id="btn-footer-delete" style="color:var(--red-text)">Move to Trash</button>' : ''}
        </div>
      </div>
    `;

  container.innerHTML = `
    ${conflictCallout}
    <article>
      <header class="note-header">
        <div class="note-meta-bar">
          <span class="t-footnote t-secondary">${escapeHtml(folderLabel(n.folder))}</span>
          ${n.updated ? `<span class="t-footnote t-secondary">· Updated ${escapeHtml(n.updated)}</span>` : ''}
          <span class="t-footnote t-secondary">· ${n.words} words</span>
          ${syncPill}
        </div>
        <h1 class="t-large-title">${escapeHtml(n.title)}</h1>
        ${tagsHtml}
      </header>
      <div class="markdown-body" id="markdown-body">${renderedHtml}</div>
      ${backlinksSection}
      ${footerActions}
    </article>
  `;

  container.querySelectorAll('[data-wikilink]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetPath = btn.dataset.targetPath;
      const targetTitle = btn.dataset.wikilink;
      if (targetPath) {
        openNote(targetPath, true);
      } else if (!IS_STATIC) {
        openNewNoteSheet({ title: targetTitle, folder: '10-notes' });
      }
    });
  });

  container.querySelectorAll('[data-inline-tag]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.tag = btn.dataset.inlineTag;
      state.folder = '__all__';
      el('app-root').dataset.mobileDetail = 'false';
      refreshView();
    });
  });

  container.querySelectorAll('[data-backlink-path]').forEach((btn) => {
    btn.addEventListener('click', () => openNote(btn.dataset.backlinkPath, true));
  });

  el('btn-open-conflict')?.addEventListener('click', () => openConflictSheet(d.conflict));
  el('btn-footer-edit')?.addEventListener('click', () => enterEditMode());
  el('btn-footer-archive')?.addEventListener('click', () => openArchiveSheet());
  el('btn-footer-graph')?.addEventListener('click', () => {
    state.graphCenter = n.title;
    state.view = 'graph';
    refreshView();
  });
  el('btn-footer-delete')?.addEventListener('click', () => openDeleteSheet());

  renderInspector();
}

async function renderGraphView() {
  updateDetailToolbar();
  const data = await fetchGraph();
  state.graphData = data;

  // Populate focal-note switcher in Graph view
  const centerSelect = el('graph-center-select');
  if (centerSelect) {
    const titles = Array.from(new Set(state.allNotesLookup.keys())).sort((a, b) => a.localeCompare(b));
    centerSelect.innerHTML = titles
      .map((t) => `<option value="${escapeHtml(t)}" ${t === data.center ? 'selected' : ''}>${escapeHtml(t)}</option>`)
      .join('');
    centerSelect.hidden = titles.length === 0;
  }

  const wrap = el('graph-canvas-wrap');
  const selectedCard = el('graph-selected-card');
  selectedCard.hidden = true;

  renderNeighborGraph(wrap, data, (node) => {
    selectedCard.hidden = false;
    selectedCard.innerHTML = `
      <div>
        <p class="t-footnote t-secondary">${escapeHtml(folderLabel(node.folder))} · ${node.degree} ${node.degree === 1 ? 'link' : 'links'}</p>
        <h2 class="t-title-3">${escapeHtml(node.title)}</h2>
      </div>
      <div class="graph-controls-row">
        <button type="button" class="btn btn--tinted btn--compact" id="btn-graph-recenter">Center Graph</button>
        <button type="button" class="btn btn--prominent btn--compact" id="btn-graph-open">Open Note</button>
      </div>
    `;
    el('btn-graph-recenter')?.addEventListener('click', () => {
      state.graphCenter = node.title;
      renderGraphView();
    });
    el('btn-graph-open')?.addEventListener('click', () => {
      state.view = 'notes';
      openNote(node.path, true);
    });
  });

  const capNote = data.truncated ? ` (capped from ${data.total_eligible})` : '';
  const nodeWord = data.nodes.length === 1 ? 'node' : 'nodes';
  const edgeWord = data.edges.length === 1 ? 'edge' : 'edges';
  el('graph-meta').textContent =
    `Center: ${data.center || 'None'} · Showing ${data.nodes.length} ${nodeWord}${capNote}, ${data.edges.length} ${edgeWord}`;
}

async function renderVaultHealthView() {
  updateDetailToolbar();
  el('btn-reconcile-manifest').hidden = IS_STATIC;
  el('btn-run-validate').hidden = IS_STATIC;

  const [summary, validation] = await Promise.all([fetchVaultSummary(), fetchValidation()]);
  state.vault = summary;
  state.validation = validation;
  syncBadges();

  const target = el('vault-health-content');
  const errors = (validation.issues || []).filter((i) => i.severity === 'error');
  const warnings = (validation.issues || []).filter((i) => i.severity === 'warning');
  const conflicts = summary.conflicts || [];

  const conflictsHtml = conflicts.length
    ? `
      <p class="list-section-header">Unresolved Conflicts (${conflicts.length})</p>
      <div class="list">
        ${conflicts
          .map(
            (c) => `
            <button type="button" class="list-row" data-resolve-conflict="${escapeHtml(c.path)}">
              <div>
                <div class="t-headline">${escapeHtml(c.path)}</div>
                <div class="t-footnote t-secondary">${escapeHtml(c.reason)}</div>
              </div>
              <span class="status-pill status-pill--error">${ICONS.alert}Resolve</span>
            </button>
          `
          )
          .join('')}
      </div>
    `
    : '';

  const diagnosticsHtml = validation.issues?.length
    ? `
      <p class="list-section-header">Validation Diagnostics (${validation.issues.length})</p>
      <div class="list">
        ${validation.issues
          .map((issue) => {
            const pillClass = issue.severity === 'error' ? 'status-pill--error' : 'status-pill--warn';
            const label = issue.severity === 'error' ? 'Error' : 'Warning';
            const jumpAttr = issue.path ? `data-diag-path="${escapeHtml(issue.path)}"` : '';
            return `
              <button type="button" class="list-row" ${jumpAttr}>
                <div>
                  <div class="t-callout">${escapeHtml(issue.message)}</div>
                  <div class="t-caption-1 t-secondary">${escapeHtml(issue.code)}</div>
                </div>
                <span class="status-pill ${pillClass}">${ICONS.alert}${label}</span>
              </button>
            `;
          })
          .join('')}
      </div>
    `
    : `
      <p class="list-section-header">Validation</p>
      <div class="list">
        <div class="list-row">
          <span>All frontmatter, unique titles, and wikilinks passed</span>
          <span class="status-pill status-pill--ok">${ICONS.check}Passed</span>
        </div>
      </div>
    `;

  const manifestSyncPill = summary.manifest.in_sync
    ? `<span class="status-pill status-pill--ok">${ICONS.check}In Sync</span>`
    : `<span class="status-pill status-pill--warn">${ICONS.alert}Drift Detected</span>`;

  target.innerHTML = `
    <div class="metrics-grid">
      <div class="metric-card">
        <span class="t-footnote t-secondary">Notes</span>
        <span class="metric-value">${summary.note_count}</span>
      </div>
      <div class="metric-card">
        <span class="t-footnote t-secondary">Wikilink Edges</span>
        <span class="metric-value">${summary.edge_count}</span>
      </div>
      <div class="metric-card">
        <span class="t-footnote t-secondary">Errors</span>
        <span class="metric-value" style="color:${errors.length ? 'var(--red-text)' : 'var(--green-text)'}">${errors.length}</span>
      </div>
      <div class="metric-card">
        <span class="t-footnote t-secondary">Conflicts</span>
        <span class="metric-value" style="color:${conflicts.length ? 'var(--red-text)' : 'var(--label)'}">${conflicts.length}</span>
      </div>
    </div>

    ${conflictsHtml}

    <p class="list-section-header">Recovery</p>
    <div class="list">
      <button type="button" class="list-row" id="btn-vault-open-trash">
        <span>Recently Deleted</span>
        <span class="t-secondary">${summary.trash_count || 0} ${summary.trash_count === 1 ? 'note' : 'notes'} <span class="chevron" aria-hidden="true">›</span></span>
      </button>
    </div>

    ${diagnosticsHtml}

    <p class="list-section-header">Three-Way Merge Manifest</p>
    <div class="list">
      <div class="list-row">
        <span>Manifest Status</span>
        ${manifestSyncPill}
      </div>
      <div class="list-row">
        <span>Tracked Notes</span>
        <span class="t-secondary">${summary.manifest.tracked_count}</span>
      </div>
      <div class="list-row">
        <span>Modified / Added / Removed</span>
        <span class="t-secondary">${summary.manifest.modified.length} / ${summary.manifest.added.length} / ${summary.manifest.removed.length}</span>
      </div>
      <div class="list-row">
        <span>Warnings</span>
        <span class="t-secondary">${warnings.length}</span>
      </div>
    </div>
  `;

  target.querySelectorAll('[data-resolve-conflict]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const c = conflicts.find((item) => item.path === btn.dataset.resolveConflict);
      if (c) openConflictSheet(c);
    });
  });

  target.querySelectorAll('[data-diag-path]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const p = btn.dataset.diagPath;
      if (p && p.endsWith('.md')) {
        state.view = 'notes';
        openNote(p, true);
      }
    });
  });

  el('btn-vault-open-trash')?.addEventListener('click', () => {
    state.view = 'trash';
    refreshView();
  });
}

async function renderTrashView() {
  updateDetailToolbar();
  const data = await fetchTrashList();
  state.trash = data;

  el('trash-retention-copy').textContent =
    `Notes stay here for ${data.retention_days} days before they are permanently deleted.`;
  const emptyBtn = el('btn-empty-trash');
  emptyBtn.hidden = IS_STATIC || !data.items.length;

  const container = el('trash-content');
  if (!data.items.length) {
    container.innerHTML = `
      <div class="empty-state">
        <span class="empty-state-icon">${ICONS.trash}</span>
        <h2 class="t-title-3">Recently Deleted Is Empty</h2>
        <p class="t-subhead t-secondary">Notes you delete stay here for ${data.retention_days} days so you can restore them anytime.</p>
      </div>
    `;
    return;
  }

  container.innerHTML = `
    <p class="list-section-header">Deleted Notes (${data.items.length})</p>
    <div class="list">
      ${data.items
        .map((item) => {
          const days = item.days_remaining;
          const daysText = days === 1 ? '1 day left' : `${days} days left`;
          const pillCls = days <= 5 ? 'status-pill--warn' : 'status-pill--info';
          return `
            <div class="list-row trash-row">
              <button type="button" class="list-row note-row" style="padding:0;min-height:44px;flex:1" data-trash-preview="${escapeHtml(item.id)}">
                <div class="note-row-top">
                  <span class="note-row-title">${escapeHtml(item.title)}</span>
                </div>
                ${item.excerpt ? `<span class="note-row-excerpt">${escapeHtml(item.excerpt)}</span>` : ''}
                <div class="note-row-meta">
                  <span>${escapeHtml(folderLabel(item.folder))}</span>
                  <span>· ${escapeHtml(item.original_path)}</span>
                </div>
              </button>
              <div class="trash-row-actions">
                <span class="status-pill ${pillCls}">${ICONS.clock}${escapeHtml(daysText)}</span>
                ${IS_STATIC ? '' : `<button type="button" class="btn btn--tinted btn--compact" data-trash-restore="${escapeHtml(item.id)}">Restore</button>`}
              </div>
            </div>
          `;
        })
        .join('')}
    </div>
  `;

  container.querySelectorAll('[data-trash-preview]').forEach((btn) => {
    btn.addEventListener('click', () => openTrashPreviewSheet(btn.dataset.trashPreview));
  });
  container.querySelectorAll('[data-trash-restore]').forEach((btn) => {
    btn.addEventListener('click', () => restoreTrashedNote(btn.dataset.trashRestore));
  });
}

async function openTrashPreviewSheet(trashId) {
  try {
    const detail = await fetchTrashDetail(trashId);
    state.activeTrashPreview = detail;
    const item = detail.item;
    const days = item.days_remaining;
    const daysText = days === 1 ? '1 day left' : `${days} days left`;
    const pillCls = days <= 5 ? 'status-pill--warn' : 'status-pill--info';

    const deletedDate = item.deleted_at ? item.deleted_at.slice(0, 10) : '';
    el('sheet-trash-preview-title').textContent = item.title;
    el('trash-preview-meta').innerHTML = `
      <span class="t-footnote t-secondary">${escapeHtml(item.original_path)}</span>
      ${deletedDate ? `<span class="t-footnote t-secondary">· Deleted ${escapeHtml(deletedDate)}</span>` : ''}
      <span class="t-footnote t-secondary">· ${item.words} ${item.words === 1 ? 'word' : 'words'}</span>
      <span class="status-pill ${pillCls}">${ICONS.clock}${escapeHtml(daysText)}</span>
    `;
    el('trash-preview-body').innerHTML = renderMarkdown(detail.body, state.allNotesLookup);
    el('btn-trash-preview-restore').hidden = IS_STATIC;
    el('trash-preview-footer').hidden = IS_STATIC;
    openSheet('sheet-trash-preview');
  } catch (err) {
    showStatus(err.message || 'Unable to preview deleted note', 'error');
  }
}

async function restoreTrashedNote(trashId) {
  if (IS_STATIC) return;
  const res = await apiFetch(`/api/trash/${encodeURIComponent(trashId)}/restore`, {
    method: 'POST',
    body: '{}',
  });
  if (!res.ok) {
    showStatus(res.data.error || 'Unable to restore note', 'error');
    return;
  }
  closeSheets();
  showStatus(`Restored "${res.data.detail.note.title}".`, 'ok');
  state.view = 'notes';
  state.folder = res.data.detail.note.folder || '__all__';
  await refreshMetadataOnly();
  await openNote(res.data.detail.note.path, true);
}

function openPurgeSheet(pending) {
  state.pendingPurge = pending;
  if (pending.mode === 'empty') {
    const count = state.trash?.count || 0;
    el('sheet-purge-title').textContent = `Empty Recently Deleted?`;
    el('purge-confirm-desc').textContent =
      `This permanently deletes all ${count} ${count === 1 ? 'note' : 'notes'} from Recently Deleted. This cannot be undone from the app.`;
    el('btn-confirm-purge').textContent = 'Empty Trash';
  } else {
    el('sheet-purge-title').textContent = 'Delete Permanently?';
    el('purge-confirm-desc').textContent =
      `"${pending.item.title}" will be permanently removed from Recently Deleted. This cannot be undone from the app.`;
    el('btn-confirm-purge').textContent = 'Delete Permanently';
  }
  openSheet('sheet-purge');
}

/* ---------- Navigation & State Actions ---------- */

async function openNote(relPath, activateMobileDetail = false) {
  try {
    state.selectedPath = relPath;
    state.mode = 'read';
    state.detail = await fetchNoteDetail(relPath);
    state.draftContent = state.detail.raw;
    state.graphCenter = state.detail.note.title;
    if (activateMobileDetail) {
      el('app-root').dataset.mobileDetail = 'true';
    }
    el('app-root').dataset.view = 'notes';
    el('view-note').hidden = false;
    el('view-graph').hidden = true;
    el('view-vault').hidden = true;
    el('view-trash').hidden = true;
    renderSidebar();
    renderNoteList();
    renderNoteDetail();
    const workspace = el('workspace-main');
    if (workspace) workspace.scrollTop = 0;
    window.scrollTo(0, 0);
  } catch (err) {
    showStatus(err.message || 'Unable to open note', 'error');
  }
}

function enterEditMode() {
  if (!state.detail || IS_STATIC) return;
  state.mode = 'edit';
  state.draftContent = state.detail.raw;
  renderNoteDetail();
}

function exitEditMode() {
  state.mode = 'read';
  if (state.detail) state.draftContent = state.detail.raw;
  renderNoteDetail();
}

async function saveCurrentNote() {
  if (!state.detail || IS_STATIC) return;
  const relPath = state.detail.note.path;
  const encoded = relPath.split('/').map(encodeURIComponent).join('/');
  const res = await apiFetch(`/api/notes/${encoded}`, {
    method: 'PUT',
    body: JSON.stringify({
      content: state.draftContent,
      base_hash: state.detail.hash,
      touch_updated: true,
    }),
  });

  if (res.status === 409 && res.data.conflict) {
    state.detail.conflict = res.data.conflict;
    renderNoteDetail();
    openConflictSheet(res.data.conflict);
    showStatus('Sync conflict detected — both versions preserved.', 'error');
    await refreshMetadataOnly();
    return;
  }

  if (!res.ok) {
    showStatus(res.data.error || 'Unable to save note', 'error');
    return;
  }

  state.detail = res.data.detail;
  state.draftContent = state.detail.raw;
  state.mode = 'read';
  showStatus('Saved changes cleanly.', 'ok');
  await refreshMetadataOnly();
  renderNoteDetail();
}

async function refreshMetadataOnly() {
  state.vault = await fetchVaultSummary();
  await fetchAllNotesLookup();
  state.notes = await fetchNotes();
  renderSidebar();
  renderNoteList();
}

async function refreshView() {
  const root = el('app-root');
  root.dataset.view = state.view;
  el('view-note').hidden = state.view !== 'notes';
  el('view-graph').hidden = state.view !== 'graph';
  el('view-vault').hidden = state.view !== 'vault';
  el('view-trash').hidden = state.view !== 'trash';

  try {
    state.vault = await fetchVaultSummary();
    await fetchAllNotesLookup();
    renderSidebar();

    if (state.view === 'notes') {
      state.notes = await fetchNotes();
      renderNoteList();
      if (state.selectedPath && state.notes.some((n) => n.path === state.selectedPath)) {
        state.detail = await fetchNoteDetail(state.selectedPath);
        state.draftContent = state.detail.raw;
      } else if (state.notes.length && window.innerWidth >= 900) {
        state.selectedPath = state.notes[0].path;
        state.detail = await fetchNoteDetail(state.selectedPath);
        state.draftContent = state.detail.raw;
      } else if (!state.notes.length) {
        state.selectedPath = null;
        state.detail = null;
      }
      renderNoteList();
      renderNoteDetail();
    } else if (state.view === 'graph') {
      await renderGraphView();
    } else if (state.view === 'vault') {
      await renderVaultHealthView();
    } else if (state.view === 'trash') {
      await renderTrashView();
    }
    const workspace = el('workspace-main');
    if (workspace) workspace.scrollTop = 0;
    window.scrollTo(0, 0);
  } catch (err) {
    showStatus(err.message || 'Unable to load vault data', 'error');
  }
}

/* ---------- Modal Sheets ---------- */

function closeSheets() {
  el('sheet-backdrop').hidden = true;
  document.querySelectorAll('#sheet-backdrop .sheet').forEach((s) => {
    s.hidden = true;
  });
}

function openSheet(sheetId) {
  closeSheets();
  el('sheet-backdrop').hidden = false;
  const sheet = el(sheetId);
  sheet.hidden = false;
  const firstInput = sheet.querySelector('input, textarea, select, button');
  firstInput?.focus();
}

function openNewNoteSheet(prefill = {}) {
  if (IS_STATIC) return;
  el('new-note-title').value = prefill.title || '';
  el('new-note-folder').value = prefill.folder || (state.folder !== '__all__' && state.folder ? state.folder : '00-inbox');
  el('new-note-tags').value = prefill.tags || '';
  el('new-note-body').value = prefill.body || '';
  el('new-note-error').hidden = true;
  openSheet('sheet-new-note');
  el('new-note-title').focus();
}

function openArchiveSheet() {
  if (!state.detail || IS_STATIC) return;
  el('archive-note-desc').textContent = `Move "${state.detail.note.title}" out of Inbox while preserving links and frontmatter.`;
  el('archive-tags').value = '';
  el('archive-error').hidden = true;
  openSheet('sheet-archive');
}

function openDeleteSheet() {
  if (!state.detail || IS_STATIC) return;
  const days = state.vault?.trash_retention_days || 30;
  el('delete-note-desc').textContent = `"${state.detail.note.title}" will stay in Recently Deleted for ${days} days and can be restored anytime.`;
  openSheet('sheet-delete');
}

function renderColorizedDiff(diffText) {
  if (!diffText || !diffText.trim()) {
    return '<span class="t-secondary">No line differences available.</span>';
  }
  return diffText
    .split('\n')
    .map((line) => {
      let cls = 'diff-line';
      if (line.startsWith('+++') || line.startsWith('---') || line.startsWith('@@')) {
        cls += ' diff-line--meta';
      } else if (line.startsWith('+')) {
        cls += ' diff-line--add';
      } else if (line.startsWith('-')) {
        cls += ' diff-line--del';
      }
      return `<span class="${cls}">${escapeHtml(line)}</span>`;
    })
    .join('');
}

function openConflictSheet(conflict) {
  state.activeConflict = conflict;
  const vState = conflict.vault_state || 'active';
  const wState = conflict.view_state || 'active';
  const reasonCap = conflict.reason ? conflict.reason.charAt(0).toUpperCase() + conflict.reason.slice(1) : 'Sync conflict';
  el('conflict-reason').textContent = `${conflict.path} — ${reasonCap}. Base ${conflict.base_hash || 'none'} · Vault ${vState} · View ${wState}.`;
  el('conflict-vault-pre').textContent =
    vState === 'purged'
      ? '(Permanently deleted in vault)'
      : vState === 'trashed'
        ? `[In Recently Deleted]\n\n${conflict.vault_content ?? ''}`
        : (conflict.vault_content ?? '(Deleted in vault)');
  el('conflict-view-pre').textContent =
    wState === 'purged'
      ? '(Permanently deleted in view)'
      : wState === 'trashed'
        ? `[Moved to Recently Deleted]\n\n${conflict.view_content ?? ''}`
        : (conflict.view_content ?? '(Deleted in view)');
  el('btn-keep-vault').textContent =
    vState === 'trashed' ? 'Keep in Trash' : vState === 'purged' ? 'Confirm Permanent Delete' : 'Keep Vault';
  el('btn-keep-view').textContent =
    wState === 'trashed' ? 'Move to Trash' : wState === 'purged' ? 'Confirm Permanent Delete' : 'Keep View';
  el('conflict-diff-pre').innerHTML = renderColorizedDiff(conflict.diff);
  el('conflict-merged-editor').value = conflict.view_content ?? conflict.vault_content ?? '';
  switchConflictTab('compare');
  openSheet('sheet-conflict');
}

function switchConflictTab(tabName) {
  document.querySelectorAll('#conflict-tabs button').forEach((b) => {
    b.setAttribute('aria-pressed', String(b.dataset.ctab === tabName));
  });
  el('conflict-panel-compare').hidden = tabName !== 'compare';
  el('conflict-panel-diff').hidden = tabName !== 'diff';
  el('conflict-panel-merge').hidden = tabName !== 'merge';
  // Show prominent "Save Merged" only when actively editing a custom merge (safer default!)
  el('btn-resolve-merged').hidden = tabName !== 'merge';
}

async function resolveActiveConflict(strategy) {
  const c = state.activeConflict;
  if (!c || IS_STATIC) return;
  const encoded = c.path.split('/').map(encodeURIComponent).join('/');
  const payload = { strategy };
  if (strategy === 'merged') {
    payload.content = el('conflict-merged-editor').value;
  }
  const res = await apiFetch(`/api/notes/${encoded}/resolve`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    showStatus(res.data.error || 'Unable to resolve conflict', 'error');
    return;
  }
  closeSheets();
  state.activeConflict = null;
  state.mode = 'read';
  showStatus(`Conflict resolved (${strategy}).`, 'ok');
  await refreshView();
  if (res.data.detail) {
    state.detail = res.data.detail;
    state.draftContent = state.detail.raw;
    renderNoteDetail();
  }
}

/* ---------- Event Binding ---------- */

function bindEvents() {
  // Sidebar Explore navigation
  document.querySelectorAll('#sidebar [data-nav]').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.view = btn.dataset.nav;
      refreshView();
    });
  });

  // Compact bottom tab bar
  document.querySelectorAll('#tabbar .tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      const target = tab.dataset.tab;
      el('app-root').dataset.mobileDetail = 'false';
      if (target === 'notes') {
        state.view = 'notes';
        if (state.folder === '00-inbox') state.folder = '__all__';
      } else if (target === 'inbox') {
        state.view = 'notes';
        state.folder = '00-inbox';
        state.tag = null;
      } else if (target === 'graph') {
        state.view = 'graph';
      } else if (target === 'vault') {
        state.view = 'vault';
      }
      refreshView();
    });
  });

  // Sidebar collapse toggles
  const toggleSidebar = () => {
    const root = el('app-root');
    const hidden = root.dataset.sidebarHidden === 'true';
    root.dataset.sidebarHidden = String(!hidden);
  };
  el('btn-toggle-sidebar-list').addEventListener('click', toggleSidebar);
  el('btn-toggle-sidebar-detail').addEventListener('click', toggleSidebar);

  // Mobile back button
  el('btn-mobile-back').addEventListener('click', () => {
    if (state.view === 'trash') {
      state.view = 'vault';
      refreshView();
      return;
    }
    el('app-root').dataset.mobileDetail = 'false';
    if (state.mode === 'edit') exitEditMode();
  });

  // Search
  let searchTimer = null;
  const searchInput = el('search-input');
  const clearBtn = el('btn-search-clear');
  searchInput.addEventListener('input', () => {
    state.query = searchInput.value;
    clearBtn.hidden = !state.query;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(async () => {
      state.notes = await fetchNotes();
      renderNoteList();
    }, 120);
  });
  clearBtn.addEventListener('click', async () => {
    searchInput.value = '';
    state.query = '';
    clearBtn.hidden = true;
    state.notes = await fetchNotes();
    renderNoteList();
    searchInput.focus();
  });

  el('btn-clear-filter').addEventListener('click', async () => {
    state.tag = null;
    state.query = '';
    searchInput.value = '';
    clearBtn.hidden = true;
    await refreshView();
  });

  // Sort segmented control
  el('sort-segmented').addEventListener('click', async (e) => {
    const btn = e.target.closest('button[data-sort]');
    if (!btn) return;
    state.sort = btn.dataset.sort;
    el('sort-segmented').querySelectorAll('button').forEach((b) => {
      b.setAttribute('aria-pressed', String(b === btn));
    });
    state.notes = await fetchNotes();
    renderNoteList();
  });

  // Read / Edit segmented control
  el('mode-segmented').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-mode]');
    if (!btn) return;
    if (btn.dataset.mode === 'edit') enterEditMode();
    else exitEditMode();
  });

  // Detail toolbar actions
  el('btn-new-note').addEventListener('click', () => openNewNoteSheet());
  el('btn-new-mobile').addEventListener('click', () => openNewNoteSheet());
  el('btn-save-note').addEventListener('click', () => saveCurrentNote());
  el('btn-cancel-edit').addEventListener('click', () => exitEditMode());
  el('btn-archive-note').addEventListener('click', () => openArchiveSheet());
  el('btn-toggle-inspector').addEventListener('click', () => {
    state.inspectorOpen = !state.inspectorOpen;
    updateDetailToolbar();
    renderInspector();
  });

  // Graph controls
  el('graph-center-select')?.addEventListener('change', (e) => {
    state.graphCenter = e.target.value;
    renderGraphView();
  });
  el('graph-depth-segmented').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-depth]');
    if (!btn) return;
    state.graphDepth = Number(btn.dataset.depth);
    el('graph-depth-segmented').querySelectorAll('button').forEach((b) => {
      b.setAttribute('aria-pressed', String(b === btn));
    });
    renderGraphView();
  });
  el('graph-limit-select').addEventListener('change', (e) => {
    state.graphLimit = Number(e.target.value);
    renderGraphView();
  });

  // Vault health actions
  el('btn-run-validate').addEventListener('click', async () => {
    await renderVaultHealthView();
    showStatus('Validation completed.', 'ok');
  });
  el('btn-reconcile-manifest').addEventListener('click', async () => {
    const res = await apiFetch('/api/sync/manifest', { method: 'POST', body: '{}' });
    if (!res.ok) {
      showStatus(res.data.error || 'Unable to update manifest', 'error');
      return;
    }
    showStatus(`Updated manifest base for ${res.data.count} notes.`, 'ok');
    await renderVaultHealthView();
  });

  // Modal sheets close
  el('sheet-backdrop').addEventListener('click', (e) => {
    if (e.target === el('sheet-backdrop') || e.target.closest('[data-close-sheet]')) {
      closeSheets();
    }
  });

  // Create Note Form
  el('form-new-note').addEventListener('submit', async (e) => {
    e.preventDefault();
    const title = el('new-note-title').value.trim();
    const folder = el('new-note-folder').value;
    const tags = el('new-note-tags').value.split(',').map((t) => t.trim()).filter(Boolean);
    const body = el('new-note-body').value;
    const errEl = el('new-note-error');
    errEl.hidden = true;

    const res = await apiFetch('/api/notes', {
      method: 'POST',
      body: JSON.stringify({ title, folder, tags, body }),
    });
    if (!res.ok) {
      errEl.textContent = res.data.error || 'Unable to create note';
      errEl.hidden = false;
      return;
    }
    closeSheets();
    state.view = 'notes';
    state.folder = folder;
    state.tag = null;
    showStatus(`Created "${res.data.note.title}".`, 'ok');
    await refreshMetadataOnly();
    await openNote(res.data.note.path, true);
  });

  // Archive Note Form
  el('form-archive').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!state.detail) return;
    const relPath = state.detail.note.path;
    const encoded = relPath.split('/').map(encodeURIComponent).join('/');
    const folder = el('archive-folder').value;
    const tags = el('archive-tags').value.split(',').map((t) => t.trim()).filter(Boolean);
    const errEl = el('archive-error');
    errEl.hidden = true;

    const res = await apiFetch(`/api/notes/${encoded}/archive`, {
      method: 'POST',
      body: JSON.stringify({ folder, tags }),
    });
    if (!res.ok) {
      errEl.textContent = res.data.error || 'Unable to archive note';
      errEl.hidden = false;
      return;
    }
    closeSheets();
    showStatus(`Archived to ${res.data.note.path}.`, 'ok');
    state.folder = folder;
    await refreshMetadataOnly();
    await openNote(res.data.note.path, true);
  });

  // Move to Trash Confirm (Reversible 30-day soft delete + Undo banner)
  el('btn-confirm-delete').addEventListener('click', async () => {
    if (!state.detail) return;
    const deletedTitle = state.detail.note.title;
    const relPath = state.detail.note.path;
    const encoded = relPath.split('/').map(encodeURIComponent).join('/');
    const res = await apiFetch(`/api/notes/${encoded}?base_hash=${encodeURIComponent(state.detail.hash)}`, {
      method: 'DELETE',
    });
    closeSheets();
    if (res.status === 409 && res.data.conflict) {
      openConflictSheet(res.data.conflict);
      showStatus('File changed on disk before delete — conflict preserved.', 'error');
      return;
    }
    if (!res.ok) {
      showStatus(res.data.error || 'Unable to move note to Recently Deleted', 'error');
      return;
    }
    const trashId = res.data.item?.id;
    state.selectedPath = null;
    state.detail = null;
    el('app-root').dataset.mobileDetail = 'false';
    await refreshView();
    showStatus(
      `Moved "${deletedTitle}" to Recently Deleted.`,
      'ok',
      trashId ? { label: 'Undo', onClick: () => restoreTrashedNote(trashId) } : null
    );
  });

  // Trash actions
  el('btn-empty-trash').addEventListener('click', () => openPurgeSheet({ mode: 'empty' }));
  el('btn-trash-preview-restore').addEventListener('click', () => {
    if (state.activeTrashPreview?.item?.id) {
      restoreTrashedNote(state.activeTrashPreview.item.id);
    }
  });
  el('btn-trash-preview-purge').addEventListener('click', () => {
    if (state.activeTrashPreview?.item) {
      openPurgeSheet({ mode: 'single', item: state.activeTrashPreview.item });
    }
  });
  el('btn-confirm-purge').addEventListener('click', async () => {
    const pending = state.pendingPurge;
    if (!pending || IS_STATIC) return;
    let res;
    if (pending.mode === 'empty') {
      res = await apiFetch('/api/trash/empty', { method: 'POST', body: '{}' });
    } else {
      res = await apiFetch(`/api/trash/${encodeURIComponent(pending.item.id)}`, { method: 'DELETE' });
    }
    closeSheets();
    state.pendingPurge = null;
    state.activeTrashPreview = null;
    if (!res.ok) {
      showStatus(res.data.error || 'Unable to permanently delete', 'error');
      return;
    }
    showStatus(
      pending.mode === 'empty'
        ? `Emptied Recently Deleted (${res.data.purged_count} permanently removed).`
        : `Permanently deleted "${pending.item.title}".`,
      'ok'
    );
    await refreshView();
  });

  // Conflict Resolution Sheet Controls
  el('conflict-tabs').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-ctab]');
    if (btn) switchConflictTab(btn.dataset.ctab);
  });
  el('btn-keep-vault').addEventListener('click', () => resolveActiveConflict('vault'));
  el('btn-keep-view').addEventListener('click', () => resolveActiveConflict('view'));
  el('btn-resolve-merged').addEventListener('click', () => resolveActiveConflict('merged'));

  // Keyboard shortcuts (keyboards.md)
  document.addEventListener('keydown', (e) => {
    const inInput = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName || '');
    const meta = e.metaKey || e.ctrlKey;

    if (e.key === 'Escape') {
      if (!el('sheet-backdrop').hidden) {
        closeSheets();
      } else if (state.mode === 'edit') {
        exitEditMode();
      }
      return;
    }

    if (meta && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      state.view = 'notes';
      el('search-input').focus();
      el('search-input').select();
      return;
    }

    if (meta && e.key === '\\') {
      e.preventDefault();
      toggleSidebar();
      return;
    }

    if (meta && e.key.toLowerCase() === 's' && state.mode === 'edit') {
      e.preventDefault();
      saveCurrentNote();
      return;
    }

    if (inInput) return;

    if (e.key === '/') {
      e.preventDefault();
      el('search-input').focus();
    } else if (e.key.toLowerCase() === 'n' && !IS_STATIC) {
      e.preventDefault();
      openNewNoteSheet();
    } else if (e.key.toLowerCase() === 'e' && state.view === 'notes' && state.detail && !IS_STATIC) {
      e.preventDefault();
      enterEditMode();
    } else if (e.key.toLowerCase() === 'i' && state.view === 'notes' && state.detail) {
      e.preventDefault();
      state.inspectorOpen = !state.inspectorOpen;
      updateDetailToolbar();
      renderInspector();
    }
  });
}

bindEvents();
refreshView();
