/**
 * AI Notes — Apple HIG / Liquid Glass Web Application
 * Supports both live local server mode (full read/write + 4-state 3-way merge sync)
 * and standalone static snapshot export mode (window.__AI_NOTES_SNAPSHOT__).
 */

import { escapeHtml, renderMarkdown, slugifyHeading } from './markdown.js';
import { renderNeighborGraph } from './graph.js';

const ICONS = {
  all: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 4h12a2 2 0 0 1 2 2v14l-4-2.5L12 20l-4-2.5L4 20V6a2 2 0 0 1 2-2z"/></svg>',
  inbox: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 13h4l2 3h4l2-3h4"/><path d="M5.5 5h13l1.5 8v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-5z"/></svg>',
  notes: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 4h9l4 4v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/><path d="M14 4v5h5M8 13h8M8 17h5"/></svg>',
  projects: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/></svg>',
  people: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="3.5"/><path d="M5 19.5c1.2-3.2 4-4.5 7-4.5s5.8 1.3 7 4.5"/></svg>',
  system: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M9 9h6M9 13h6M9 17h4"/></svg>',
  graph: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="2.75"/><circle cx="5" cy="6" r="2"/><circle cx="19" cy="7" r="2"/><circle cx="6" cy="18" r="2"/><circle cx="18.5" cy="17.5" r="2"/><path d="M9.8 10.2 6.6 7.5M14.3 10.5 17.3 8.3M9.9 13.9 7.4 16.5M14.2 13.8 17 16.1"/></svg>',
  shield: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 4.5 6.2v5.3c0 4.6 3.2 8.8 7.5 9.8 4.3-1 7.5-5.2 7.5-9.8V6.2L12 3z"/><path d="m9 12 2 2 4-4"/></svg>',
  check: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m4.5 10.5 3.5 3.5 7.5-8"/></svg>',
  alert: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 3.2 17.5 16H2.5L10 3.2z"/><path d="M10 8v3.5M10 14h.01"/></svg>',
  link: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8.5 11.5 11.5 8.5"/><path d="M7.5 14.5 6 16a2.8 2.8 0 0 1-4-4l1.5-1.5M12.5 5.5 14 4a2.8 2.8 0 1 1 4 4l-1.5 1.5"/></svg>',
  clock: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="M10 6v4l2.5 1.5"/></svg>',
  trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/><path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12"/></svg>',
  plus: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg>',
  edit: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13.5 3.5 16.5 6.5 7 16H4v-3l9.5-9.5z"/></svg>',
  image: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="14" height="12" rx="2"/><circle cx="7.5" cy="8.5" r="1.2"/><path d="m4.5 14 3.5-3.5 2.5 2.5 2-2 3 3"/></svg>',
};

const STATIC_SNAPSHOT = typeof window !== 'undefined' ? window.__AI_NOTES_SNAPSHOT__ || null : null;
const IS_STATIC = Boolean(STATIC_SNAPSHOT);
const ALLOWED_IMAGE_MIME = new Set(['image/png', 'image/jpeg', 'image/gif', 'image/webp']);
const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const DRAFT_KEY_PREFIX = 'ai-notes:draft:';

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
  allNotesList: [],
  allNotesLookup: new Map(),
  selectedPath: null,
  detail: null,
  draftContent: '',
  draftSaveTimer: null,
  pendingUnsavedAction: null,
  graphDepth: 2,
  graphLimit: 40,
  graphCenter: null,
  graphData: null,
  validation: null,
  trash: null,
  activeTrashPreview: null,
  pendingPurge: null,
  activeConflict: null,
  statusTimer: null,
  lastFocusedBeforeSheet: null,
  headerTitleObserver: null,
  syncing: false,
  selectionMode: false,
  selectedPaths: new Set(),
  lastClickedPath: null,
  sidebarHiddenBeforeListCollapse: false,
  pendingBatchTrash: false,
  graphNodeSelected: false,
  autocomplete: {
    open: false,
    mode: null,             // 'wikilink' | 'tag'
    startIndex: 0,
    query: '',
    items: [],
    activeIndex: 0,
  },
  palette: {
    open: false,
    query: '',
    items: [],
    activeIndex: 0,
  },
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

/* ---------- Unsaved Guard & LocalStorage Draft Persistence ---------- */

function isEditorDirty() {
  return (
    !IS_STATIC &&
    state.mode === 'edit' &&
    Boolean(state.detail) &&
    state.draftContent !== state.detail.raw
  );
}

function draftKey(relPath) {
  return `${DRAFT_KEY_PREFIX}${relPath}`;
}

function saveLocalDraft(relPath, content, baseHash) {
  if (IS_STATIC || !relPath) return;
  try {
    localStorage.setItem(
      draftKey(relPath),
      JSON.stringify({
        content,
        baseHash,
        savedAt: new Date().toISOString(),
      })
    );
  } catch {
    // Ignore storage quota or private-mode restrictions gracefully
  }
}

function loadLocalDraft(relPath) {
  if (IS_STATIC || !relPath) return null;
  try {
    const raw = localStorage.getItem(draftKey(relPath));
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed.content === 'string') return parsed;
  } catch {
    // Ignore corrupt draft payload
  }
  return null;
}

function clearLocalDraft(relPath) {
  if (!relPath) return;
  try {
    localStorage.removeItem(draftKey(relPath));
  } catch {
    // Ignore
  }
}

function scheduleDraftSave() {
  if (!state.detail || IS_STATIC) return;
  const relPath = state.detail.note.path;
  const baseHash = state.detail.hash;
  clearTimeout(state.draftSaveTimer);
  state.draftSaveTimer = setTimeout(() => {
    if (state.draftContent === state.detail?.raw) {
      clearLocalDraft(relPath);
    } else {
      saveLocalDraft(relPath, state.draftContent, baseHash);
    }
  }, 220);
}

function updateDirtyIndicator() {
  const pill = el('editor-dirty-pill');
  if (!pill) return;
  pill.hidden = !isEditorDirty();
}

function guardUnsaved(nextAction) {
  if (!isEditorDirty()) {
    nextAction();
    return;
  }
  state.pendingUnsavedAction = nextAction;
  const title = state.detail?.note?.title || 'this note';
  el('unsaved-desc').textContent = `Your edits to "${title}" haven't been saved yet.`;
  openSheet('sheet-unsaved');
}

