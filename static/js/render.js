// SPDX-License-Identifier: AGPL-3.0-only
import {$} from '@rpa/api';
import {state} from '@rpa/state';

export function esc(value) {
 return String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;')
  .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

export function textLen(value) {
 return [...String(value || '')].length;
}

export function estTokens(value) {
 return Math.ceil(textLen(value) / 2);
}

function safeHref(raw) {
 try {
  const url = new URL(String(raw).trim());
  return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
 } catch (error) {
  return null;
 }
}

function inlineMd(value) {
 const stash = [];
 const hold = html => `\uE000${stash.push(html) - 1}\uE001`;
 let text = String(value ?? '').replace(/[\uE000\uE001]/g, '');
 text = text.replace(/`([^`\n]+)`/g, (_, code) => hold(`<code>${esc(code)}</code>`));
 text = text.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\)\s]+)\)/gi, (all, label, href) => {
  const safe = safeHref(href);
  return safe ? hold(`<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`) : all;
 });
 text = text.replace(/<(https?:\/\/[^>\s]+)>/gi, (all, href) => {
  const safe = safeHref(href);
  return safe ? hold(`<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer">${esc(href)}</a>`) : all;
 });
 text = esc(text);
 text = text.replace(/~~([^~\n]+)~~/g, '<del>$1</del>');
 text = text.replace(/\*\*\*([^*\n]+)\*\*\*/g, '<strong><em>$1</em></strong>');
 text = text.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
 text = text.replace(/(^|[^\w*])\*([^*\n]+)\*(?![\w*])/g, '$1<em>$2</em>');
 return text.replace(/\uE000(\d+)\uE001/g, (_, index) => stash[Number(index)] || '');
}

