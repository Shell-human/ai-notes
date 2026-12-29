/**
 * Zero-dependency, XSS-safe Markdown + [[wikilink]] + ![[image]] renderer for AI Notes.
 */

const IMAGE_EXT_RE = /\.(?:png|jpe?g|gif|webp)$/i;

export function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function safeHref(url) {
  const trimmed = String(url ?? '').trim();
  if (/^(https?:|mailto:|#|\/)/i.test(trimmed)) {
    return escapeHtml(trimmed);
  }
  return '#';
}

function renderImageEmbed(rawTarget, rawMeta, attachmentLookup) {
  const cleanedTarget = rawTarget.trim().replace(/^attachments\//i, '');
  const filename = cleanedTarget.split('/').pop() || cleanedTarget;
  if (!IMAGE_EXT_RE.test(filename)) {
    return `<span class="t-footnote t-secondary">[Embedded file: ${escapeHtml(rawTarget.trim())}]</span>`;
  }

  let alt = filename.replace(IMAGE_EXT_RE, '').replace(/[-_]+/g, ' ');
  let widthAttr = '';
  const meta = (rawMeta || '').trim();
  if (meta) {
    if (/^\d{2,4}$/.test(meta)) {
      widthAttr = ` style="max-width:min(100%, ${meta}px)"`;
    } else {
      const parts = meta.split('|');
      alt = parts[0].trim() || alt;
      if (parts[1] && /^\d{2,4}$/.test(parts[1].trim())) {
        widthAttr = ` style="max-width:min(100%, ${parts[1].trim()}px)"`;
      }
    }
  }

  const staticSrc = attachmentLookup && attachmentLookup[filename];
  const src = staticSrc || `/attachments/${encodeURIComponent(filename)}`;
  return `<figure class="note-figure"><img src="${escapeHtml(src)}" alt="${escapeHtml(alt)}" loading="lazy"${widthAttr}></figure>`;
}

function renderInline(text, linkLookup, attachmentLookup) {
  const placeholders = [];
  const hold = (html) => {
    const token = `\u0000P${placeholders.length}\u0000`;
    placeholders.push(html);
    return token;
  };

  let s = escapeHtml(text);

  // Inline code spans first so brackets/formatting inside code stay untouched
  s = s.replace(/`([^`]+)`/g, (_m, code) => hold(`<code>${code}</code>`));

  // Image embeds ![[file.png|alt or width]]
  s = s.replace(/!\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]*))?\]\]/g, (_m, rawTarget, rawMeta) => {
    return hold(renderImageEmbed(rawTarget, rawMeta, attachmentLookup));
  });

  // Wikilinks [[target#heading|alias]]
  s = s.replace(/\[\[([^\]|#\n]+)(?:#([^\]|\n]*))?(?:\|([^\]\n]*))?\]\]/g, (_m, rawTarget, _heading, rawAlias) => {
    const target = rawTarget.trim();
    const label = (rawAlias || target).trim();
    const path = linkLookup.get(target) || '';
    const cls = path ? 'wikilink' : 'wikilink wikilink--broken';
    const titleAttr = path ? `Open ${escapeHtml(target)}` : `Missing note: ${escapeHtml(target)} — activate to create`;
    return hold(
      `<button type="button" class="${cls}" data-wikilink="${escapeHtml(target)}" data-target-path="${escapeHtml(path)}" title="${titleAttr}">${escapeHtml(label)}</button>`
    );
  });

  // Markdown links [label](url)
  s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, (_m, label, url) => {
    return hold(`<a href="${safeHref(url)}" target="_blank" rel="noopener noreferrer">${label}</a>`);
  });

  // Bold, italic, strikethrough
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/__([^_]+)__/g, '<strong>$1</strong>');
  s = s.replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, '<em>$1</em>');
  s = s.replace(/~~([^~]+)~~/g, '<del>$1</del>');

  return s.replace(/\u0000P(\d+)\u0000/g, (_m, idx) => placeholders[Number(idx)] ?? '');
}

export function renderMarkdown(markdown, linkLookup = new Map(), attachmentLookup = null) {
  const lines = String(markdown ?? '').replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    // Fenced code block
    const fence = line.match(/^\s*(`{3,}|~{3,})(.*)$/);
    if (fence) {
      const marker = fence[1];
      const lang = fence[2].trim();
      const buf = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith(marker)) {
        buf.push(lines[i]);
        i += 1;
      }
      i += 1;
      const langClass = lang ? ` class="lang-${escapeHtml(lang)}"` : '';
      out.push(`<pre><code${langClass}>${escapeHtml(buf.join('\n'))}</code></pre>`);
      continue;
    }

    // Blank line
    if (!line.trim()) {
      i += 1;
      continue;
    }

    // Standalone image embed line -> avoid wrapping <figure> inside <p>
    const soloEmbed = line.trim().match(/^!\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]*))?\]\]$/);
    if (soloEmbed) {
      out.push(renderImageEmbed(soloEmbed[1], soloEmbed[2], attachmentLookup));
      i += 1;
      continue;
    }

    // Horizontal rule
    if (/^\s*(?:---|\*\*\*|___)\s*$/.test(line)) {
      out.push('<hr>');
      i += 1;
      continue;
    }

    // Headings
    const heading = line.match(/^(#{1,6})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      const level = heading[1].length;
      out.push(`<h${level}>${renderInline(heading[2], linkLookup, attachmentLookup)}</h${level}>`);
      i += 1;
      continue;
    }

    // Blockquote
    if (/^\s*>\s?/.test(line)) {
      const quoteLines = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quoteLines.push(lines[i].replace(/^\s*>\s?/, ''));
        i += 1;
      }
      out.push(
        `<blockquote><p>${quoteLines.map((q) => renderInline(q, linkLookup, attachmentLookup)).join('<br>')}</p></blockquote>`
      );
      continue;
    }

    // GFM Table
    if (line.includes('|') && i + 1 < lines.length && /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$/.test(lines[i + 1])) {
      const splitRow = (r) => r.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
      const headers = splitRow(line);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
        rows.push(splitRow(lines[i]));
        i += 1;
      }
      const thead = `<thead><tr>${headers.map((h) => `<th>${renderInline(h, linkLookup, attachmentLookup)}</th>`).join('')}</tr></thead>`;
      const tbody = `<tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${renderInline(c, linkLookup, attachmentLookup)}</td>`).join('')}</tr>`).join('')}</tbody>`;
      out.push(`<table>${thead}${tbody}</table>`);
      continue;
    }

    // Unordered list (including task list items)
    if (/^\s*[-+*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*[-+*]\s+/.test(lines[i])) {
        const rawItem = lines[i].replace(/^\s*[-+*]\s+/, '');
        const task = rawItem.match(/^\[( |x|X)\]\s+(.*)$/);
        if (task) {
          const checked = task[1].toLowerCase() === 'x';
          const mark = checked ? '☑' : '☐';
          items.push(`<li><span aria-hidden="true">${mark}</span> ${renderInline(task[2], linkLookup, attachmentLookup)}</li>`);
        } else {
          items.push(`<li>${renderInline(rawItem, linkLookup, attachmentLookup)}</li>`);
        }
        i += 1;
      }
      out.push(`<ul>${items.join('')}</ul>`);
      continue;
    }

    // Ordered list
    if (/^\s*\d+\.\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(`<li>${renderInline(lines[i].replace(/^\s*\d+\.\s+/, ''), linkLookup, attachmentLookup)}</li>`);
        i += 1;
      }
      out.push(`<ol>${items.join('')}</ol>`);
      continue;
    }

    // Paragraph
    const para = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^\s*(`{3,}|~{3,})/.test(lines[i]) &&
      !/^(#{1,6})\s+/.test(lines[i]) &&
      !/^\s*>\s?/.test(lines[i]) &&
      !/^\s*[-+*]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i]) &&
      !/^\s*!\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]*))?\]\]\s*$/.test(lines[i])
    ) {
      para.push(lines[i]);
      i += 1;
    }
    out.push(`<p>${para.map((p) => renderInline(p, linkLookup, attachmentLookup)).join('<br>')}</p>`);
  }

  return out.join('\n');
}