function formatDraftTime(isoString) {
  if (!isoString) return '';
  try {
    const d = new Date(isoString);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

/* ---------- Literal Source Editor Guard (Prevents Smart Dashes / Quotes / Auto-Substitution) ---------- */

const SMART_PUNCT_RE = /[—–“”‘’…]/;

function attachLiteralSourceGuard(textarea) {
  if (!textarea || textarea.dataset.literalGuarded === 'true') return;
  textarea.dataset.literalGuarded = 'true';
  textarea.setAttribute('spellcheck', 'false');
  textarea.setAttribute('autocorrect', 'off');
  textarea.setAttribute('autocapitalize', 'off');
  textarea.setAttribute('autocomplete', 'off');

  textarea.addEventListener('beforeinput', (e) => {
    // Never interfere with CJK / dead-key IME composition or intentional paste
    if (e.isComposing || e.inputType === 'insertFromPaste' || e.inputType === 'insertCompositionText') {
      return;
    }
    const data = typeof e.data === 'string' ? e.data : '';
    if (!data) return;

    // Block OS smart punctuation auto-replacement (e.g., --- -> —, -- -> –, "..." -> “...”)
    if (e.inputType === 'insertReplacementText' && SMART_PUNCT_RE.test(data)) {
      e.preventDefault();
      return;
    }

    // Some WebKit builds deliver smart-dash conversion as insertText replacing preceding '-' characters
    if (e.inputType === 'insertText' && (data === '—' || data === '–')) {
      const start = textarea.selectionStart ?? 0;
      const end = textarea.selectionEnd ?? start;
      const prevChar = start > 0 ? textarea.value[start - 1] : '';
      const hasRange = end > start && /^-+$/.test(textarea.value.slice(start, end));
      if (prevChar === '-' || hasRange) {
        e.preventDefault();
        const insertStr = hasRange ? `${textarea.value.slice(start, end)}-` : '-';
        const before = textarea.value.slice(0, start);
        const after = textarea.value.slice(end);
        textarea.value = before + insertStr + after;
        const nextPos = before.length + insertStr.length;
        textarea.setSelectionRange(nextPos, nextPos);
        textarea.dispatchEvent(new Event('input', { bubbles: true }));
      }
    }
  });
}

/* ---------- Sync Now & Quiet Sidebar Footer ---------- */

function renderSyncStatus() {
  const syncInfo = state.vault?.sync || {};
  const pending = Number(syncInfo.pending || 0);
  const conflicts = Number(syncInfo.conflicts ?? state.vault?.conflict_count ?? 0);
  const lastAt = syncInfo.last_sync_at ? formatDraftTime(syncInfo.last_sync_at) : '';

  document.querySelectorAll('[data-sync-trigger]').forEach((btn) => {
    btn.hidden = IS_STATIC;
    btn.disabled = state.syncing;
    btn.classList.toggle('sync-pill-btn--syncing', state.syncing);
    btn.setAttribute('aria-busy', String(state.syncing));

    const pendingEl = btn.querySelector('[data-sync-pending]');
    const conflictEl = btn.querySelector('[data-sync-conflict]');
    if (pendingEl) {
      pendingEl.textContent = String(pending);
      pendingEl.hidden = pending <= 0;
    }
    if (conflictEl) {
      conflictEl.textContent = String(conflicts);
      conflictEl.hidden = conflicts <= 0;
    }

    const parts = [state.syncing ? 'Syncing vault' : 'Sync vault now'];
    if (pending > 0) parts.push(`${pending} pending`);
    if (conflicts > 0) parts.push(`${conflicts} ${conflicts === 1 ? 'conflict' : 'conflicts'}`);
    const label = parts.join(' · ');
    btn.setAttribute('aria-label', label);
    btn.setAttribute('title', label);
  });

  const footer = el('sidebar-sync-status');
  if (!footer) return;
  if (IS_STATIC) {
    footer.textContent = 'Read-only snapshot';
    footer.title = 'Read-only snapshot';
    return;
  }
  const conflictWord = conflicts === 1 ? 'conflict' : 'conflicts';
  const fullSummary = `${lastAt ? `Synced ${lastAt}` : 'Not synced'} · ${pending} pending${conflicts > 0 ? ` · ${conflicts} ${conflictWord}` : ''}`;
  footer.title = fullSummary;
  if (conflicts > 0) {
    const timePart = lastAt || 'Sync';
    const pendingPart = pending > 0 ? ` · ${pending} pending` : '';
    footer.innerHTML = `${escapeHtml(timePart)}${escapeHtml(pendingPart)} · <span class="sidebar-footer-conflict">${conflicts} ${conflictWord}</span>`;
  } else {
    const timePart = lastAt ? `Synced ${lastAt}` : 'Not synced';
    footer.textContent = `${timePart} · ${pending} pending`;
  }
}

async function runSyncNow() {
  if (IS_STATIC || state.syncing) return;
  state.syncing = true;
  renderSyncStatus();
  try {
    const res = await apiFetch('/api/sync/now', { method: 'POST', body: '{}' });
    if (!res.ok) {
      showStatus(res.data.error || 'Sync failed', 'error');
      return;
    }
    const { imported = 0, written_back = 0, conflicts = 0 } = res.data;
    if (res.data.vault) {
      state.vault = res.data.vault;
    }
    if (state.view === 'notes' && state.mode === 'edit') {
      await fetchAllNotesLookup();
      state.notes = await fetchNotes();
      renderSidebar();
      renderNoteList();
    } else {
      await refreshView();
    }

    if (conflicts > 0) {
      showStatus(
        `Synced · ${imported} imported · ${written_back} written back · ${conflicts} ${conflicts === 1 ? 'conflict' : 'conflicts'}`,
        'error',
        {
          label: 'Inspect',
          onClick: () =>
            guardUnsaved(() => {
              state.view = 'vault';
              state.mode = 'read';
              refreshView();
            }),
        }
      );
    } else if (imported === 0 && written_back === 0) {
      showStatus('Synced · Vault is up to date.', 'ok');
    } else {
      showStatus(
        `Synced · ${imported} imported · ${written_back} written back · 0 conflicts`,
        'ok'
      );
    }
  } catch (err) {
    showStatus(err.message || 'Unable to sync vault', 'error');
  } finally {
    state.syncing = false;
    renderSyncStatus();
  }
}

/* ---------- Multi-Select Batch Mode ---------- */

function setSelectionMode(enabled) {
  if (IS_STATIC && enabled) return;
  state.selectionMode = Boolean(enabled);
  if (!state.selectionMode) {
    state.selectedPaths.clear();
  }
  const pane = el('list-pane');
  if (pane) pane.dataset.selecting = String(state.selectionMode);
  renderNoteList();
  updateDetailToolbar();
}

function updateBatchBar() {
  const selecting = state.selectionMode && !IS_STATIC;
  const bar = el('batch-action-bar');
  const countLabel = el('batch-count-label');
  const moveBtn = el('btn-batch-move');
  const trashBtn = el('btn-batch-trash');
  const selectBtn = el('btn-toggle-select');
  const sortSeg = el('sort-segmented');
  const selBar = el('list-selection-bar');
  const selectAllBtn = el('btn-select-all');

  const visiblePaths = state.notes.map((n) => n.path);
  // Prune any selected path that is no longer in the current filtered list
  for (const p of Array.from(state.selectedPaths)) {
    if (!visiblePaths.includes(p)) state.selectedPaths.delete(p);
  }
  const selCount = state.selectedPaths.size;

  if (sortSeg) sortSeg.hidden = selecting;
  if (selectBtn) selectBtn.hidden = IS_STATIC || selecting || state.notes.length === 0;
  if (selBar) selBar.hidden = !selecting;
  if (selectAllBtn) {
    selectAllBtn.hidden = state.notes.length === 0;
    const allSelected = state.notes.length > 0 && selCount === state.notes.length;
    selectAllBtn.textContent = allSelected ? 'Deselect All' : 'Select All';
  }

  if (bar) bar.hidden = !selecting;
  if (countLabel) countLabel.textContent = `${selCount} selected`;
  if (moveBtn) moveBtn.disabled = selCount === 0;
  if (trashBtn) trashBtn.disabled = selCount === 0;
}

function openBatchMoveSheet() {
  if (!state.selectedPaths.size || IS_STATIC) return;
  const count = state.selectedPaths.size;
  el('batch-move-desc').textContent =
    `Move ${count} selected ${count === 1 ? 'note' : 'notes'} to a folder. All [[wikilinks]] remain intact.`;
  el('batch-move-error').hidden = true;
  if (state.folder && state.folder !== '__all__' && state.folder !== '10-notes') {
    el('batch-move-folder').value = '10-notes';
  }
  openSheet('sheet-batch-move');
}

function openBatchTrashSheet() {
  if (!state.selectedPaths.size || IS_STATIC) return;
  state.pendingBatchTrash = true;
  const count = state.selectedPaths.size;
  const days = state.vault?.trash_retention_days || 30;
  el('sheet-delete-title').textContent =
    count === 1 ? 'Move to Recently Deleted?' : `Move ${count} Notes to Recently Deleted?`;
  el('delete-note-desc').textContent =
    count === 1
      ? `This note will stay in Recently Deleted for ${days} days and can be restored anytime.`
      : `These ${count} notes will stay in Recently Deleted for ${days} days and can be restored anytime.`;
  openSheet('sheet-delete');
}

async function batchRestoreTrashedNotes(trashIds) {
  if (!trashIds?.length || IS_STATIC) return;
  const res = await apiFetch('/api/trash/batch/restore', {
    method: 'POST',
    body: JSON.stringify({ ids: trashIds }),
  });
  if (!res.ok) {
    showStatus(res.data.error || 'Unable to restore notes', 'error');
    return;
  }
  const n = (res.data.restored || []).length;
  showStatus(`Restored ${n} ${n === 1 ? 'note' : 'notes'}.`, 'ok');
  await refreshView();
}

/* ---------- Status Banner ---------- */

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
      clearTimeout(state.statusTimer);
      banner.hidden = true;
      action.onClick();
    });
  }
  el('btn-dismiss-status')?.addEventListener('click', () => {
    clearTimeout(state.statusTimer);
    banner.hidden = true;
  });

  // Pause auto-dismiss while pointer hovers or keyboard focus is inside banner (accessibility.md > Cognitive)
  const startTimer = (ms) => {
    clearTimeout(state.statusTimer);
    state.statusTimer = setTimeout(() => {
      banner.hidden = true;
    }, ms);
  };
  const baseMs = action ? 14000 : 6000;
  banner.onmouseenter = () => clearTimeout(state.statusTimer);
  banner.onfocusin = () => clearTimeout(state.statusTimer);
  banner.onmouseleave = () => {
    if (!banner.hidden && !banner.contains(document.activeElement)) startTimer(6000);
  };
  banner.onfocusout = (e) => {
    if (!banner.hidden && !banner.contains(e.relatedTarget)) startTimer(6000);
  };
  startTimer(baseMs);
}

/* ---------- Fuzzy Matching Helper ---------- */

