// SPDX-License-Identifier: AGPL-3.0-only

export function escapeHtml(value: unknown): string {
  return String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;')
}

export function textLength(value: unknown): number {
  return [...String(value || '')].length
}

export function estimateTokens(value: unknown): number {
  return Math.ceil(textLength(value) / 2)
}

function safeHref(raw: string): string | null {
  try {
    const url = new URL(raw.trim())
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null
  } catch {
    return null
  }
}

function inlineMarkdown(value: unknown): string {
  const stash: string[] = []
  const hold = (html: string) => `\uE000${stash.push(html) - 1}\uE001`
  let text = String(value ?? '').replace(/[\uE000\uE001]/g, '')
  text = text.replace(/`([^`\n]+)`/g, (_, code: string) => hold(`<code>${escapeHtml(code)}</code>`))
  text = text.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\)\s]+)\)/gi, (all: string, label: string, href: string) => {
    const safe = safeHref(href)
    return safe ? hold(`<a href="${escapeHtml(safe)}" target="_blank" rel="noopener noreferrer">${escapeHtml(label)}</a>`) : all
  })
  text = text.replace(/<(https?:\/\/[^>\s]+)>/gi, (all: string, href: string) => {
    const safe = safeHref(href)
    return safe ? hold(`<a href="${escapeHtml(safe)}" target="_blank" rel="noopener noreferrer">${escapeHtml(href)}</a>`) : all
  })
  text = escapeHtml(text)
  text = text.replace(/~~([^~\n]+)~~/g, '<del>$1</del>')
  text = text.replace(/\*\*\*([^*\n]+)\*\*\*/g, '<strong><em>$1</em></strong>')
  text = text.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
  text = text.replace(/(^|[^\w*])\*([^*\n]+)\*(?![\w*])/g, '$1<em>$2</em>')
  return text.replace(/\uE000(\d+)\uE001/g, (_, index: string) => stash[Number(index)] || '')
}

export function markdown(value: unknown): string {
  const lines = String(value ?? '').replace(/\r\n?/g, '\n').split('\n')
  let output = ''
  let inCode = false
  let code: string[] = []
  const flushCode = () => {
    output += `<pre><code>${escapeHtml(code.join('\n'))}</code></pre>`
    code = []
  }
  for (const line of lines) {
    if (/^\s*```/.test(line)) {
      if (inCode) flushCode()
      inCode = !inCode
      continue
    }
    if (inCode) {
      code.push(line)
      continue
    }
    let match: RegExpMatchArray | null
    if (!line.trim()) output += '<div class="mdblank"></div>'
    else if ((match = line.match(/^(#{1,6})\s+(.+)$/))) output += `<div class="mdh mdh${match[1].length}">${inlineMarkdown(match[2])}</div>`
    else if (/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)) output += '<hr>'
    else if ((match = line.match(/^\s*>\s?(.*)$/))) output += `<blockquote>${inlineMarkdown(match[1])}</blockquote>`
    else if ((match = line.match(/^(\s*)[-+*]\s+(.+)$/))) {
      const padding = Math.min(match[1].replace(/\t/g, '    ').length, 12) * 12
      output += `<div class="mdli" style="padding-left:${padding}px"><span class="mdmark">•</span><span>${inlineMarkdown(match[2])}</span></div>`
    } else if ((match = line.match(/^(\s*)(\d+)[.)]\s+(.+)$/))) {
      const padding = Math.min(match[1].replace(/\t/g, '    ').length, 12) * 12
      output += `<div class="mdli" style="padding-left:${padding}px"><span class="mdmark">${match[2]}.</span><span>${inlineMarkdown(match[3])}</span></div>`
    } else output += `<div class="mdline">${inlineMarkdown(line)}</div>`
  }
  if (inCode) flushCode()
  return output
}
