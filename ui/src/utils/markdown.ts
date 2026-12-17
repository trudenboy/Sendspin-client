/**
 * Minimal, zero-dependency, XSS-safe Markdown-to-HTML renderer for assistant replies.
 *
 * Security model:
 * 1. Escapes all HTML special characters upfront so raw tags never execute.
 * 2. Extracts fenced code blocks into placeholders before inline formatting so code
 *    contents are never interpreted as Markdown.
 * 3. Allows only explicit `http://` and `https://` URLs inside links.
 */

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function isSafeHttpUrl(url: string): boolean {
  const trimmed = url.trim().toLowerCase()
  return trimmed.startsWith('https://') || trimmed.startsWith('http://')
}

function renderInline(escaped: string): string {
  const codeSpans: string[] = []
  let out = escaped.replace(/`([^`\n]+)`/g, (_m, code: string) => {
    const idx = codeSpans.length
    codeSpans.push(`<code>${code}</code>`)
    return `\u0000CS${idx}\u0000`
  })

  // Safe links [label](https://...) — remember label/url are already HTML-escaped.
  out = out.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (full, label: string, url: string) => {
    if (!isSafeHttpUrl(url)) return full
    return `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`
  })

  // Bold, italic, strikethrough
  out = out.replace(/\*\*([^*\n]+(?:\*[^*\n]+)*)\*\*/g, '<strong>$1</strong>')
  out = out.replace(/__([^_\n]+(?:_[^_\n]+)*)__/g, '<strong>$1</strong>')
  out = out.replace(/~~([^~\n]+)~~/g, '<del>$1</del>')
  out = out.replace(/(^|[^*\w])\*([^*\n]+)\*(?=[^*\w]|$)/g, '$1<em>$2</em>')

  // Restore inline code spans
  out = out.replace(/\u0000CS(\d+)\u0000/g, (_m, idx: string) => codeSpans[Number(idx)] ?? '')
  return out
}

function splitTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '')
  return trimmed.split('|').map((cell) => cell.trim())
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim()
  if (!trimmed.includes('|')) return false
  const cells = splitTableRow(trimmed)
  return cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c))
}

export function renderMarkdown(source: string): string {
  if (!source) return ''

  const normalized = source.replace(/\r\n?/g, '\n')
  const codeBlocks: string[] = []

  // Extract fenced blocks before escaping or line splitting
  const withPlaceholders = normalized.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)(?:\n```|$)/g, (_m, _lang: string, body: string) => {
    const idx = codeBlocks.length
    codeBlocks.push(`<pre><code>${escapeHtml(body)}</code></pre>`)
    return `\n\u0000CB${idx}\u0000\n`
  })

  const lines = withPlaceholders.split('\n')
  const html: string[] = []
  let i = 0

  while (i < lines.length) {
    const rawLine = lines[i] ?? ''
    const trimmed = rawLine.trim()

    if (!trimmed) {
      i += 1
      continue
    }

    // Fenced code block placeholder
    const cbMatch = /^\u0000CB(\d+)\u0000$/.exec(trimmed)
    if (cbMatch) {
      html.push(codeBlocks[Number(cbMatch[1])] ?? '')
      i += 1
      continue
    }

    // Horizontal rule
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      html.push('<hr>')
      i += 1
      continue
    }

    // Headings (# to #### -> h3/h4 so drawer hierarchy stays clean)
    const hMatch = /^(#{1,4})\s+(.+)$/.exec(trimmed)
    if (hMatch) {
      const level = hMatch[1]!.length <= 2 ? 'h3' : 'h4'
      html.push(`<${level}>${renderInline(escapeHtml(hMatch[2]!.trim()))}</${level}>`)
      i += 1
      continue
    }

    // Table (header row + |---|---| separator + body rows)
    const nextLine = lines[i + 1]
    if (trimmed.includes('|') && nextLine !== undefined && isTableSeparator(nextLine)) {
      const headers = splitTableRow(trimmed)
      i += 2
      const rows: string[][] = []
      while (i < lines.length) {
        const rowLine = (lines[i] ?? '').trim()
        if (!rowLine || !rowLine.includes('|') || /^\u0000CB\d+\u0000$/.test(rowLine)) break
        rows.push(splitTableRow(rowLine))
        i += 1
      }
      const thead = `<thead><tr>${headers.map((h) => `<th>${renderInline(escapeHtml(h))}</th>`).join('')}</tr></thead>`
      const tbody = rows.length
        ? `<tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${renderInline(escapeHtml(c))}</td>`).join('')}</tr>`).join('')}</tbody>`
        : ''
      html.push(`<table>${thead}${tbody}</table>`)
      continue
    }

    // Blockquote
    if (trimmed.startsWith('>')) {
      const quoteLines: string[] = []
      while (i < lines.length) {
        const cur = (lines[i] ?? '').trim()
        if (!cur.startsWith('>')) break
        quoteLines.push(renderInline(escapeHtml(cur.replace(/^>\s?/, ''))))
        i += 1
      }
      html.push(`<blockquote>${quoteLines.join('<br>')}</blockquote>`)
      continue
    }

    // Unordered list
    if (/^[-*•]\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length) {
        const cur = (lines[i] ?? '').trim()
        const m = /^[-*•]\s+(.*)$/.exec(cur)
        if (!m) break
        items.push(`<li>${renderInline(escapeHtml(m[1]!))}</li>`)
        i += 1
      }
      html.push(`<ul>${items.join('')}</ul>`)
      continue
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length) {
        const cur = (lines[i] ?? '').trim()
        const m = /^\d+\.\s+(.*)$/.exec(cur)
        if (!m) break
        items.push(`<li>${renderInline(escapeHtml(m[1]!))}</li>`)
        i += 1
      }
      html.push(`<ol>${items.join('')}</ol>`)
      continue
    }

    // Paragraph (consume until blank line or next block construct)
    const paraLines: string[] = []
    while (i < lines.length) {
      const curRaw = lines[i] ?? ''
      const cur = curRaw.trim()
      if (!cur) break
      if (
        /^\u0000CB\d+\u0000$/.test(cur) ||
        /^#{1,4}\s+/.test(cur) ||
        /^(-{3,}|\*{3,}|_{3,})$/.test(cur) ||
        cur.startsWith('>') ||
        /^[-*•]\s+/.test(cur) ||
        /^\d+\.\s+/.test(cur) ||
        (cur.includes('|') && lines[i + 1] !== undefined && isTableSeparator(lines[i + 1]!))
      ) {
        break
      }
      paraLines.push(renderInline(escapeHtml(curRaw)))
      i += 1
    }
    html.push(`<p>${paraLines.join('<br>')}</p>`)
  }

  return html.join('')
}