function fuzzyScore(query, text) {
  const q = query.trim().toLowerCase();
  const t = String(text || '').toLowerCase();
  if (!q) return 1;
  if (t === q) return 100;
  if (t.startsWith(q)) return 85;
  const idx = t.indexOf(q);
  if (idx >= 0) return 65 - Math.min(idx, 30);

  // Ordered subsequence match
  let qi = 0;
  let consecutive = 0;
  let bonus = 0;
  for (let ti = 0; ti < t.length && qi < q.length; ti += 1) {
    if (t[ti] === q[qi]) {
      qi += 1;
      consecutive += 1;
      bonus += consecutive > 1 ? 3 : 1;
      if (ti === 0 || /[\s\-_/#]/.test(t[ti - 1])) bonus += 4;
    } else {
      consecutive = 0;
    }
  }
  if (qi === q.length) {
    return 20 + Math.min(bonus, 35);
  }
  return 0;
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
    : (notes[0]?.title || null);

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
  state.allNotesList = list;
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

  renderSyncStatus();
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
      const targetFolder = btn.dataset.folder;
      guardUnsaved(() => {
        state.view = 'notes';
        state.folder = targetFolder;
        state.tag = null;
        state.mode = 'read';
        el('app-root').dataset.mobileDetail = 'false';
        refreshView();
      });
    });
  });

  document.querySelectorAll('#sidebar [data-nav]').forEach((btn) => {
    const active = state.view === btn.dataset.nav;
    if (active) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  });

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
        guardUnsaved(() => {
          state.view = 'notes';
          state.folder = '__all__';
          state.tag = state.tag === nextTag ? null : nextTag;
          state.mode = 'read';
          el('app-root').dataset.mobileDetail = 'false';
          refreshView();
        });
      });
    });
  }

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
  const mobileHeading = el('mobile-list-heading');
  if (mobileHeading) mobileHeading.textContent = heading;
  const countEl = el('list-count');
  if (countEl) countEl.textContent = String(state.notes.length);
  const mobileCount = el('mobile-list-count');
  if (mobileCount) {
    mobileCount.textContent = `${state.notes.length} ${state.notes.length === 1 ? 'note' : 'notes'}`;
  }

  if (state.selectionMode && !state.notes.length) {
    state.selectionMode = false;
    state.selectedPaths.clear();
    const pane = el('list-pane');
    if (pane) pane.dataset.selecting = 'false';
  }
  updateBatchBar();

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
    const totalVaultNotes = state.vault?.note_count || 0;
    const isFreshVault = !state.query.trim() && !state.tag && state.folder === '__all__' && totalVaultNotes === 0;
    const emptyTitle = state.query.trim()
      ? 'No Matching Notes'
      : isFreshVault
        ? 'Start Your Vault'
        : state.folder === '00-inbox'
          ? 'Inbox Is Clear'
          : `No Notes in ${heading}`;
    const emptyDesc = state.query.trim()
      ? 'Try a different term or clear your active filter.'
      : isFreshVault
        ? 'Notes are stored as plain Markdown files. Create your first note to begin.'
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
    el('btn-empty-create')?.addEventListener('click', () => guardUnsaved(() => openNewNoteSheet()));
    return;
  }

  const selecting = state.selectionMode && !IS_STATIC;
  listEl.setAttribute('aria-multiselectable', String(selecting));
  listEl.innerHTML = `
    <div class="list ${selecting ? 'list--selecting' : ''}">
      ${state.notes
        .map((n) => {
          const isPicked = selecting ? state.selectedPaths.has(n.path) : n.path === state.selectedPath;
          const dateLabel = n.updated || n.created || '';
          const tagsPreview = (n.tags || []).slice(0, 3).map((t) => `#${escapeHtml(t)}`).join(' ');
          const conflictTag = n.has_conflict
            ? `<span class="status-pill status-pill--error">${ICONS.alert}Conflict</span>`
            : '';
          const checkHtml = selecting
            ? `<span class="select-check ${isPicked ? 'select-check--checked' : ''}" aria-hidden="true">${isPicked ? ICONS.check : ''}</span>`
            : '';
          return `
            <button
              type="button"
              class="list-row note-row ${selecting ? 'note-row--selectable' : ''}"
              role="option"
              data-path="${escapeHtml(n.path)}"
              aria-selected="${isPicked ? 'true' : 'false'}"
            >
              ${checkHtml}
              <div class="note-row-body">
                <div class="note-row-top">
                  <span class="note-row-title">${escapeHtml(n.title)}</span>
                </div>
                ${n.excerpt ? `<span class="note-row-excerpt">${escapeHtml(n.excerpt)}</span>` : ''}
                <div class="note-row-meta">
                  ${conflictTag}
                  <span class="note-row-folder-date">${escapeHtml(folderLabel(n.folder))}${dateLabel ? ` · ${escapeHtml(dateLabel)}` : ''}</span>
                  ${tagsPreview ? `<span class="note-row-tags">${tagsPreview}</span>` : ''}
                </div>
              </div>
            </button>
          `;
        })
        .join('')}
    </div>
  `;

  listEl.querySelectorAll('[data-path]').forEach((row) => {
    row.addEventListener('click', (e) => {
      const targetPath = row.dataset.path;
      const metaToggle = !IS_STATIC && (e.metaKey || e.ctrlKey);
      const shiftRange = !IS_STATIC && e.shiftKey;

      if (!state.selectionMode && (metaToggle || shiftRange)) {
        guardUnsaved(() => {
          state.selectionMode = true;
          const pane = el('list-pane');
          if (pane) pane.dataset.selecting = 'true';
          if (shiftRange && (state.lastClickedPath || state.selectedPath)) {
            const anchor = state.lastClickedPath || state.selectedPath;
            const paths = state.notes.map((n) => n.path);
            const i1 = paths.indexOf(anchor);
            const i2 = paths.indexOf(targetPath);
            if (i1 >= 0 && i2 >= 0) {
              const [lo, hi] = i1 <= i2 ? [i1, i2] : [i2, i1];
              for (let i = lo; i <= hi; i += 1) state.selectedPaths.add(paths[i]);
            } else {
              state.selectedPaths.add(targetPath);
            }
          } else {
            if (state.selectedPath && state.selectedPath !== targetPath) {
              state.selectedPaths.add(state.selectedPath);
            }
            state.selectedPaths.add(targetPath);
          }
          state.lastClickedPath = targetPath;
          renderNoteList();
          updateDetailToolbar();
        });
        return;
      }

      if (state.selectionMode) {
        if (shiftRange && state.lastClickedPath) {
          const paths = state.notes.map((n) => n.path);
          const i1 = paths.indexOf(state.lastClickedPath);
          const i2 = paths.indexOf(targetPath);
          if (i1 >= 0 && i2 >= 0) {
            const [lo, hi] = i1 <= i2 ? [i1, i2] : [i2, i1];
            for (let i = lo; i <= hi; i += 1) state.selectedPaths.add(paths[i]);
          }
        } else if (state.selectedPaths.has(targetPath)) {
          state.selectedPaths.delete(targetPath);
        } else {
          state.selectedPaths.add(targetPath);
        }
        state.lastClickedPath = targetPath;
        renderNoteList();
        return;
      }

      state.lastClickedPath = targetPath;
      if (targetPath === state.selectedPath && state.mode === 'edit') return;
      guardUnsaved(() => openNote(targetPath, true));
    });
  });
}

function syncPaneToggleButtons() {
  const root = el('app-root');
  if (!root) return;
  const sidebarHidden = root.dataset.sidebarHidden === 'true';
  const listHidden = root.dataset.listHidden === 'true';

  const listToggle = el('btn-toggle-sidebar-list');
  if (listToggle) {
    listToggle.setAttribute('aria-expanded', String(!sidebarHidden));
    listToggle.setAttribute('aria-label', sidebarHidden ? 'Show Sidebar' : 'Hide Sidebar');
    listToggle.setAttribute('title', sidebarHidden ? 'Show Sidebar (⌘\\)' : 'Hide Sidebar (⌘\\)');
  }

  const detailToggle = el('btn-toggle-sidebar-detail');
  if (detailToggle) {
    if (state.view === 'notes') {
      detailToggle.setAttribute('aria-expanded', String(!listHidden));
      detailToggle.setAttribute('aria-label', listHidden ? 'Show Note List' : 'Hide Note List');
      detailToggle.setAttribute('title', listHidden ? 'Show Note List (⇧⌘\\)' : 'Hide Note List (⇧⌘\\)');
    } else {
      detailToggle.setAttribute('aria-expanded', String(!sidebarHidden));
      detailToggle.setAttribute('aria-label', sidebarHidden ? 'Show Sidebar' : 'Hide Sidebar');
      detailToggle.setAttribute('title', sidebarHidden ? 'Show Sidebar (⌘\\)' : 'Hide Sidebar (⌘\\)');
    }
  }
}

function updateDetailToolbar() {
  const isNoteView = state.view === 'notes';
  const hasNote = isNoteView && Boolean(state.detail);
  const editing = hasNote && state.mode === 'edit' && !IS_STATIC;
  const hasConflict = hasNote && Boolean(state.detail?.conflict);
  const root = el('app-root');
  if (root) root.dataset.editing = String(editing);
  syncPaneToggleButtons();

  el('detail-mode-wrap').hidden = !hasNote || IS_STATIC || editing;
  el('btn-toggle-inspector').hidden = !hasNote;
  el('btn-toggle-inspector').setAttribute('aria-pressed', String(state.inspectorOpen));

  const canArchive = hasNote && !editing && !IS_STATIC && state.detail.note.folder === '00-inbox';
  el('btn-archive-note').hidden = !canArchive;

  el('btn-cancel-edit').hidden = !editing;
  el('btn-save-note').hidden = !editing;

  // Enforce Apple HIG ceiling: at most ONE prominent button per view across all states
  const demoteNew =
    hasConflict ||
    state.selectionMode ||
    (state.view === 'graph' && state.graphNodeSelected);
  const newBtn = el('btn-new-note');
  newBtn.hidden = editing || IS_STATIC || state.view === 'vault' || state.view === 'trash';
  newBtn.classList.toggle('btn--prominent', !demoteNew);
  newBtn.classList.toggle('btn--tinted', demoteNew);

  const mobileNew = el('btn-new-mobile');
  if (mobileNew) {
    mobileNew.hidden = IS_STATIC || state.selectionMode;
  }

  const titleEl = el('detail-toolbar-title');
  if (state.view === 'graph') {
    titleEl.textContent = 'Neighbor Graph';
    titleEl.classList.remove('toolbar-title--faded');
  } else if (state.view === 'vault') {
    titleEl.textContent = 'Vault Health';
    titleEl.classList.remove('toolbar-title--faded');
  } else if (state.view === 'trash') {
    titleEl.textContent = 'Recently Deleted';
    titleEl.classList.remove('toolbar-title--faded');
  } else if (hasNote) {
    titleEl.textContent = state.detail.note.title;
    if (editing) titleEl.classList.remove('toolbar-title--faded');
  } else {
    titleEl.textContent = folderLabel(state.folder);
    titleEl.classList.remove('toolbar-title--faded');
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
    : '<p class="t-footnote t-secondary inspector-empty-note">No incoming links yet.</p>';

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
    : '<p class="t-footnote t-secondary inspector-empty-note">No outgoing links.</p>';

  col.innerHTML = `
    <p class="list-section-header">Metadata</p>
    <div class="list">
      <div class="list-row"><span class="t-footnote t-secondary">File</span><span class="t-footnote inspector-meta-value inspector-meta-file" title="${escapeHtml(n.path)}">${escapeHtml(n.path)}</span></div>
      <div class="list-row"><span class="t-footnote t-secondary">Updated</span><span class="t-footnote inspector-meta-value">${escapeHtml(n.updated || '—')}</span></div>
      <div class="list-row"><span class="t-footnote t-secondary">Words</span><span class="t-footnote inspector-meta-value">${n.words}</span></div>
      <div class="list-row"><span class="t-footnote t-secondary">Base Hash</span><span class="t-footnote inspector-meta-value inspector-meta-file">${escapeHtml(d.hash.slice(0, 10))}</span></div>
    </div>

    <p class="list-section-header">Backlinks (${d.backlinks.length})</p>
    ${backlinksHtml}

    <p class="list-section-header">Outgoing Links (${d.outgoing_links.length})</p>
    ${outgoingHtml}

    <div class="inspector-footer-action">
      <button type="button" class="btn btn--tinted btn--block btn--compact" id="btn-open-note-graph">Explore Local Graph</button>
    </div>
  `;

  col.querySelectorAll('[data-jump-path]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetPath = btn.dataset.jumpPath;
      const targetTitle = btn.dataset.jumpLink;
      guardUnsaved(() => {
        if (targetPath) openNote(targetPath, true);
        else if (targetTitle && !IS_STATIC) openNewNoteSheet({ title: targetTitle, folder: '10-notes' });
      });
    });
  });

  el('btn-open-note-graph')?.addEventListener('click', () => {
    guardUnsaved(() => {
      state.graphCenter = n.title;
      state.view = 'graph';
      state.mode = 'read';
      refreshView();
    });
  });
}

/* ---------- Editor Autocomplete ([[wikilinks]] & #tags) ---------- */

function closeAutocomplete() {
  state.autocomplete.open = false;
  state.autocomplete.items = [];
  const pop = el('editor-autocomplete');
  if (pop) {
    pop.hidden = true;
    pop.innerHTML = '';
  }
}

function renderAutocompletePopover() {
  const pop = el('editor-autocomplete');
  if (!pop) return;
  const ac = state.autocomplete;
  if (!ac.open || !ac.items.length) {
    pop.hidden = true;
    pop.innerHTML = '';
    return;
  }

  const headerLabel = ac.mode === 'wikilink' ? 'Link Note' : 'Insert Tag';
  pop.innerHTML = `
    <div class="autocomplete-header">${headerLabel}</div>
    ${ac.items
      .map((item, idx) => {
        const selected = idx === ac.activeIndex;
        return `
          <button
            type="button"
            class="autocomplete-item"
            role="option"
            id="ac-opt-${idx}"
            data-ac-index="${idx}"
            aria-selected="${selected ? 'true' : 'false'}"
          >
            <span>${escapeHtml(item.label)}</span>
            <span class="autocomplete-meta">${escapeHtml(item.meta)}</span>
          </button>
        `;
      })
      .join('')}
  `;
  pop.hidden = false;

  pop.querySelectorAll('[data-ac-index]').forEach((btn) => {
    btn.addEventListener('mousedown', (e) => {
      // Prevent textarea blur before applying completion
      e.preventDefault();
      applyAutocompleteSelection(Number(btn.dataset.acIndex));
    });
  });
}

function updateAutocompleteFromCaret(textarea) {
  const pos = textarea.selectionStart;
  const textBefore = textarea.value.slice(0, pos);

  // Check [[ wikilink trigger first
  const wikiMatch = textBefore.match(/\[\[([^\[\]\n]*)$/);
  if (wikiMatch) {
    const query = wikiMatch[1];
    const startIndex = pos - wikiMatch[0].length;
    const candidates = state.allNotesList
      .map((n) => ({
        label: n.title,
        insertValue: n.title,
        meta: folderLabel(n.folder),
        score: fuzzyScore(query, n.title),
      }))
      .filter((c) => !query || c.score > 0)
      .sort((a, b) => b.score - a.score || a.label.localeCompare(b.label))
      .slice(0, 8);

    if (candidates.length) {
      state.autocomplete = {
        open: true,
        mode: 'wikilink',
        startIndex,
        query,
        items: candidates,
        activeIndex: 0,
      };
      renderAutocompletePopover();
      return;
    }
  }

  // Check # tag trigger (start of line or preceded by whitespace, not inside [[ or markdown heading "# ")
  const tagMatch = textBefore.match(/(?:^|\s)#([^\s#\[\]]*)$/);
  if (tagMatch) {
    const query = tagMatch[1];
    const hashStart = pos - query.length - 1;
    const tags = state.vault?.tags || [];
    const candidates = tags
      .map((t) => ({
        label: `#${t.name}`,
        insertValue: t.name,
        meta: `${t.count} ${t.count === 1 ? 'note' : 'notes'}`,
        score: fuzzyScore(query, t.name),
      }))
      .filter((c) => !query || c.score > 0)
      .sort((a, b) => b.score - a.score || a.label.localeCompare(b.label))
      .slice(0, 8);

    if (candidates.length) {
      state.autocomplete = {
        open: true,
        mode: 'tag',
        startIndex: hashStart,
        query,
        items: candidates,
        activeIndex: 0,
      };
      renderAutocompletePopover();
      return;
    }
  }

  closeAutocomplete();
}

