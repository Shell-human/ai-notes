/**
 * Zero-dependency, XSS-safe recursive Markdown + Obsidian ([[wikilink]], ![[image]], Callouts) renderer.
 *
 * Supports:
 * - Headings (h1-h6) with unique Unicode/CJK-safe anchor IDs (slugifyHeading)
 * - Recursive multi-level nested lists (ul/ol/mixed) & clean task lists (- [ ] / - [x])
 * - Recursive blockquotes (multi-paragraph, nested > >, lists/code inside quotes)
 * - Obsidian Callouts (> [!NOTE|TIP|IMPORTANT|WARNING|CAUTION|...])
 * - GFM Tables with horizontal scroll wrapper, column alignment (:--- / :---: / ---:),
 *   and inline-code / escaped-pipe (`\|`) safe splitting
 * - Fenced code blocks (3+ backticks or tildes with exact closing fence match) + language badge + copy button
 * - Standard Markdown images ![alt](url) & Obsidian embeds ![[file.png|alt|width]] (balanced parens)
 * - Wikilinks [[Target#Heading|Alias]] and same-note [[#Heading]], plus escaped \[[literal]]
 * - Balanced-paren links [label](url), same-page #anchor links (no target="_blank"), unsafe-URL blocking
 * - Inline emphasis (**bold**, *italic*, _italic_, ***bold italic***, nested **bold *italic***),
 *   ~~strikethrough~~, ==highlight==, multi-backtick inline code, and HTML comment stripping
 */

const IMAGE_EXT_RE = /\.(?:png|jpe?g|gif|webp)$/i;

const CALLOUT_TONES = {
  note: { tone: 'info', label: 'Note' },
  info: { tone: 'info', label: 'Info' },
  abstract: { tone: 'info', label: 'Abstract' },
  summary: { tone: 'info', label: 'Summary' },
  todo: { tone: 'info', label: 'To Do' },
  tip: { tone: 'tip', label: 'Tip' },
  hint: { tone: 'tip', label: 'Hint' },
  success: { tone: 'tip', label: 'Success' },
  important: { tone: 'important', label: 'Important' },
  question: { tone: 'warn', label: 'Question' },
  warning: { tone: 'warn', label: 'Warning' },
  caution: { tone: 'danger', label: 'Caution' },
  danger: { tone: 'danger', label: 'Danger' },
  failure: { tone: 'danger', label: 'Failure' },
  bug: { tone: 'danger', label: 'Bug' },
  example: { tone: 'info', label: 'Example' },
  quote: { tone: 'info', label: 'Quote' },
};

const CALLOUT_ICONS = {
  info: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="7.2"/><path d="M10 9v4.5M10 6.3h.01"/></svg>',
  tip: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7.5 14.5h5M8.3 17h3.4M10 3a5 5 0 0 0-3 9c.7.5 1 1.2 1 2h4c0-.8.3-1.5 1-2a5 5 0 0 0-3-9z"/></svg>',
  important: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 3.2 17.5 16H2.5L10 3.2z"/><path d="M10 8v3.5M10 14h.01"/></svg>',
  warn: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 3.2 17.5 16H2.5L10 3.2z"/><path d="M10 8v3.5M10 14h.01"/></svg>',
  danger: '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="7.2"/><path d="M10 6.5v4.5M10 13.7h.01"/></svg>',
};

const HR_RE = /^\s*(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})\s*$/;
const FENCE_OPEN_RE = /^\s*(`{3,}|~{3,})(.*)$/;
const HEADING_RE = /^(#{1,6})\s+(.+?)\s*#*\s*$/;
const UL_ITEM_RE = /^([ \t]*)([-+*])\s+(.*)$/;
const OL_ITEM_RE = /^([ \t]*)(\d+)[.)]\s+(.*)$/;
const SOLO_WIKI_IMG_RE = /^!\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]*))?\]\]$/;

export function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function slugifyHeading(text) {
  const plain = String(text ?? '')
    .replace(/!\[\[[^\]]*\]\]/g, '')
    .replace(/\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]/g, (_m, t, alias) => alias || t)
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/[`*_~=#]/g, '')
    .trim()
    .toLowerCase();
  const slug = plain
    .replace(/[^\p{L}\p{N}\s-]/gu, '')
    .replace(/[\s_-]+/g, '-')
    .replace(/^-+|-+$/g, '');
  return slug || 'section';
}