export function md(value) {
 const lines = String(value ?? '').replace(/\r\n?/g, '\n').split('\n');
 let output = '';
 let inCode = false;
 let code = [];
 const flushCode = () => {
  output += `<pre><code>${esc(code.join('\n'))}</code></pre>`;
  code = [];
 };
 for (const line of lines) {
  if (/^\s*```/.test(line)) {
   if (inCode) {
    flushCode();
    inCode = false;
   } else {
    inCode = true;
   }
   continue;
  }
  if (inCode) {
   code.push(line);
   continue;
  }
  let match;
  if (!line.trim()) {
   output += '<div class="mdblank"></div>';
  } else if ((match = line.match(/^(#{1,6})\s+(.+)$/))) {
   output += `<div class="mdh mdh${match[1].length}">${inlineMd(match[2])}</div>`;
  } else if (/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
   output += '<hr>';
  } else if ((match = line.match(/^\s*>\s?(.*)$/))) {
   output += `<blockquote>${inlineMd(match[1])}</blockquote>`;
  } else if ((match = line.match(/^(\s*)[-+*]\s+(.+)$/))) {
   const padding = Math.min(match[1].replace(/\t/g, '    ').length, 12) * 12;
   output += `<div class="mdli" style="padding-left:${padding}px"><span class="mdmark">•</span><span>${inlineMd(match[2])}</span></div>`;
  } else if ((match = line.match(/^(\s*)(\d+)[.)]\s+(.+)$/))) {
   const padding = Math.min(match[1].replace(/\t/g, '    ').length, 12) * 12;
   output += `<div class="mdli" style="padding-left:${padding}px"><span class="mdmark">${match[2]}.</span><span>${inlineMd(match[3])}</span></div>`;
  } else {
   output += `<div class="mdline">${inlineMd(line)}</div>`;
  }
 }
 if (inCode) flushCode();
 return output;
}

function chModels(channelId) {
 const channel = state.config?.channels?.find(item => item.id === channelId);
 return (channel && channel.models) || [];
}

export function savedCardH() {
 return (((state.config && state.config.ui) || {}).card_height) || 540;
}

function cardH() {
 const preferred = savedCardH();
 if (window.innerWidth < 744) return preferred;
 const dock = document.querySelector('.broadcast-dock');
 const dockH = Math.max(dock ? dock.offsetHeight : 0, 62);
 const twoRowFit = Math.floor((window.innerHeight - dockH - 52) / 2);
 return Math.max(220, Math.min(preferred, twoRowFit));
}

export function applyGrid() {
 const grid = $('grid');
 if (!grid) return;
 const requested = Number((((state.config || {}).ui || {}).columns) || 0);
 const width = Math.max(grid.clientWidth || window.innerWidth || 360, 280);
 const style = getComputedStyle(grid);
 const available = Math.max(Math.min(width, 1920) - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight), 240);
 const autoMin = available >= 1280 ? 400 : 320;
 const autoFit = Math.max(1, Math.floor((available + 12) / (autoMin + 12)));
 const denseFit = Math.max(1, Math.floor((available + 12) / (300 + 12)));
 const itemCount = Math.max(1, state.sessions.length + 1);
 const columns = requested > 0 ? Math.min(requested, denseFit) : Math.min(autoFit, itemCount);
 grid.style.gridTemplateColumns = `repeat(${columns},minmax(0,1fr))`;
 const height = cardH();
 for (const element of grid.querySelectorAll('.card,#addcard')) {
  element.style.height = `${height}px`;
  if (element.classList.contains('card')) element.classList.toggle('compact-card', height < 360);
 }
}

function messageFootHtml(session, message, index) {
 const usage = message.meta && message.meta.usage;
 let footer = `<div class="mfoot"><button class="mcopy" title="复制原文" aria-label="复制这条消息" data-action="copy-message" data-session-id="${esc(session.id)}" data-message-index="${index}"><svg class="icon"><use href="#i-copy"/></svg></button><span style="flex:1"></span>`;
 if (message.role !== 'user') {
  const tokens = usage ? `${usage.in + usage.out + (usage.think || 0)} tok` : `~${estTokens(message.content)} tok`;
  const elapsed = message.meta && message.meta.ms != null ? ` · ${(message.meta.ms / 1000).toFixed(1)}s` : '';
  footer += `<button class="mmeta sec" title="点击查看明细" data-action="message-meta" data-session-id="${esc(session.id)}" data-message-index="${index}">${tokens}${elapsed}</button>`;
 }
 return `${footer}</div>`;
}

function messageHtml(session, message, index) {
 return `<div class="${message.role === 'user' ? 'u' : 'a'}"><div class="markdown">${md(message.content)}</div>${messageFootHtml(session, message, index)}</div>`;
}

function cardHtml(session, index) {
 const config = state.config || {channels: [], prompts: []};
 const models = [...new Set([session.model, ...chModels(session.channel)].filter(Boolean))];
 const channel = config.channels.find(item => item.id === session.channel);
 const title = [channel && (channel.name || channel.id), session.model].filter(Boolean).join(' · ') || '未配置模型';
 let html = `<div class="chead">
  <div class="card-identity"><span class="cid">#${esc(session.id)}</span><span class="card-title" title="${esc(title)}">${esc(title)}</span></div>
  <div class="card-actions" aria-label="会话 #${esc(session.id)} 工具">
   <button class="sec" title="撤销一轮" aria-label="撤销会话 #${esc(session.id)} 最近一轮" data-action="card-undo" data-session-id="${esc(session.id)}"><svg class="icon"><use href="#i-undo"/></svg></button>
   <button class="sec" title="清空历史" aria-label="清空会话 #${esc(session.id)} 历史" data-action="card-reset" data-session-id="${esc(session.id)}"><svg class="icon"><use href="#i-reset"/></svg></button>
   <button class="sec" title="生成参数" aria-label="设置会话 #${esc(session.id)} 参数" data-action="params-open" data-session-id="${esc(session.id)}"><svg class="icon"><use href="#i-sliders"/></svg></button>
   <button class="warn" title="删除会话" aria-label="删除会话 #${esc(session.id)}" data-action="card-delete" data-session-id="${esc(session.id)}"><svg class="icon"><use href="#i-trash"/></svg></button>
  </div>
  <div class="card-selectors">
   <select title="渠道" aria-label="会话 #${esc(session.id)} 渠道" data-action="card-set" data-index="${index}" data-key="channel">
    ${config.channels.some(item => item.id === session.channel) ? '' : `<option value="${esc(session.channel)}" selected>⚠ ${esc(session.channel)}（失效）</option>`}
    ${config.channels.map(item => `<option value="${esc(item.id)}" ${session.channel === item.id ? 'selected' : ''}>${esc(item.name || item.id)}</option>`).join('')}</select>
   <select title="模型" aria-label="会话 #${esc(session.id)} 模型" data-action="card-set" data-index="${index}" data-key="model">
    ${models.map(model => `<option value="${esc(model)}" ${session.model === model ? 'selected' : ''}>${esc(model)}</option>`).join('')}</select>
   <select title="提示词" aria-label="会话 #${esc(session.id)} 提示词" data-action="card-set" data-index="${index}" data-key="prompt">
    ${config.prompts.map(prompt => `<option value="${esc(prompt.id)}" ${session.prompt === prompt.id ? 'selected' : ''}>${esc(prompt.name || prompt.id)}</option>`).join('')}</select>
  </div>
 </div><div class="hist" id="h_${esc(session.id)}" aria-label="会话 #${esc(session.id)} 消息记录">`;
 session.messages.forEach((message, messageIndex) => {
  html += messageHtml(session, message, messageIndex);
 });
 if (!session.messages.length && !session.err) html += '<div class="empty-history"><svg class="icon"><use href="#i-bubble"/></svg><b>等待第一条消息</b><span>独立输入，或使用页面底部群发与全部模型同时开始。</span></div>';
 if (session.err) html += `<div class="a err">${esc(session.err)}</div>`;
 html += `</div><div class="row"><textarea id="in_${esc(session.id)}" rows="1" aria-label="会话 #${esc(session.id)} 输入" placeholder="输入消息…" data-action="composer-input" data-session-id="${esc(session.id)}"></textarea><button id="send_${esc(session.id)}" class="send-button" title="发送（⌘↵）" aria-label="发送到会话 #${esc(session.id)}" data-action="send-or-stop" data-session-id="${esc(session.id)}"><svg class="icon"><use href="#i-send"/></svg></button></div>`;
 return html;
}

export function createCardElement(session, index, draft = '') {
 const card = document.createElement('article');
 card.className = 'card';
 card.id = `c_${session.id}`;
 card.style.height = `${cardH()}px`;
 card.setAttribute('aria-label', `会话 #${session.id}`);
 card.innerHTML = cardHtml(session, index);
 const input = card.querySelector('.row textarea');
 if (draft && input) input.value = draft;
 const history = card.querySelector('.hist');
 history.scrollTop = history.scrollHeight;
 return card;
}

function createAddCard() {
 const add = document.createElement('div');
 add.id = 'addcard';
 add.style.height = `${cardH()}px`;
 add.tabIndex = 0;
 add.dataset.action = 'add-card';
 add.setAttribute('role', 'button');
 add.setAttribute('aria-label', '添加会话');
 add.innerHTML = '<span class="add-icon"><svg class="icon"><use href="#i-plus"/></svg></span><span class="add-title">添加会话</span><span class="add-subtitle">创建一个独立模型对话</span>';
 return add;
}

export function updateSessionCount() {
 const count = $('sessionCount');
 if (count) count.textContent = `${state.sessions.length} 个会话`;
}

export function render() {
 const scrollY = window.scrollY;
 const drafts = {};
 for (const session of state.sessions) {
  const input = $(`in_${session.id}`);
  if (input) drafts[session.id] = input.value;
 }
 const grid = $('grid');
 grid.innerHTML = '';
 state.sessions.forEach((session, index) => grid.appendChild(createCardElement(session, index, drafts[session.id] || '')));
 grid.appendChild(createAddCard());
 updateSessionCount();
 applyGrid();
 window.scrollTo(0, scrollY);
}

export function renderCard(index) {
 const session = state.sessions[index];
 const card = session && $(`c_${session.id}`);
 if (!card) return;
 const draft = $(`in_${session.id}`)?.value || '';
 card.innerHTML = cardHtml(session, index);
 if (draft) $(`in_${session.id}`).value = draft;
 const history = card.querySelector('.hist');
 history.scrollTop = history.scrollHeight;
 card.classList.toggle('compact-card', cardH() < 360);
}

export function fitComposer(element) {
 element.style.height = 'auto';
 element.style.height = `${Math.min(element.scrollHeight, 96)}px`;
}

export function drawProfileSelector() {
 const element = $('profSel');
 if (!element || !state.profiles) return;
 element.innerHTML = state.profiles.list.map(name => `<option ${name === state.profiles.current ? 'selected' : ''}>${esc(name)}</option>`).join('');
}