function applyAutocompleteSelection(index) {
  const textarea = el('note-editor-textarea');
  const ac = state.autocomplete;
  if (!textarea || !ac.open || !ac.items[index]) return;

  const chosen = ac.items[index];
  const caret = textarea.selectionStart;
  const before = textarea.value.slice(0, ac.startIndex);
  let after = textarea.value.slice(caret);
  let inserted = '';

  if (ac.mode === 'wikilink') {
    if (after.startsWith(']]')) {
      after = after.slice(2);
    }
    inserted = `[[${chosen.insertValue}]]`;
  } else {
    inserted = `#${chosen.insertValue}`;
  }

  textarea.value = before + inserted + after;
  const nextCaret = before.length + inserted.length;
  textarea.setSelectionRange(nextCaret, nextCaret);
  state.draftContent = textarea.value;
  updateDirtyIndicator();
  scheduleDraftSave();
  closeAutocomplete();
  textarea.focus();
}

/* ---------- Image Upload (Paste / Drag-Drop / File Picker) ---------- */

function insertTextAtCaret(textarea, snippet) {
  const start = textarea.selectionStart ?? textarea.value.length;
  const end = textarea.selectionEnd ?? textarea.value.length;
  const before = textarea.value.slice(0, start);
  const after = textarea.value.slice(end);
  textarea.value = before + snippet + after;
  const nextPos = before.length + snippet.length;
  textarea.setSelectionRange(nextPos, nextPos);
  state.draftContent = textarea.value;
  updateDirtyIndicator();
  scheduleDraftSave();
  textarea.focus();
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('Unable to read image file'));
    reader.readAsDataURL(file);
  });
}

async function uploadAndInsertImage(file, textarea) {
  if (IS_STATIC || !file) return;
  if (!ALLOWED_IMAGE_MIME.has(file.type)) {
    showStatus('Only PNG, JPEG, GIF, and WebP images are supported.', 'error');
    return;
  }
  if (file.size > MAX_IMAGE_BYTES) {
    showStatus('Image exceeds the 10 MB size limit.', 'error');
    return;
  }
  try {
    const dataUrl = await readFileAsDataUrl(file);
    const filename = file.name || `pasted-image.${file.type.split('/')[1] || 'png'}`;
    const res = await apiFetch('/api/attachments', {
      method: 'POST',
      body: JSON.stringify({
        filename,
        content_type: file.type,
        data_base64: dataUrl,
      }),
    });
    if (!res.ok) {
      showStatus(res.data.error || 'Unable to save image attachment', 'error');
      return;
    }
    const embed = res.data.wikilink || `![[${res.data.filename}]]`;
    insertTextAtCaret(textarea, embed);
    showStatus(`Attached ${res.data.path}.`, 'ok');
  } catch (err) {
    showStatus(err.message || 'Unable to upload image', 'error');
  }
}

/* ---------- Note Detail Reader / Editor ---------- */

