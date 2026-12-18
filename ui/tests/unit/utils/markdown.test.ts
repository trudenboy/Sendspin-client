import { describe, expect, it } from 'vitest'
import { renderMarkdown } from '@/utils/markdown'

describe('renderMarkdown', () => {
  it('renders headings, emphasis, inline code, lists, tables, and blockquotes', () => {
    const md = [
      '## Status Summary',
      '',
      'Speaker is **connected** with *SBC* codec and ~~old~~ `delay=125ms`.',
      '',
      '- Check RSSI',
      '- Verify sink',
      '',
      '1. Restart player',
      '2. Re-test stream',
      '',
      '| Field | Value |',
      '|---|---|',
      '| State | `playing` |',
      '',
      '> Safe step first',
    ].join('\n')

    const out = renderMarkdown(md)
    expect(out).toContain('<h3>Status Summary</h3>')
    expect(out).toContain('<strong>connected</strong>')
    expect(out).toContain('<em>SBC</em>')
    expect(out).toContain('<del>old</del>')
    expect(out).toContain('<code>delay=125ms</code>')
    expect(out).toContain('<ul><li>Check RSSI</li><li>Verify sink</li></ul>')
    expect(out).toContain('<ol><li>Restart player</li><li>Re-test stream</li></ol>')
    expect(out).toContain('<table><thead><tr><th>Field</th><th>Value</th></tr></thead><tbody><tr><td>State</td><td><code>playing</code></td></tr></tbody></table>')
    expect(out).toContain('<blockquote>Safe step first</blockquote>')
  })

  it('keeps fenced code blocks escaped and untouched by inline rules', () => {
    const md = '```json\n{"a": "**not bold**", "tag": "<script>"}\n```'
    const out = renderMarkdown(md)
    expect(out).toContain('<pre><code>{&quot;a&quot;: &quot;**not bold**&quot;, &quot;tag&quot;: &quot;&lt;script&gt;&quot;}</code></pre>')
    expect(out).not.toContain('<strong>')
    expect(out).not.toContain('<script>')
  })

  it('escapes raw HTML and rejects unsafe link schemes', () => {
    const md = '<img src=x onerror="alert(1)"> [bad](javascript:alert(1)) [ok](https://example.com/docs)'
    const out = renderMarkdown(md)
    expect(out).not.toContain('<img')
    expect(out).toContain('&lt;img src=x onerror=&quot;alert(1)&quot;&gt;')
    expect(out).not.toContain('href="javascript:')
    expect(out).toContain('<a href="https://example.com/docs" target="_blank" rel="noopener noreferrer">ok</a>')
  })
})