function uniqueSlug(text, seenSlugs) {
  const base = slugifyHeading(text);
  const count = seenSlugs.get(base) || 0;
  seenSlugs.set(base, count + 1);
  return count === 0 ? base : `${base}-${count + 1}`;
}

function safeHref(url) {
  const trimmed = String(url ?? '').trim();
  if (/^(https?:|mailto:|#|\/)/i.test(trimmed)) {
    return trimmed;
  }
  return null;
}

function safeImageSrc(url) {
  const trimmed = String(url ?? '').trim();
  if (/^(https?:|\/)/i.test(trimmed)) {
    return trimmed;
  }
  if (/^attachments\/[^?#\s]+$/i.test(trimmed)) {
    return `/${trimmed}`;
  }
  return null;
}

function renderObsidianImage(rawTarget, rawMeta, attachmentLookup, inline = false) {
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
  const imgTag = `<img src="${escapeHtml(src)}" alt="${escapeHtml(alt)}" data-fallback-name="${escapeHtml(filename)}" loading="lazy"${widthAttr}>`;
  return inline
    ? `<span class="inline-image-wrap">${imgTag}</span>`
    : `<figure class="note-figure">${imgTag}</figure>`;
}

function renderStandardImage(alt, url, inline = false) {
  const cleanSrc = safeImageSrc(url);
  if (!cleanSrc) {
    return `<span class="t-footnote t-secondary">[Blocked image: ${escapeHtml(alt || url)}]</span>`;
  }
  const fallbackName = alt || cleanSrc.split('/').pop() || 'Image';
  const imgTag = `<img src="${escapeHtml(cleanSrc)}" alt="${escapeHtml(alt)}" data-fallback-name="${escapeHtml(fallbackName)}" loading="lazy">`;
  return inline
    ? `<span class="inline-image-wrap">${imgTag}</span>`
    : `<figure class="note-figure">${imgTag}</figure>`;
}

/**
 * Parse a balanced Markdown link/image destination starting at `(` index.
 * Handles nested parentheses like `https://en.wikipedia.org/wiki/Foo_(bar)` and `javascript:alert(1)`.
 */
function parseBalancedLinkTarget(str, openParenIndex) {
  if (str[openParenIndex] !== '(') return null;
  let i = openParenIndex + 1;
  while (i < str.length && /\s/.test(str[i])) i += 1;

  // Angle-bracketed destination: <url>
  if (str[i] === '<') {
    const closeAngle = str.indexOf('>', i + 1);
    if (closeAngle < 0) return null;
    const url = str.slice(i + 1, closeAngle).trim();
    const closeParen = str.indexOf(')', closeAngle + 1);
    if (closeParen < 0) return null;
    return { url, endIndex: closeParen };
  }

  let depth = 0;
  let start = i;
  let endUrl = -1;
  while (i < str.length) {
    const ch = str[i];
    if (ch === '\\' && i + 1 < str.length) {
      i += 2;
      continue;
    }
    if (ch === '(') {
      depth += 1;
    } else if (ch === ')') {
      if (depth === 0) {
        endUrl = i;
        break;
      }
      depth -= 1;
    } else if (/\s/.test(ch) && depth === 0) {
      // Optional quoted title after URL: [text](url "title")
      const url = str.slice(start, i).trim();
      let j = i;
      while (j < str.length && /\s/.test(str[j])) j += 1;
      if (str[j] === '"' || str[j] === "'") {
        const quote = str[j];
        j += 1;
        while (j < str.length && str[j] !== quote) {
          if (str[j] === '\\') j += 1;
          j += 1;
        }
        j += 1;
      }
      while (j < str.length && /\s/.test(str[j])) j += 1;
      if (str[j] === ')') {
        return { url, endIndex: j };
      }
      return null;
    }
    i += 1;
  }

  if (endUrl < 0) return null;
  return { url: str.slice(start, endUrl).trim(), endIndex: endUrl };
}

/**
 * Replace multi-backtick inline code spans (CommonMark §6.1) cleanly before any other inline rule.
 */
function maskInlineCode(raw, hold) {
  let out = '';
  let i = 0;
  while (i < raw.length) {
    if (raw[i] === '\\' && raw[i + 1] === '`') {
      out += hold('`');
      i += 2;
      continue;
    }
    if (raw[i] !== '`') {
      out += raw[i];
      i += 1;
      continue;
    }
    let tickLen = 0;
    while (i + tickLen < raw.length && raw[i + tickLen] === '`') tickLen += 1;
    let search = i + tickLen;
    let closeAt = -1;
    while (search < raw.length) {
      if (raw[search] === '`') {
        let run = 0;
        while (search + run < raw.length && raw[search + run] === '`') run += 1;
        if (run === tickLen) {
          closeAt = search;
          break;
        }
        search += run;
      } else {
        search += 1;
      }
    }
    if (closeAt >= 0) {
      let code = raw.slice(i + tickLen, closeAt);
      if (code.length >= 2 && code.startsWith(' ') && code.endsWith(' ') && /[^ ]/.test(code)) {
        code = code.slice(1, -1);
      }
      out += hold(`<code>${escapeHtml(code)}</code>`);
      i = closeAt + tickLen;
    } else {
      out += '`'.repeat(tickLen);
      i += tickLen;
    }
  }
  return out;
}

/**
 * Replace standard Markdown images ![alt](url) and links [label](url) with balanced-paren parsing.
 */
function replaceMarkdownLinksAndImages(str, hold, linkLookup, attachmentLookup) {
  let out = '';
  let i = 0;
  while (i < str.length) {
    const isImage = str[i] === '!' && str[i + 1] === '[';
    const isLink = !isImage && str[i] === '[';
    if (!isImage && !isLink) {
      out += str[i];
      i += 1;
      continue;
    }

    const bracketStart = isImage ? i + 1 : i;
    // Skip wikilinks [[...]] (handled separately)
    if (str[bracketStart + 1] === '[') {
      out += str[i];
      i += 1;
      continue;
    }

    // Find matching closing ]
    let depth = 0;
    let closeBracket = -1;
    for (let j = bracketStart; j < str.length; j += 1) {
      if (str[j] === '\\' && j + 1 < str.length) {
        j += 1;
        continue;
      }
      if (str[j] === '[') depth += 1;
      else if (str[j] === ']') {
        depth -= 1;
        if (depth === 0) {
          closeBracket = j;
          break;
        }
      }
    }

    if (closeBracket < 0 || str[closeBracket + 1] !== '(') {
      out += str[i];
      i += 1;
      continue;
    }

    const parsed = parseBalancedLinkTarget(str, closeBracket + 1);
    if (!parsed) {
      out += str[i];
      i += 1;
      continue;
    }

    const labelRaw = str.slice(bracketStart + 1, closeBracket);
    if (isImage) {
      out += hold(renderStandardImage(labelRaw, parsed.url, true));
    } else {
      const cleanHref = safeHref(parsed.url);
      const renderedLabel = renderInline(labelRaw, linkLookup, attachmentLookup);
      if (!cleanHref) {
        out += hold(`<span class="md-blocked-link" title="Blocked unsafe link">${renderedLabel}</span>`);
      } else if (cleanHref.startsWith('#')) {
        out += hold(`<a href="${escapeHtml(cleanHref)}" class="md-anchor-link">${renderedLabel}</a>`);
      } else {
        out += hold(`<a href="${escapeHtml(cleanHref)}" target="_blank" rel="noopener noreferrer">${renderedLabel}</a>`);
      }
    }
    i = parsed.endIndex + 1;
  }
  return out;
}

function renderInline(text, linkLookup, attachmentLookup) {
  const placeholders = [];
  const hold = (html) => {
    const token = `\u0000P${placeholders.length}\u0000`;
    placeholders.push(html);
    return token;
  };

  // 1. Mask inline code spans (multi-backtick safe)
  let s = maskInlineCode(String(text ?? ''), hold);

  // 2. Strip inline HTML comments outside code spans
  s = s.replace(/<!--[\s\S]*?-->/g, '');

  // 3. Protect escaped wikilinks \[[...]] and escaped punctuation before link/format rules
  s = s.replace(/\\\[\[/g, () => hold('[['));
  s = s.replace(/\\!(\[\[|\[)/g, (_m, br) => hold('!') + br);
  s = s.replace(/\\([\\*_~=\[\]()!|])/g, (_m, ch) => hold(escapeHtml(ch)));

  // 4. Obsidian image embeds ![[file.png|alt or width]]
  s = s.replace(/!\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|([^\]\n]*))?\]\]/g, (_m, rawTarget, rawMeta) => {
    return hold(renderObsidianImage(rawTarget, rawMeta, attachmentLookup, true));
  });

  // 5. Wikilinks [[Target#Heading|Alias]] and same-note [[#Heading|Alias]]
  s = s.replace(/\[\[([^\]|#\n]*)(?:#([^\]|\n]*))?(?:\|([^\]\n]*))?\]\]/g, (full, rawTarget, rawHeading, rawAlias) => {
    const target = rawTarget.trim();
    const heading = (rawHeading || '').trim();
    if (!target && !heading) return full;

    // Same-note section link [[#Heading]]
    if (!target && heading) {
      const label = (rawAlias || heading).trim();
      const slug = slugifyHeading(heading);
      return hold(
        `<a href="#${escapeHtml(slug)}" class="wikilink md-anchor-link" data-target-heading="${escapeHtml(heading)}" title="Jump to ${escapeHtml(heading)}">${escapeHtml(label)}</a>`
      );
    }

    const label = (rawAlias || (heading ? `${target} › ${heading}` : target)).trim();
    const path = linkLookup.get(target) || '';
    const cls = path ? 'wikilink' : 'wikilink wikilink--broken';
    const titleAttr = path
      ? heading
        ? `Open ${escapeHtml(target)} › ${escapeHtml(heading)}`
        : `Open ${escapeHtml(target)}`
      : `Missing note: ${escapeHtml(target)} — activate to create`;
    return hold(
      `<button type="button" class="${cls}" data-wikilink="${escapeHtml(target)}" data-target-path="${escapeHtml(path)}" data-target-heading="${escapeHtml(heading)}" title="${titleAttr}">${escapeHtml(label)}</button>`
    );
  });

  // 6. Standard Markdown images ![alt](url) and links [label](url) with balanced parens
  s = replaceMarkdownLinksAndImages(s, hold, linkLookup, attachmentLookup);

  // 7. Escape all remaining raw HTML (XSS-safe)
  s = escapeHtml(s);

  // 8. Highlight, strikethrough, bold+italic, bold (nesting-safe), italic (* and word-safe _)
  s = s.replace(/==([^=\n]+?)==/g, '<mark>$1</mark>');
  s = s.replace(/~~([^~\n]+?)~~/g, '<del>$1</del>');
  s = s.replace(/\*\*\*([^\n]+?)\*\*\*/g, '<strong><em>$1</em></strong>');
  s = s.replace(/(?<![\p{L}\p{N}_])___([^\n]+?)___(?![\p{L}\p{N}_])/gu, '<strong><em>$1</em></strong>');
  s = s.replace(/\*\*((?:(?!\*\*).|\*(?=\*\*(?!\*)))+?)\*\*(?!\*)/g, '<strong>$1</strong>');
  s = s.replace(/(?<![\p{L}\p{N}_])__((?:(?!__).)+?)__(?![\p{L}\p{N}_])/gu, '<strong>$1</strong>');
  s = s.replace(/(?<!\*)\*([^*\n]+?)\*(?!\*)/g, '<em>$1</em>');
  s = s.replace(/(?<![\p{L}\p{N}_])_([^_\n]+?)_(?![\p{L}\p{N}_])/gu, '<em>$1</em>');

  // 9. Restore placeholders (loop once for any nested holds)
  let prev;
  do {
    prev = s;
    s = s.replace(/\u0000P(\d+)\u0000/g, (_m, idx) => placeholders[Number(idx)] ?? '');
  } while (s !== prev && s.includes('\u0000P'));

  return s;
}

/* ---------- Table Parsing Helpers ---------- */

function splitTableRow(row) {
  const trimmed = row.trim();
  let start = trimmed.startsWith('|') ? 1 : 0;
  let end = trimmed.length;
  if (trimmed.endsWith('|')) {
    // Only strip trailing pipe if it is NOT escaped
    let backslashes = 0;
    for (let k = end - 2; k >= start && trimmed[k] === '\\'; k -= 1) backslashes += 1;
    if (backslashes % 2 === 0) end -= 1;
  }

  const cells = [];
  let cur = '';
  let inCodeTicks = 0;
  let i = start;
  while (i < end) {
    const ch = trimmed[i];
    if (ch === '`') {
      let run = 0;
      while (i + run < end && trimmed[i + run] === '`') run += 1;
      if (inCodeTicks === 0) inCodeTicks = run;
      else if (inCodeTicks === run) inCodeTicks = 0;
      cur += '`'.repeat(run);
      i += run;
      continue;
    }
    if (ch === '\\' && i + 1 < end && trimmed[i + 1] === '|') {
      cur += '|';
      i += 2;
      continue;
    }
    if (ch === '|' && inCodeTicks === 0) {
      cells.push(cur.trim());
      cur = '';
      i += 1;
      continue;
    }
    cur += ch;
    i += 1;
  }
  cells.push(cur.trim());
  return cells;
}

function parseTableSeparator(line) {
  if (!line || !line.includes('-')) return null;
  const raw = line.trim();
  if (!raw.includes('|') && !/^:?-{3,}:?$/.test(raw)) return null;
  const parts = splitTableRow(raw);
  if (!parts.length) return null;
  const alignments = [];
  for (const part of parts) {
    if (!/^:?-{3,}:?$/.test(part)) return null;
    const left = part.startsWith(':');
    const right = part.endsWith(':');
    if (left && right) alignments.push('center');
    else if (right) alignments.push('right');
    else if (left) alignments.push('left');
    else alignments.push(null);
  }
  return alignments;
}

function isTableStart(lines, idx) {
  if (idx + 1 >= lines.length) return false;
  if (!lines[idx].includes('|')) return false;
  const sep = parseTableSeparator(lines[idx + 1]);
  if (!sep) return false;
  const headerCells = splitTableRow(lines[idx]);
  return headerCells.length >= 1 && sep.length >= 1;
}

function isStandaloneStandardImage(trimmedLine) {
  if (!trimmedLine.startsWith('![')) return null;
  if (trimmedLine.startsWith('![[')) return null;
  let depth = 0;
  let closeBracket = -1;
  for (let j = 1; j < trimmedLine.length; j += 1) {
    if (trimmedLine[j] === '\\' && j + 1 < trimmedLine.length) {
      j += 1;
      continue;
    }
    if (trimmedLine[j] === '[') depth += 1;
    else if (trimmedLine[j] === ']') {
      depth -= 1;
      if (depth === 0) {
        closeBracket = j;
        break;
      }
    }
  }
  if (closeBracket < 0 || trimmedLine[closeBracket + 1] !== '(') return null;
  const parsed = parseBalancedLinkTarget(trimmedLine, closeBracket + 1);
  if (!parsed || parsed.endIndex !== trimmedLine.length - 1) return null;
  return { alt: trimmedLine.slice(2, closeBracket), url: parsed.url };
}

function indentWidth(whitespace) {
  let w = 0;
  for (const ch of whitespace) {
    w += ch === '\t' ? 2 : 1;
  }
  return w;
}

function matchListItem(line) {
  const ul = line.match(UL_ITEM_RE);
  if (ul) {
    return { type: 'ul', indent: indentWidth(ul[1]), content: ul[3], markerLen: ul[1].length + ul[2].length + 1 };
  }
  const ol = line.match(OL_ITEM_RE);
  if (ol) {
    return { type: 'ol', indent: indentWidth(ol[1]), content: ol[3], startNum: Number(ol[2]), markerLen: ol[1].length + ol[2].length + 2 };
  }
  return null;
}

function dedentLines(lines, stripCols) {
  return lines.map((l) => {
    let removed = 0;
    let idx = 0;
    while (idx < l.length && removed < stripCols) {
      if (l[idx] === '\t') removed += 2;
      else if (l[idx] === ' ') removed += 1;
      else break;
      idx += 1;
    }
    return l.slice(idx);
  });
}

function renderListBlock(lines, startIdx, linkLookup, attachmentLookup, seenSlugs) {
  const first = matchListItem(lines[startIdx]);
  const listType = first.type;
  const baseIndent = first.indent;
  const startAttr = listType === 'ol' && first.startNum && first.startNum !== 1 ? ` start="${first.startNum}"` : '';

  const items = [];
  let taskCount = 0;
  let i = startIdx;

  while (i < lines.length) {
    const cur = matchListItem(lines[i]);
    if (!cur || cur.indent < baseIndent || (cur.indent === baseIndent && cur.type !== listType)) {
      break;
    }
    if (cur.indent > baseIndent) {
      // Malformed deeper indent without parent item — break cleanly
      break;
    }

    const itemFirstLine = cur.content;
    const childIndent = baseIndent + 2;
    const subLines = [];
    i += 1;

    while (i < lines.length) {
      const nextLine = lines[i];
      if (!nextLine.trim()) {
        // Look ahead to see if another indented child or same-level item follows
        let peek = i + 1;
        while (peek < lines.length && !lines[peek].trim()) peek += 1;
        if (peek < lines.length) {
          const nextMatch = matchListItem(lines[peek]);
          const nextSpaces = indentWidth((lines[peek].match(/^[ \t]*/) || [''])[0]);
          if (nextMatch && nextMatch.indent > baseIndent) {
            subLines.push('');
            i += 1;
            continue;
          }
          if (!nextMatch && nextSpaces >= childIndent) {
            subLines.push('');
            i += 1;
            continue;
          }
        }
        break;
      }

      const nextMatch = matchListItem(nextLine);
      if (nextMatch) {
        if (nextMatch.indent <= baseIndent) break;
        subLines.push(nextLine);
        i += 1;
        continue;
      }

      const leadingCols = indentWidth((nextLine.match(/^[ \t]*/) || [''])[0]);
      if (leadingCols >= childIndent) {
        subLines.push(nextLine);
        i += 1;
        continue;
      }
      break;
    }

    // Trim trailing blank sublines
    while (subLines.length && !subLines[subLines.length - 1].trim()) subLines.pop();

    const taskMatch = listType === 'ul' ? itemFirstLine.match(/^\[( |x|X)\]\s+(.*)$/) : null;
    let headHtml;
    let liClass = '';
    if (taskMatch) {
      taskCount += 1;
      const checked = taskMatch[1].toLowerCase() === 'x';
      liClass = ' class="task-list-item"';
      const box = checked
        ? '<span class="task-box task-box--checked" role="img" aria-label="Completed"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m3.5 8.5 3 3 6-6.5"/></svg></span>'
        : '<span class="task-box" role="img" aria-label="Not completed"></span>';
      headHtml = `${box}<span class="task-text${checked ? ' task-text--done' : ''}">${renderInline(taskMatch[2], linkLookup, attachmentLookup)}</span>`;
    } else {
      headHtml = renderInline(itemFirstLine, linkLookup, attachmentLookup);
    }

    const nestedHtml = subLines.length
      ? `\n${renderBlocks(dedentLines(subLines, childIndent), linkLookup, attachmentLookup, seenSlugs)}`
      : '';
    items.push(`<li${liClass}>${headHtml}${nestedHtml}</li>`);
  }

  const listClass = listType === 'ul' && taskCount > 0 && taskCount === items.length ? ' class="task-list"' : '';
  return {
    html: `<${listType}${listClass}${startAttr}>${items.join('')}</${listType}>`,
    nextIndex: i,
  };
}

function renderBlocks(lines, linkLookup, attachmentLookup, seenSlugs) {
  const out = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    // 1. Blank line
    if (!trimmed) {
      i += 1;
      continue;
    }

    // 2. Block HTML comment <!-- ... -->
    if (trimmed.startsWith('<!--')) {
      if (trimmed.includes('-->')) {
        const rest = trimmed.replace(/^<!--[\s\S]*?-->\s*/, '');
        i += 1;
        if (rest) {
          out.push(`<p>${renderInline(rest, linkLookup, attachmentLookup)}</p>`);
        }
        continue;
      }
      i += 1;
      while (i < lines.length && !lines[i].includes('-->')) i += 1;
      i += 1;
      continue;
    }

    // 3. Fenced code block (exact closing fence matching marker char & min length)
    const fence = line.match(FENCE_OPEN_RE);
    if (fence) {
      const marker = fence[1];
      const markerChar = marker[0];
      const closeRe = new RegExp(`^\\s*${markerChar === '`' ? '`' : '~'}{${marker.length},}\\s*$`);
      const lang = fence[2].trim().split(/\s+/)[0] || '';
      const buf = [];
      i += 1;
      while (i < lines.length && !closeRe.test(lines[i])) {
        buf.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1;
      const langClass = lang ? ` class="lang-${escapeHtml(lang)}"` : '';
      const langBadge = lang ? `<span class="code-lang">${escapeHtml(lang)}</span>` : '<span class="code-lang">code</span>';
      out.push(
        `<div class="code-block"><div class="code-block-head">${langBadge}<button type="button" class="code-copy-btn" aria-label="Copy code">Copy</button></div><pre><code${langClass}>${escapeHtml(buf.join('\n'))}</code></pre></div>`
      );
      continue;
    }

    // 4. Standalone Obsidian image embed ![[file.png|...]]
    const soloWikiImg = trimmed.match(SOLO_WIKI_IMG_RE);
    if (soloWikiImg) {
      out.push(renderObsidianImage(soloWikiImg[1], soloWikiImg[2], attachmentLookup, false));
      i += 1;
      continue;
    }

    // 5. Standalone standard Markdown image ![alt](url)
    const soloStdImg = isStandaloneStandardImage(trimmed);
    if (soloStdImg) {
      out.push(renderStandardImage(soloStdImg.alt, soloStdImg.url, false));
      i += 1;
      continue;
    }

    // 6. Horizontal rule
    if (HR_RE.test(line)) {
      out.push('<hr>');
      i += 1;
      continue;
    }

    // 7. Headings (# .. ######) with unique anchor slug IDs
    const heading = line.match(HEADING_RE);
    if (heading) {
      const level = heading[1].length;
      const slug = uniqueSlug(heading[2], seenSlugs);
      out.push(`<h${level} id="${escapeHtml(slug)}">${renderInline(heading[2], linkLookup, attachmentLookup)}</h${level}>`);
      i += 1;
      continue;
    }

    // 8. Recursive Blockquotes & Obsidian Callouts (> [!TYPE] Title)
    if (/^\s*>\s?/.test(line)) {
      const quoteLines = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quoteLines.push(lines[i].replace(/^\s*>\s?/, ''));
        i += 1;
      }

      const calloutMatch = quoteLines[0].trim().match(/^\[!([a-zA-Z]+)\](?:[+-])?(?:\s+(.*))?$/);
      if (calloutMatch && CALLOUT_TONES[calloutMatch[1].toLowerCase()]) {
        const key = calloutMatch[1].toLowerCase();
        const cfg = CALLOUT_TONES[key];
        const customTitle = (calloutMatch[2] || '').trim();
        const titleHtml = customTitle ? renderInline(customTitle, linkLookup, attachmentLookup) : escapeHtml(cfg.label);
        const bodyLines = quoteLines.slice(1);
        const bodyHtml = bodyLines.length ? renderBlocks(bodyLines, linkLookup, attachmentLookup, seenSlugs) : '';
        out.push(
          `<aside class="callout callout--${cfg.tone}"><div class="callout-title">${CALLOUT_ICONS[cfg.tone]}<span>${titleHtml}</span></div>${bodyHtml ? `<div class="callout-body">${bodyHtml}</div>` : ''}</aside>`
        );
      } else {
        const innerHtml = renderBlocks(quoteLines, linkLookup, attachmentLookup, seenSlugs);
        out.push(`<blockquote>${innerHtml}</blockquote>`);
      }
      continue;
    }

    // 9. GFM Table (scroll-wrapped, alignment-aware, pipe-safe)
    if (isTableStart(lines, i)) {
      const headers = splitTableRow(lines[i]);
      const alignments = parseTableSeparator(lines[i + 1]) || [];
      const colCount = Math.max(headers.length, alignments.length);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes('|') && !HR_RE.test(lines[i])) {
        rows.push(splitTableRow(lines[i]));
        i += 1;
      }

      const alignAttr = (idx) => (alignments[idx] ? ` style="text-align:${alignments[idx]}"` : '');
      const ths = Array.from({ length: colCount }, (_, idx) => {
        return `<th${alignAttr(idx)}>${renderInline(headers[idx] || '', linkLookup, attachmentLookup)}</th>`;
      }).join('');
      const trs = rows
        .map((r) => {
          const tds = Array.from({ length: colCount }, (_, idx) => {
            return `<td${alignAttr(idx)}>${renderInline(r[idx] || '', linkLookup, attachmentLookup)}</td>`;
          }).join('');
          return `<tr>${tds}</tr>`;
        })
        .join('');

      out.push(
        `<div class="table-wrap" tabindex="0" role="region" aria-label="Scrollable table"><table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div>`
      );
      continue;
    }

    // 10. Recursive Nested Lists (ul / ol / task lists)
    if (matchListItem(line)) {
      const res = renderListBlock(lines, i, linkLookup, attachmentLookup, seenSlugs);
      out.push(res.html);
      i = res.nextIndex;
      continue;
    }

    // 11. Paragraph (terminates cleanly before fences, headings, HR, quotes, lists, tables, solo images, comments)
    const para = [];
    while (i < lines.length) {
      const curLine = lines[i];
      const curTrim = curLine.trim();
      if (
        !curTrim ||
        curTrim.startsWith('<!--') ||
        FENCE_OPEN_RE.test(curLine) ||
        HR_RE.test(curLine) ||
        HEADING_RE.test(curLine) ||
        /^\s*>\s?/.test(curLine) ||
        matchListItem(curLine) ||
        SOLO_WIKI_IMG_RE.test(curTrim) ||
        isStandaloneStandardImage(curTrim) ||
        isTableStart(lines, i)
      ) {
        break;
      }
      para.push(curLine);
      i += 1;
    }
    if (para.length) {
      out.push(`<p>${para.map((p) => renderInline(p, linkLookup, attachmentLookup)).join('<br>')}</p>`);
    } else {
      // Safety guard against any unforeseen non-advancing line
      out.push(`<p>${renderInline(line, linkLookup, attachmentLookup)}</p>`);
      i += 1;
    }
  }

  return out.join('\n');
}

export function renderMarkdown(markdown, linkLookup = new Map(), attachmentLookup = null) {
  const lines = String(markdown ?? '').replace(/\r\n/g, '\n').split('\n');
  const seenSlugs = new Map();
  return renderBlocks(lines, linkLookup, attachmentLookup, seenSlugs);
}