function renderNoteDetail() {
  const container = el('note-column');
  updateDetailToolbar();

  if (!state.detail) {
    el('inspector-column').hidden = true;
    const isEmptyFolder = state.notes.length === 0;
    const totalVaultNotes = state.vault?.note_count || 0;
    const isFreshVault = isEmptyFolder && !state.query.trim() && !state.tag && state.folder === '__all__' && totalVaultNotes === 0;
    const folderTitle = state.tag ? `#${state.tag}` : folderLabel(state.folder);
    const emptyTitle = isEmptyFolder
      ? (state.query.trim()
          ? 'No Matching Notes'
          : isFreshVault
            ? 'Start Your Vault'
            : state.folder === '00-inbox'
              ? 'Inbox Is Clear'
              : `No Notes in ${folderTitle}`)
      : 'Select a Note';
    const emptyDesc = isEmptyFolder
      ? (state.query.trim()
          ? 'Try another search query or clear your active filter.'
          : isFreshVault
            ? 'Your notes live as plain Markdown files on disk. Press N or choose New Note to begin.'
            : state.folder === '00-inbox'
              ? 'New ideas captured here can be archived into Notes, Projects, or People.'
              : 'Choose New Note in the toolbar to start writing with frontmatter and [[wikilinks]].')
      : 'Choose a note from the list to read its content, follow [[wikilinks]], or inspect backlinks.';
    const shortcutHints = IS_STATIC
      ? ''
      : `
        <div class="empty-state-shortcuts" aria-hidden="true">
          <span class="kbd-hint">N New Note</span>
          <span class="kbd-hint">⌘K Command Palette</span>
        </div>
      `;
    container.innerHTML = `
      <div class="empty-state">
        <span class="empty-state-icon">${isEmptyFolder ? folderIcon(state.folder) : ICONS.notes}</span>
        <h2 class="t-title-2">${escapeHtml(emptyTitle)}</h2>
        <p class="t-subhead t-secondary">${escapeHtml(emptyDesc)}</p>
        ${shortcutHints}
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

  const storedDraft = !IS_STATIC ? loadLocalDraft(n.path) : null;
  const hasRecoverableDraft =
    state.mode === 'read' && storedDraft && storedDraft.content !== d.raw;
  const draftCallout = hasRecoverableDraft
    ? `
      <div class="draft-recovery-callout" id="draft-recovery-callout">
        <div>
          <p class="t-headline">Unsaved Draft Available</p>
          <p class="t-footnote t-secondary">Recovered local edits from this browser${storedDraft.savedAt ? ` (saved ${escapeHtml(formatDraftTime(storedDraft.savedAt))})` : ''}.</p>
        </div>
        <div class="callout-actions">
          <button type="button" class="btn btn--tinted btn--compact" id="btn-restore-draft">Restore Draft</button>
          <button type="button" class="btn btn--plain btn--compact" id="btn-discard-draft">Discard</button>
        </div>
      </div>
    `
    : '';

  if (state.mode === 'edit' && !IS_STATIC) {
    container.innerHTML = `
      ${conflictCallout}
      <div class="editor-shell">
        <div class="editor-helper-bar">
          <div class="note-meta-bar" style="margin-bottom:0">
            <span class="t-footnote t-secondary">${escapeHtml(n.path)}</span>
            ${syncPill}
            <span class="status-pill status-pill--warn" id="editor-dirty-pill" ${isEditorDirty() ? '' : 'hidden'}>${ICONS.edit}Unsaved</span>
          </div>
          <button type="button" class="btn btn--tinted btn--compact" id="btn-insert-image">${ICONS.image}Insert Image</button>
        </div>
        <div class="editor-dropzone" id="editor-dropzone">
          <label class="visually-hidden" for="note-editor-textarea">Markdown Source</label>
          <textarea class="editor-textarea" id="note-editor-textarea" spellcheck="false" autocorrect="off" autocapitalize="off" autocomplete="off" data-gramm="false" data-lt-active="false" aria-autocomplete="list" aria-controls="editor-autocomplete">${escapeHtml(state.draftContent)}</textarea>
        </div>
        <div class="autocomplete-popover" id="editor-autocomplete" role="listbox" aria-label="Editor Suggestions" hidden></div>
        <p class="t-footnote t-secondary">Type <code>[[</code> for note links or <code>#</code> for tags · Paste or drop PNG/JPEG/GIF/WebP images · Press ⌘S to save.</p>
      </div>
    `;

    const textarea = el('note-editor-textarea');
    const dropzone = el('editor-dropzone');
    attachLiteralSourceGuard(textarea);

    textarea.addEventListener('input', () => {
      state.draftContent = textarea.value;
      updateDirtyIndicator();
      scheduleDraftSave();
      updateAutocompleteFromCaret(textarea);
    });

    textarea.addEventListener('click', () => updateAutocompleteFromCaret(textarea));

    textarea.addEventListener('keydown', (e) => {
      if (state.autocomplete.open) {
        if (e.key === 'ArrowDown') {
          e.preventDefault();
          state.autocomplete.activeIndex =
            (state.autocomplete.activeIndex + 1) % state.autocomplete.items.length;
          renderAutocompletePopover();
          return;
        }
        if (e.key === 'ArrowUp') {
          e.preventDefault();
          state.autocomplete.activeIndex =
            (state.autocomplete.activeIndex - 1 + state.autocomplete.items.length) %
            state.autocomplete.items.length;
          renderAutocompletePopover();
          return;
        }
        if (e.key === 'Enter' || e.key === 'Tab') {
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
          applyAutocompleteSelection(state.autocomplete.activeIndex);
          return;
        }
        if (e.key === 'Escape') {
          e.preventDefault();
          e.stopPropagation();
          closeAutocomplete();
          return;
        }
      }
    });

    // Paste image support
    textarea.addEventListener('paste', (e) => {
      const items = e.clipboardData?.items;
      if (!items) return;
      for (const item of items) {
        if (item.kind === 'file' && item.type.startsWith('image/')) {
          const file = item.getAsFile();
          if (file) {
            e.preventDefault();
            uploadAndInsertImage(file, textarea);
            return;
          }
        }
      }
    });

    // Drag-and-drop image support
    dropzone.addEventListener('dragover', (e) => {
      if (e.dataTransfer?.types && Array.from(e.dataTransfer.types).includes('Files')) {
        e.preventDefault();
        dropzone.classList.add('editor-dropzone--dragover');
      }
    });
    dropzone.addEventListener('dragleave', () => {
      dropzone.classList.remove('editor-dropzone--dragover');
    });
    dropzone.addEventListener('drop', (e) => {
      dropzone.classList.remove('editor-dropzone--dragover');
      const files = e.dataTransfer?.files;
      if (!files || !files.length) return;
      const imgFile = Array.from(files).find((f) => f.type.startsWith('image/'));
      if (imgFile) {
        e.preventDefault();
        uploadAndInsertImage(imgFile, textarea);
      }
    });

    el('btn-insert-image')?.addEventListener('click', () => {
      el('image-upload-input').click();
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
  const renderedHtml = renderMarkdown(bodyWithoutDupH1, state.allNotesLookup, STATIC_SNAPSHOT?.attachments || null);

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
          <button type="button" class="btn btn--tinted btn--compact" id="btn-footer-rename">Rename</button>
          ${n.folder === '00-inbox' ? '<button type="button" class="btn btn--tinted btn--compact" id="btn-footer-archive">Archive Note</button>' : ''}
          <button type="button" class="btn btn--tinted btn--compact" id="btn-footer-graph">Show in Graph</button>
          <button type="button" class="btn btn--plain btn--compact btn--danger-text" id="btn-footer-delete">Move to Trash</button>
        </div>
      </div>
    `;

  container.innerHTML = `
    ${conflictCallout}
    ${draftCallout}
    <article>
      <header class="note-header">
        <div class="note-meta-bar">
          <span class="t-footnote t-secondary">${escapeHtml(folderLabel(n.folder))}</span>
          ${n.updated ? `<span class="t-footnote t-secondary">· Updated ${escapeHtml(n.updated)}</span>` : ''}
          <span class="t-footnote t-secondary">· ${n.words} ${n.words === 1 ? 'word' : 'words'}</span>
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
      const targetHeading = btn.dataset.targetHeading || '';
      if (targetPath) {
        openNote(targetPath, true, targetHeading);
      } else if (targetTitle && !IS_STATIC) {
        openNewNoteSheet({ title: targetTitle, folder: '10-notes' });
      }
    });
  });

  wireMarkdownInteractions(container);
  observeNoteHeaderForToolbarTitle();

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

  el('btn-restore-draft')?.addEventListener('click', () => {
    if (!storedDraft) return;
    state.draftContent = storedDraft.content;
    state.mode = 'edit';
    renderNoteDetail();
    showStatus('Restored unsaved draft.', 'ok');
  });
  el('btn-discard-draft')?.addEventListener('click', () => {
    clearLocalDraft(n.path);
    renderNoteDetail();
    showStatus('Discarded local draft.', 'ok');
  });

  el('btn-open-conflict')?.addEventListener('click', () => openConflictSheet(d.conflict));
  el('btn-footer-edit')?.addEventListener('click', () => enterEditMode());
  el('btn-footer-rename')?.addEventListener('click', () => openRenameSheet());
  el('btn-footer-archive')?.addEventListener('click', () => openArchiveSheet());
  el('btn-footer-graph')?.addEventListener('click', () => {
    state.graphCenter = n.title;
    state.view = 'graph';
    refreshView();
  });
  el('btn-footer-delete')?.addEventListener('click', () => openDeleteSheet());

  renderInspector();
}

/* ---------- Graph, Vault Health, Trash Views ---------- */

async function renderGraphView() {
  state.graphNodeSelected = false;
  updateDetailToolbar();
  const data = await fetchGraph();
  state.graphData = data;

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
    state.graphNodeSelected = true;
    updateDetailToolbar();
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
                  <span class="note-row-folder-date">${escapeHtml(folderLabel(item.folder))}</span>
                  <span>${escapeHtml(item.original_path)}</span>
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
    el('trash-preview-body').innerHTML = renderMarkdown(detail.body, state.allNotesLookup, STATIC_SNAPSHOT?.attachments || null);
    wireMarkdownInteractions(el('trash-preview-body'));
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
    el('sheet-purge-title').textContent = 'Empty Recently Deleted?';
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

/* ---------- ⌘K Command Palette ---------- */

function buildPaletteItems(query) {
  const commands = [];
  if (!IS_STATIC) {
    commands.push({
      id: 'cmd-new',
      group: 'Commands',
      label: 'New Note',
      meta: 'N',
      icon: ICONS.plus,
      run: () => guardUnsaved(() => openNewNoteSheet()),
    });
    commands.push({
      id: 'cmd-sync',
      group: 'Commands',
      label: 'Sync Vault Now',
      meta: 'Reconcile',
      icon: ICONS.check,
      run: () => runSyncNow(),
    });
    if (state.view === 'notes' && state.notes.length > 0) {
      commands.push({
        id: 'cmd-select-mode',
        group: 'Commands',
        label: state.selectionMode ? 'Exit Multi-Select Mode' : 'Select Notes (Batch Move / Trash)',
        meta: 'Batch Edit',
        icon: ICONS.check,
        run: () => guardUnsaved(() => setSelectionMode(!state.selectionMode)),
      });
    }
  }
  if (state.detail && !IS_STATIC) {
    commands.push({
      id: 'cmd-edit',
      group: 'Commands',
      label: `Edit "${state.detail.note.title}"`,
      meta: 'E',
      icon: ICONS.edit,
      run: () => enterEditMode(),
    });
    commands.push({
      id: 'cmd-rename',
      group: 'Commands',
      label: `Rename "${state.detail.note.title}"`,
      meta: 'Updates links',
      icon: ICONS.edit,
      run: () => guardUnsaved(() => openRenameSheet()),
    });
    commands.push({
      id: 'cmd-trash-cur',
      group: 'Commands',
      label: `Move "${state.detail.note.title}" to Trash`,
      meta: '30-day retention',
      icon: ICONS.trash,
      run: () => guardUnsaved(() => openDeleteSheet()),
    });
  }

  commands.push(
    {
      id: 'cmd-inbox',
      group: 'Commands',
      label: 'Open Inbox',
      meta: `${state.vault?.inbox_count || 0} notes`,
      icon: ICONS.inbox,
      run: () =>
        guardUnsaved(() => {
          state.view = 'notes';
          state.folder = '00-inbox';
          state.tag = null;
          state.mode = 'read';
          refreshView();
        }),
    },
    {
      id: 'cmd-graph',
      group: 'Commands',
      label: 'Open Neighbor Graph',
      meta: 'Explore',
      icon: ICONS.graph,
      run: () =>
        guardUnsaved(() => {
          state.view = 'graph';
          state.mode = 'read';
          refreshView();
        }),
    },
    {
      id: 'cmd-trash',
      group: 'Commands',
      label: 'Open Recently Deleted',
      meta: `${state.vault?.trash_count || 0} deleted`,
      icon: ICONS.trash,
      run: () =>
        guardUnsaved(() => {
          state.view = 'trash';
          state.mode = 'read';
          refreshView();
        }),
    },
    {
      id: 'cmd-vault',
      group: 'Commands',
      label: 'Open Vault Health',
      meta: 'Sync & Validate',
      icon: ICONS.shield,
      run: () =>
        guardUnsaved(() => {
          state.view = 'vault';
          state.mode = 'read';
          refreshView();
        }),
    }
  );

  const noteItems = state.allNotesList.map((n) => ({
    id: `note-${n.path}`,
    group: 'Notes',
    label: n.title,
    meta: folderLabel(n.folder),
    searchText: `${n.title} ${(n.tags || []).join(' ')} ${n.path}`,
    icon: folderIcon(n.folder),
    run: () => guardUnsaved(() => openNote(n.path, true)),
  }));

  const q = query.trim();
  const scoredNotes = noteItems
    .map((item) => ({ ...item, score: Math.max(fuzzyScore(q, item.label), fuzzyScore(q, item.searchText) * 0.85) }))
    .filter((item) => !q || item.score > 0)
    .sort((a, b) => b.score - a.score || a.label.localeCompare(b.label))
    .slice(0, 8);

  const scoredCmds = commands
    .map((item) => ({ ...item, score: fuzzyScore(q, item.label) }))
    .filter((item) => !q || item.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 8);

  // Show Notes first when searching, Commands + Notes cleanly grouped
  return q ? [...scoredNotes, ...scoredCmds] : [...scoredCmds.slice(0, 5), ...scoredNotes.slice(0, 6)];
}

function renderPaletteResults() {
  const container = el('palette-results');
  const items = state.palette.items;
  if (!items.length) {
    container.innerHTML = '<div class="empty-state" style="padding:24px"><p class="t-subhead t-secondary">No matching notes or commands.</p></div>';
    return;
  }

  let currentGroup = null;
  const html = [];
  items.forEach((item, idx) => {
    if (item.group !== currentGroup) {
      currentGroup = item.group;
      html.push(`<div class="palette-group-label">${escapeHtml(currentGroup)}</div>`);
    }
    const selected = idx === state.palette.activeIndex;
    html.push(`
      <button
        type="button"
        class="palette-item"
        role="option"
        id="palette-opt-${idx}"
        data-palette-idx="${idx}"
        aria-selected="${selected ? 'true' : 'false'}"
      >
        <span class="palette-item-left">
          ${item.icon}
          <span class="palette-item-title">${escapeHtml(item.label)}</span>
        </span>
        <span class="palette-item-meta">${escapeHtml(item.meta)}</span>
      </button>
    `);
  });

  container.innerHTML = html.join('');
  container.querySelectorAll('[data-palette-idx]').forEach((btn) => {
    btn.addEventListener('click', () => executePaletteItem(Number(btn.dataset.paletteIdx)));
  });

  const activeEl = el(`palette-opt-${state.palette.activeIndex}`);
  activeEl?.scrollIntoView({ block: 'nearest' });
}

function openCommandPalette() {
  state.palette.open = true;
  state.palette.query = '';
  state.palette.items = buildPaletteItems('');
  state.palette.activeIndex = 0;
  const input = el('palette-input');
  input.value = '';
  renderPaletteResults();
  openSheet('sheet-palette');
  input.focus();
}

function executePaletteItem(index) {
  const item = state.palette.items[index];
  if (!item) return;
  closeSheets();
  item.run();
}

/* ---------- Navigation & State Actions ---------- */

function scrollToHeading(headingOrSlug) {
  if (!headingOrSlug) return;
  const body = el('markdown-body');
  if (!body) return;
  const raw = String(headingOrSlug).replace(/^#/, '');
  const candidates = [raw, slugifyHeading(raw)];
  let target = null;
  for (const id of candidates) {
    if (!id) continue;
    const found = body.querySelector(`[id="${CSS.escape(id)}"]`);
    if (found) {
      target = found;
      break;
    }
  }
  if (target) {
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    target.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
  }
}

function wireMarkdownInteractions(container) {
  if (!container) return;

  // Same-note anchor links (#heading or [[#Heading]]) scroll cleanly in-page
  container.querySelectorAll('a.md-anchor-link').forEach((link) => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      const heading = link.dataset.targetHeading || link.getAttribute('href') || '';
      scrollToHeading(heading);
    });
  });

  // Code block Copy buttons
  container.querySelectorAll('.code-copy-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const codeEl = btn.closest('.code-block')?.querySelector('pre code');
      const text = codeEl?.textContent || '';
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(text);
        } else {
          const ta = document.createElement('textarea');
          ta.value = text;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          document.execCommand('copy');
          ta.remove();
        }
        btn.textContent = 'Copied';
        setTimeout(() => {
          btn.textContent = 'Copy';
        }, 1600);
      } catch {
        showStatus('Unable to copy code block.', 'error');
      }
    });
  });

  // Graceful missing-image placeholder (CSP-safe JS listener instead of inline onerror)
  container.querySelectorAll('.note-figure img, .inline-image-wrap img').forEach((img) => {
    const replaceWithPlaceholder = () => {
      if (img.dataset.placeholderApplied === 'true') return;
      img.dataset.placeholderApplied = 'true';
      const name = img.dataset.fallbackName || img.alt || 'image';
      const box = document.createElement('span');
      box.className = 'image-missing-placeholder';
      box.setAttribute('role', 'img');
      box.setAttribute('aria-label', `Image unavailable: ${name}`);
      box.innerHTML = `${ICONS.image}<span>Image unavailable: ${escapeHtml(name)}</span>`;
      img.replaceWith(box);
    };
    img.addEventListener('error', replaceWithPlaceholder);
    if (img.complete && img.naturalWidth === 0) {
      replaceWithPlaceholder();
    }
  });
}

function observeNoteHeaderForToolbarTitle() {
  if (state.headerTitleObserver) {
    state.headerTitleObserver.disconnect();
    state.headerTitleObserver = null;
  }
  const titleEl = el('detail-toolbar-title');
  if (!titleEl) return;

  const header = el('note-column')?.querySelector('.note-header');
  if (state.view !== 'notes' || state.mode === 'edit' || !header || typeof IntersectionObserver === 'undefined') {
    titleEl.classList.remove('toolbar-title--faded');
    return;
  }

  // Hide duplicate toolbar title while the 34pt H1 sits directly below; fade in on scroll (toolbars.md > Titles)
  const rootScroll = window.innerWidth >= 900 ? el('workspace-main') : null;
  const observer = new IntersectionObserver(
    (entries) => {
      const visible = entries[0]?.isIntersecting ?? true;
      titleEl.classList.toggle('toolbar-title--faded', visible);
    },
    { root: rootScroll, threshold: 0.1 }
  );
  observer.observe(header);
  state.headerTitleObserver = observer;
}

async function openNote(relPath, activateMobileDetail = false, targetHeading = '') {
  try {
    state.selectedPath = relPath;
    state.mode = 'read';
    closeAutocomplete();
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
    if (targetHeading) {
      scrollToHeading(targetHeading);
    } else {
      if (workspace) workspace.scrollTop = 0;
      window.scrollTo(0, 0);
    }
  } catch (err) {
    showStatus(err.message || 'Unable to open note', 'error');
  }
}

function enterEditMode() {
  if (!state.detail || IS_STATIC) return;
  state.mode = 'edit';
  if (!state.draftContent) state.draftContent = state.detail.raw;
  renderNoteDetail();
}

function exitEditMode(forceDiscard = false) {
  if (!forceDiscard && isEditorDirty()) {
    guardUnsaved(() => exitEditMode(true));
    return;
  }
  if (state.detail && forceDiscard) {
    clearLocalDraft(state.detail.note.path);
  }
  closeAutocomplete();
  state.mode = 'read';
  if (state.detail) state.draftContent = state.detail.raw;
  renderNoteDetail();
}

async function saveCurrentNote() {
  if (!state.detail || IS_STATIC) return false;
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
    return false;
  }

  if (!res.ok) {
    showStatus(res.data.error || 'Unable to save note', 'error');
    return false;
  }

  clearLocalDraft(relPath);
  closeAutocomplete();
  state.detail = res.data.detail;
  state.draftContent = state.detail.raw;
  state.mode = 'read';

  const linkUpdates = res.data.link_updates;
  if (linkUpdates?.renamed) {
    const updatedN = (linkUpdates.updated_references || []).length;
    const conflictN = (linkUpdates.conflicted_references || []).length;
    if (conflictN > 0) {
      showStatus(`Saved · Updated ${updatedN} linked notes (${conflictN} conflicts preserved).`, 'error');
    } else if (updatedN > 0) {
      showStatus(`Saved · Updated [[wikilinks]] in ${updatedN} ${updatedN === 1 ? 'note' : 'notes'}.`, 'ok');
    } else {
      showStatus('Saved changes cleanly.', 'ok');
    }
  } else {
    showStatus('Saved changes cleanly.', 'ok');
  }

  await refreshMetadataOnly();
  renderNoteDetail();
  return true;
}

async function refreshMetadataOnly() {
  state.vault = await fetchVaultSummary();
  await fetchAllNotesLookup();
  state.notes = await fetchNotes();
  renderSidebar();
  renderNoteList();
}

async function refreshView() {
  if (state.view !== 'notes' && state.selectionMode) {
    state.selectionMode = false;
    state.selectedPaths.clear();
    const pane = el('list-pane');
    if (pane) pane.dataset.selecting = 'false';
  }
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

/* ---------- Modal Sheets (Accessible Focus Trap, Inert Background & Focus Restore) ---------- */

function getActiveSheet() {
  const backdrop = el('sheet-backdrop');
  if (!backdrop || backdrop.hidden) return null;
  return backdrop.querySelector('.sheet:not([hidden])');
}

function getFocusableElements(container) {
  if (!container) return [];
  const selector = 'a[href], button:not([disabled]):not([hidden]), textarea:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';
  return Array.from(container.querySelectorAll(selector)).filter((node) => {
    if (node.closest('[hidden]')) return false;
    const style = window.getComputedStyle(node);
    return style.display !== 'none' && style.visibility !== 'hidden';
  });
}

function closeSheets() {
  state.palette.open = false;
  const backdrop = el('sheet-backdrop');
  const wasOpen = backdrop && !backdrop.hidden;
  if (backdrop) backdrop.hidden = true;
  document.querySelectorAll('#sheet-backdrop .sheet').forEach((s) => {
    s.hidden = true;
  });
  const appRoot = el('app-root');
  if (appRoot) {
    appRoot.inert = false;
    appRoot.removeAttribute('aria-hidden');
  }
  if (wasOpen && state.lastFocusedBeforeSheet) {
    const prev = state.lastFocusedBeforeSheet;
    state.lastFocusedBeforeSheet = null;
    if (prev.isConnected && typeof prev.focus === 'function') {
      prev.focus();
    }
  }
}

function openSheet(sheetId) {
  const backdrop = el('sheet-backdrop');
  const alreadyOpen = backdrop && !backdrop.hidden;
  if (!alreadyOpen && document.activeElement && !backdrop?.contains(document.activeElement)) {
    state.lastFocusedBeforeSheet = document.activeElement;
  }
  document.querySelectorAll('#sheet-backdrop .sheet').forEach((s) => {
    s.hidden = true;
  });
  state.palette.open = sheetId === 'sheet-palette';
  if (backdrop) backdrop.hidden = false;
  const sheet = el(sheetId);
  sheet.hidden = false;
  const appRoot = el('app-root');
  if (appRoot) {
    appRoot.inert = true;
    appRoot.setAttribute('aria-hidden', 'true');
  }
  const focusables = getFocusableElements(sheet);
  const preferred = sheet.querySelector('input:not([type="hidden"]), textarea, select') || focusables[0];
  preferred?.focus();
}

function openBrowseSheet() {
  const v = state.vault;
  if (!v) return;
  const foldersList = el('browse-folders-list');
  const tagsList = el('browse-tags-list');
  const items = [
    { key: '__all__', label: 'All Notes', count: v.note_count },
    ...(v.folders || []),
  ];

  foldersList.innerHTML = [
    ...items.map((f) => {
      const current = state.view === 'notes' && state.folder === f.key && !state.tag;
      return `
        <button type="button" class="list-row" data-browse-folder="${escapeHtml(f.key)}" ${current ? 'aria-current="page"' : ''}>
          <span class="palette-item-left">${folderIcon(f.key)}<span>${escapeHtml(f.label)}</span></span>
          <span class="t-footnote t-secondary">${f.count}</span>
        </button>
      `;
    }),
    `<button type="button" class="list-row" data-browse-nav="trash">
      <span class="palette-item-left">${ICONS.trash}<span>Recently Deleted</span></span>
      <span class="t-footnote t-secondary">${v.trash_count || 0}</span>
    </button>`,
  ].join('');

  foldersList.querySelectorAll('[data-browse-folder]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetFolder = btn.dataset.browseFolder;
      closeSheets();
      guardUnsaved(() => {
        state.view = 'notes';
        state.folder = targetFolder;
        state.tag = null;
        state.mode = 'read';
        el('app-root').dataset.mobileDetail = 'false';
        refreshView();
      });
    });
  });

  foldersList.querySelectorAll('[data-browse-nav]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const nav = btn.dataset.browseNav;
      closeSheets();
      guardUnsaved(() => {
        state.view = nav;
        state.mode = 'read';
        refreshView();
      });
    });
  });

  const tags = v.tags || [];
  if (!tags.length) {
    tagsList.innerHTML = '<span class="t-footnote t-secondary">No tags yet</span>';
  } else {
    tagsList.innerHTML = tags
      .map((t) => {
        const active = state.view === 'notes' && state.tag === t.name;
        return `<button type="button" class="chip chip-touch ${active ? 'chip--active' : ''}" data-browse-tag="${escapeHtml(t.name)}">#${escapeHtml(t.name)} <span>${t.count}</span></button>`;
      })
      .join('');
    tagsList.querySelectorAll('[data-browse-tag]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const nextTag = btn.dataset.browseTag;
        closeSheets();
        guardUnsaved(() => {
          state.view = 'notes';
          state.folder = '__all__';
          state.tag = state.tag === nextTag ? null : nextTag;
          state.mode = 'read';
          el('app-root').dataset.mobileDetail = 'false';
          refreshView();
        });
      });
    });
  }

  openSheet('sheet-browse');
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

function openRenameSheet() {
  if (!state.detail || IS_STATIC) return;
  const n = state.detail.note;
  el('rename-new-title').value = n.title;
  el('rename-file-checkbox').checked = false;
  el('rename-error').hidden = true;
  const backlinkCount = (state.detail.backlinks || []).length;
  el('rename-desc').textContent =
    backlinkCount > 0
      ? `Renaming "${n.title}" will automatically update [[wikilinks]] in ${backlinkCount} linked ${backlinkCount === 1 ? 'note' : 'notes'}.`
      : `Update "${n.title}". Any [[wikilinks]] pointing to this title across the vault update automatically.`;
  openSheet('sheet-rename');
  const inp = el('rename-new-title');
  inp.focus();
  inp.select();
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
  state.pendingBatchTrash = false;
  const days = state.vault?.trash_retention_days || 30;
  el('sheet-delete-title').textContent = 'Move to Recently Deleted?';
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
  clearLocalDraft(c.path);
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
  // Guard static source textareas against OS smart dashes/quotes
  attachLiteralSourceGuard(el('new-note-body'));
  attachLiteralSourceGuard(el('conflict-merged-editor'));

  // Compact Sync Now pill buttons (list toolbar & detail toolbar)
  document.querySelectorAll('[data-sync-trigger]').forEach((btn) => {
    btn.addEventListener('click', () => runSyncNow());
  });

  // Multi-select batch edit controls
  el('btn-toggle-select')?.addEventListener('click', () => {
    guardUnsaved(() => setSelectionMode(true));
  });
  el('btn-done-select')?.addEventListener('click', () => setSelectionMode(false));
  el('btn-select-all')?.addEventListener('click', () => {
    const allSelected = state.notes.length > 0 && state.selectedPaths.size === state.notes.length;
    if (allSelected) {
      state.selectedPaths.clear();
    } else {
      state.notes.forEach((n) => state.selectedPaths.add(n.path));
    }
    renderNoteList();
  });
  el('btn-batch-move')?.addEventListener('click', () => openBatchMoveSheet());
  el('btn-batch-trash')?.addEventListener('click', () => openBatchTrashSheet());

  // Batch Move Form
  el('form-batch-move')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const paths = Array.from(state.selectedPaths);
    if (!paths.length) return;
    const folder = el('batch-move-folder').value;
    const errEl = el('batch-move-error');
    errEl.hidden = true;

    const res = await apiFetch('/api/notes/batch/move', {
      method: 'POST',
      body: JSON.stringify({ paths, folder }),
    });
    if (!res.ok) {
      errEl.textContent = res.data.error || 'Unable to move selected notes';
      errEl.hidden = false;
      return;
    }
    closeSheets();
    const moved = res.data.moved || [];
    const errors = res.data.errors || [];
    // Update selectedPath if the currently open note moved
    const curMove = moved.find((m) => m.from === state.selectedPath);
    if (curMove) state.selectedPath = curMove.to;
    setSelectionMode(false);
    await refreshView();
    if (errors.length) {
      showStatus(
        `Moved ${moved.length} ${moved.length === 1 ? 'note' : 'notes'} to ${folderLabel(folder)} (${errors.length} skipped: ${errors[0].error}).`,
        'error'
      );
    } else {
      showStatus(
        `Moved ${moved.length} ${moved.length === 1 ? 'note' : 'notes'} to ${folderLabel(folder)}.`,
        'ok'
      );
    }
  });

  // Warn before tab/browser close when editor has unsaved changes
  window.addEventListener('beforeunload', (e) => {
    if (isEditorDirty()) {
      e.preventDefault();
      e.returnValue = '';
    }
  });

  // Unsaved Changes Sheet Actions
  el('btn-unsaved-save').addEventListener('click', async () => {
    const next = state.pendingUnsavedAction;
    state.pendingUnsavedAction = null;
    closeSheets();
    const ok = await saveCurrentNote();
    if (ok && next) next();
  });
  el('btn-unsaved-keep').addEventListener('click', () => {
    state.pendingUnsavedAction = null;
    closeSheets();
    el('note-editor-textarea')?.focus();
  });
  el('btn-unsaved-discard').addEventListener('click', () => {
    const next = state.pendingUnsavedAction;
    state.pendingUnsavedAction = null;
    if (state.detail) {
      clearLocalDraft(state.detail.note.path);
      state.draftContent = state.detail.raw;
    }
    state.mode = 'read';
    closeAutocomplete();
    closeSheets();
    showStatus('Discarded unsaved changes.', 'ok');
    if (next) next();
  });

  // Hidden image file picker (mobile/accessible alternative to paste/drop)
  el('image-upload-input').addEventListener('change', (e) => {
    const file = e.target.files?.[0];
    const textarea = el('note-editor-textarea');
    if (file && textarea) {
      uploadAndInsertImage(file, textarea);
    }
    e.target.value = '';
  });

  // Command Palette trigger (desktop sidebar + mobile list toolbar) & Mobile Library/Tags Browse
  el('btn-open-palette')?.addEventListener('click', () => openCommandPalette());
  el('btn-open-palette-mobile')?.addEventListener('click', () => openCommandPalette());
  el('btn-mobile-browse')?.addEventListener('click', () => openBrowseSheet());
  const paletteInput = el('palette-input');
  paletteInput.addEventListener('input', () => {
    state.palette.query = paletteInput.value;
    state.palette.items = buildPaletteItems(state.palette.query);
    state.palette.activeIndex = 0;
    renderPaletteResults();
  });
  paletteInput.addEventListener('keydown', (e) => {
    const len = state.palette.items.length;
    if (!len) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      state.palette.activeIndex = (state.palette.activeIndex + 1) % len;
      renderPaletteResults();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      state.palette.activeIndex = (state.palette.activeIndex - 1 + len) % len;
      renderPaletteResults();
    } else if (e.key === 'Enter') {
      e.preventDefault();
      executePaletteItem(state.palette.activeIndex);
    }
  });

  // Sidebar Explore & Trash navigation
  document.querySelectorAll('#sidebar [data-nav]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const targetView = btn.dataset.nav;
      guardUnsaved(() => {
        state.view = targetView;
        state.mode = 'read';
        refreshView();
      });
    });
  });

  // Compact bottom tab bar
  document.querySelectorAll('#tabbar .tab').forEach((tab) => {
    tab.addEventListener('click', () => {
      const target = tab.dataset.tab;
      guardUnsaved(() => {
        el('app-root').dataset.mobileDetail = 'false';
        state.mode = 'read';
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
  });

  // Progressive two-stage side panel toggles:
  // 1) Middle list-pane button controls outer sidebar (3-col <-> 2-col)
  // 2) Inner detail-pane button controls middle list-pane in Notes view (3/2-col <-> 1-col focus),
  //    or outer sidebar in Graph / Vault / Trash views (2-col <-> 1-col)
  const toggleOuterSidebar = () => {
    const root = el('app-root');
    const nextHidden = root.dataset.sidebarHidden !== 'true';
    root.dataset.sidebarHidden = String(nextHidden);
    if (!nextHidden && root.dataset.listHidden === 'true') {
      root.dataset.listHidden = 'false';
    }
    syncPaneToggleButtons();
  };

  const toggleMiddleListPane = () => {
    const root = el('app-root');
    if (state.view !== 'notes') {
      toggleOuterSidebar();
      return;
    }
    const listHidden = root.dataset.listHidden === 'true';
    if (!listHidden) {
      // Progressive collapse: remember sidebar state and collapse both outer & middle into 1-col focus
      state.sidebarHiddenBeforeListCollapse = root.dataset.sidebarHidden === 'true';
      root.dataset.listHidden = 'true';
      root.dataset.sidebarHidden = 'true';
    } else {
      // Restore middle list pane and outer sidebar's prior state
      root.dataset.listHidden = 'false';
      root.dataset.sidebarHidden = String(Boolean(state.sidebarHiddenBeforeListCollapse));
    }
    syncPaneToggleButtons();
  };

  el('btn-toggle-sidebar-list').addEventListener('click', toggleOuterSidebar);
  el('btn-toggle-sidebar-detail').addEventListener('click', toggleMiddleListPane);

  // Mobile back button
  el('btn-mobile-back').addEventListener('click', () => {
    if (state.view === 'trash') {
      state.view = 'vault';
      refreshView();
      return;
    }
    guardUnsaved(() => {
      el('app-root').dataset.mobileDetail = 'false';
      if (state.mode === 'edit') exitEditMode(true);
    });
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
  el('btn-new-note').addEventListener('click', () => guardUnsaved(() => openNewNoteSheet()));
  el('btn-new-mobile').addEventListener('click', () => guardUnsaved(() => openNewNoteSheet()));
  el('btn-save-note').addEventListener('click', () => saveCurrentNote());
  el('btn-cancel-edit').addEventListener('click', () => exitEditMode());
  el('btn-archive-note').addEventListener('click', () => guardUnsaved(() => openArchiveSheet()));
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
      state.pendingUnsavedAction = null;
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

  // Rename Note Form
  el('form-rename').addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!state.detail) return;
    const relPath = state.detail.note.path;
    const encoded = relPath.split('/').map(encodeURIComponent).join('/');
    const newTitle = el('rename-new-title').value.trim();
    const renameFile = el('rename-file-checkbox').checked;
    const errEl = el('rename-error');
    errEl.hidden = true;

    const res = await apiFetch(`/api/notes/${encoded}/rename`, {
      method: 'POST',
      body: JSON.stringify({
        new_title: newTitle,
        base_hash: state.detail.hash,
        rename_file: renameFile,
      }),
    });

    if (res.status === 409 && res.data.conflict) {
      closeSheets();
      openConflictSheet(res.data.conflict);
      showStatus('File changed on disk before rename — conflict preserved.', 'error');
      return;
    }

    if (!res.ok) {
      errEl.textContent = res.data.error || 'Unable to rename note';
      errEl.hidden = false;
      return;
    }

    closeSheets();
    const updatedN = (res.data.updated_references || []).length;
    const conflictN = (res.data.conflicted_references || []).length;
    const msg =
      conflictN > 0
        ? `Renamed to "${res.data.new_title}" · Updated ${updatedN} linked notes (${conflictN} conflicts preserved).`
        : updatedN > 0
          ? `Renamed to "${res.data.new_title}" · Updated [[wikilinks]] in ${updatedN} ${updatedN === 1 ? 'note' : 'notes'}.`
          : `Renamed to "${res.data.new_title}".`;
    showStatus(msg, conflictN > 0 ? 'error' : 'ok');
    await refreshMetadataOnly();
    await openNote(res.data.path, true);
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

  // Move to Trash Confirm (Single or Batch Reversible 30-day soft delete + Undo banner)
  el('btn-confirm-delete').addEventListener('click', async () => {
    if (state.pendingBatchTrash) {
      state.pendingBatchTrash = false;
      const paths = Array.from(state.selectedPaths);
      if (!paths.length) {
        closeSheets();
        return;
      }
      const baseHashes = {};
      for (const p of paths) {
        if (state.detail && state.detail.note.path === p) {
          baseHashes[p] = state.detail.hash;
        } else {
          const item = state.notes.find((n) => n.path === p);
          if (item?.hash) baseHashes[p] = item.hash;
        }
      }
      const res = await apiFetch('/api/notes/batch/trash', {
        method: 'POST',
        body: JSON.stringify({ paths, base_hashes: baseHashes }),
      });
      closeSheets();
      if (!res.ok && res.status !== 409) {
        showStatus(res.data.error || 'Unable to move selected notes to Recently Deleted', 'error');
        return;
      }
      const trashed = res.data.trashed || [];
      const conflicts = res.data.conflicts || [];
      for (const t of trashed) clearLocalDraft(t.original_path);
      if (state.selectedPath && trashed.some((t) => t.original_path === state.selectedPath)) {
        state.selectedPath = null;
        state.detail = null;
        el('app-root').dataset.mobileDetail = 'false';
      }
      setSelectionMode(false);
      await refreshView();
      const trashIds = trashed.map((t) => t.id).filter(Boolean);
      if (conflicts.length && trashed.length) {
        showStatus(
          `Moved ${trashed.length} to Recently Deleted · ${conflicts.length} modified on disk (preserved as conflicts).`,
          'error',
          { label: 'Undo', onClick: () => batchRestoreTrashedNotes(trashIds) }
        );
      } else if (conflicts.length) {
        openConflictSheet(conflicts[0]);
        showStatus(`${conflicts.length} selected ${conflicts.length === 1 ? 'note' : 'notes'} changed on disk — conflicts preserved.`, 'error');
      } else if (trashed.length) {
        showStatus(
          `Moved ${trashed.length} ${trashed.length === 1 ? 'note' : 'notes'} to Recently Deleted.`,
          'ok',
          trashIds.length ? { label: 'Undo', onClick: () => batchRestoreTrashedNotes(trashIds) } : null
        );
      }
      return;
    }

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
    clearLocalDraft(relPath);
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

  // Keyboard shortcuts & modal focus trap (keyboards.md, accessibility.md)
  document.addEventListener('keydown', (e) => {
    const activeSheet = getActiveSheet();
    if (activeSheet && e.key === 'Tab') {
      const focusables = getFocusableElements(activeSheet);
      if (focusables.length) {
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && (document.activeElement === first || !activeSheet.contains(document.activeElement))) {
          e.preventDefault();
          last.focus();
          return;
        }
        if (!e.shiftKey && (document.activeElement === last || !activeSheet.contains(document.activeElement))) {
          e.preventDefault();
          first.focus();
          return;
        }
      }
    }

    const inInput = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName || '');
    const meta = e.metaKey || e.ctrlKey;

    if (meta && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      if (state.palette.open) {
        closeSheets();
      } else {
        openCommandPalette();
      }
      return;
    }

    if (e.key === 'Escape') {
      if (!el('sheet-backdrop').hidden) {
        state.pendingUnsavedAction = null;
        state.pendingBatchTrash = false;
        closeSheets();
      } else if (state.selectionMode) {
        setSelectionMode(false);
      } else if (state.mode === 'edit') {
        exitEditMode();
      }
      return;
    }

    if (meta && e.key === '\\') {
      e.preventDefault();
      if (e.shiftKey) toggleMiddleListPane();
      else toggleOuterSidebar();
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
      guardUnsaved(() => openNewNoteSheet());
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
