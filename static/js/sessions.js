// SPDX-License-Identifier: AGPL-3.0-only
import {$, post} from '@rpa/api';
import {state, flushDeferredRefresh, refresh} from '@rpa/state';
import {createCardElement, estTokens, fitComposer, md, renderCard, textLen, updateSessionCount, applyGrid} from '@rpa/render';

function channelModels(channelId) {
 return state.config?.channels?.find(channel => channel.id === channelId)?.models || [];
}

async function cardSet(index, key, value) {
 if (!state.config?.sessions?.[index] || !state.sessions[index]) return;
 state.config.sessions[index][key] = value;
 state.sessions[index][key] = value;
 if (key === 'channel') {
  const models = channelModels(value);
  if (models.length) {
   state.config.sessions[index].model = models[0];
   state.sessions[index].model = models[0];
  }
 }
 await post('/api/config', state.config);
 renderCard(index);
}

function nextId() {
 let max = 0;
 for (const session of state.config?.sessions || []) {
  const number = parseInt(session.id, 10);
  if (!Number.isNaN(number) && number > max) max = number;
 }
 return String(max + 1);
}

async function addCard() {
 if (state.addCardPending) return;
 const channel = state.config?.channels?.[0];
 if (!channel) {
  alert('先在设置里添加渠道');
  return;
 }
 const session = {
  id: nextId(),
  channel: channel.id,
  model: (channel.models || [])[0] || '',
  prompt: (state.config.prompts[0] || {}).id || '',
  params: {temperature: 0.8, max_tokens: 2000, stream: true},
 };
 state.addCardPending = true;
 state.config.sessions.push(session);
 const add = $('addcard');
 add?.classList.add('busy');
 add?.setAttribute('aria-busy', 'true');
 try {
  const response = await post('/api/config', state.config);
  if (response && response.ok === false) throw new Error(response.error || '保存失败');
  const live = {...session, params: {...session.params}, messages: [], err: null};
  state.sessions.push(live);
  const card = createCardElement(live, state.sessions.length - 1);
  const holder = $('addcard');
  if (holder) holder.before(card);
  else $('grid').appendChild(card);
  updateSessionCount();
  applyGrid();
 } catch (error) {
  state.config.sessions = state.config.sessions.filter(item => item.id !== session.id);
  alert(`添加会话失败: ${error}`);
 } finally {
  state.addCardPending = false;
  const current = $('addcard');
  current?.classList.remove('busy');
  current?.removeAttribute('aria-busy');
 }
}

async function delCard(id) {
 if (!confirm(`确认删除卡片 #${id}?(对话历史文件保留在 state/ 下)`)) return;
 state.config.sessions = state.config.sessions.filter(session => session.id !== id);
 await post('/api/config', state.config);
 refresh();
}

function openParams(id) {
 const card = $(`c_${id}`);
 if (!card) return;
 const old = card.querySelector('.pop');
 if (old) {
  old.remove();
  return;
 }
 const session = state.config.sessions.find(item => item.id === id);
 const params = session.params || {};
 const panel = document.createElement('div');
 panel.className = 'pop';
 panel.innerHTML = `<h4>参数 <span class="hint">#${id}</span></h4>
  <div class="mrow"><span>temperature</span><input id="pp_temp_${id}" type="number" step="0.1" value="${params.temperature ?? ''}"></div>
  <div class="mrow"><span>max_tokens</span><input id="pp_max_${id}" type="number" step="100" value="${params.max_tokens ?? ''}"></div>
  <div class="mrow"><span>流式输出</span><select id="pp_stream_${id}">
   <option value="on" ${params.stream !== false ? 'selected' : ''}>开启(默认)</option>
   <option value="off" ${params.stream === false ? 'selected' : ''}>关闭</option></select></div>
  <div class="mrow"><span>思维预算</span><select id="pp_think_${id}" data-action="params-thinking" data-session-id="${id}">
   ${[['', '不设置(跟随默认)'], ['off', '关闭思考'], ['low', '低(≈2k)'], ['medium', '中(≈8k)'], ['high', '高(≈16k)'], ['custom', '自定义 tokens']].map(([value, label]) => `<option value="${value}" ${(params.thinking_mode || '') === value ? 'selected' : ''}>${label}</option>`).join('')}</select></div>
  <div class="mrow" id="pp_tbr_${id}" style="display:${params.thinking_mode === 'custom' ? 'flex' : 'none'}">
   <span>预算 tokens</span><input id="pp_tb_${id}" type="number" step="1024" value="${params.thinking_budget || 4096}"></div>
  <div class="pop-actions">
   <button class="sec" data-action="params-close">取消</button>
   <button data-action="params-save" data-session-id="${id}">保存</button></div>`;
 card.appendChild(panel);
}

async function saveParams(id) {
 const session = state.config.sessions.find(item => item.id === id);
 if (!session) return;
 session.params = session.params || {};
 const value = key => $(`pp_${key}_${id}`).value;
 if (value('temp') !== '') session.params.temperature = parseFloat(value('temp'));
 else delete session.params.temperature;
 if (value('max') !== '') session.params.max_tokens = parseInt(value('max'), 10);
 else delete session.params.max_tokens;
 session.params.stream = value('stream') !== 'off';
 const thinkingMode = value('think');
 if (thinkingMode) session.params.thinking_mode = thinkingMode;
 else delete session.params.thinking_mode;
 if (thinkingMode === 'custom') session.params.thinking_budget = parseInt(value('tb'), 10) || 4096;
 else delete session.params.thinking_budget;
 delete session.params.context_1m;
 await post('/api/config', state.config);
 $(`c_${id}`)?.querySelector('.pop')?.remove();
}

function setThinkingBudgetVisibility(id, value) {
 const row = $(`pp_tbr_${id}`);
 if (row) row.style.display = value === 'custom' ? 'flex' : 'none';
}

function setSendButtonState(id, sending) {
 const button = $(`send_${id}`);
 if (!button) return;
 button.dataset.sending = String(sending);
 button.title = sending ? '停止生成' : '发送（⌘↵）';
 button.setAttribute('aria-label', sending ? `停止会话 #${id} 生成` : `发送到会话 #${id}`);
 button.querySelector('use')?.setAttribute('href', sending ? '#i-stop' : '#i-send');
}

function stopSend(id) {
 state.activeSends.get(id)?.abort();
}

function sendOrStop(id) {
 if (state.activeSends.has(id)) stopSend(id);
 else send(id);
}

async function send(id, text) {
 const textarea = $(`in_${id}`);
 const content = (text !== undefined ? text : (textarea?.value || '')).trim();
 if (!content || state.activeSends.has(id)) return;
 const controller = new AbortController();
 state.activeSends.set(id, controller);
 setSendButtonState(id, true);
 const card = $(`c_${id}`);
 card?.classList.add('busy');
 card?.setAttribute('aria-busy', 'true');
 const history = $(`h_${id}`);
 const userMessage = document.createElement('div');
 userMessage.className = 'u';
 userMessage.innerHTML = `<div class="markdown">${md(content)}</div>`;
 history.appendChild(userMessage);
 const assistantMessage = document.createElement('div');
 assistantMessage.className = 'a live';
 assistantMessage.setAttribute('aria-live', 'polite');
 const liveBody = document.createElement('div');
 liveBody.className = 'markdown';
 assistantMessage.appendChild(liveBody);
 history.appendChild(assistantMessage);
 history.scrollTop = history.scrollHeight;
 if (text === undefined && textarea) {
  textarea.value = '';
  fitComposer(textarea);
 }
 let retries = [];
 let fatal = null;
 let stopped = false;
 let doneOk = false;
 let doneMessage = null;
 let response = null;
 let liveText = '';
 let paintQueued = false;
 const paint = () => {
  paintQueued = false;
  if (!assistantMessage.isConnected) return;
  liveBody.innerHTML = md(liveText);
  history.scrollTop = history.scrollHeight;
 };
 const queuePaint = () => {
  if (paintQueued) return;
  paintQueued = true;
  requestAnimationFrame(paint);
 };
 try {
  response = await fetch('/api/send', {
   method: 'POST',
   headers: {'Content-Type': 'application/json'},
   body: JSON.stringify({id, text: content}),
   signal: controller.signal,
  });
  if (!response.body) throw new Error('响应正文不可读取');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  while (true) {
   const {done, value} = await reader.read();
   if (done) break;
   buffer += decoder.decode(value, {stream: true});
   let boundary;
   while ((boundary = buffer.indexOf('\n\n')) >= 0) {
    const line = buffer.slice(0, boundary).trim();
    buffer = buffer.slice(boundary + 2);
    if (!line.startsWith('data:')) continue;
    const data = JSON.parse(line.slice(5));
    if (data.t === 'd') {
     liveText += data.text;
     queuePaint();
    } else if (data.t === 'retry') {
     retries.push(`重试${data.n}: ${data.error}`);
     liveText += `\n[重试${data.n}: ${data.error}]\n`;
     queuePaint();
    } else if (data.t === 'e') {
     fatal = data.error;
    } else if (data.t === 'done') {
     doneOk = true;
     doneMessage = data.message || null;
    }
   }
   if (doneOk || fatal) break;
  }
 } catch (error) {
  if (error.name === 'AbortError') stopped = true;
  else fatal = `连接中断: ${error}`;
 }
 paint();
 state.activeSends.delete(id);
 setSendButtonState(id, false);
 card?.classList.remove('busy');
 card?.removeAttribute('aria-busy');
 assistantMessage.classList.remove('live');
 if (stopped) {
  assistantMessage.classList.add('stopped');
  liveText += liveText ? '\n\n[已停止生成]' : '[已停止生成]';
  paint();
  if (!state.activeSends.size) state.deferredRefresh = false;
  return;
 }
 if (!doneOk && !fatal) fatal = `服务端无有效响应(HTTP ${response ? response.status : '?'})，详见 logs/ 下日志`;
 const index = state.sessions.findIndex(session => session.id === id);
 if (doneOk && doneMessage && index >= 0) {
  state.sessions[index].messages = [...(state.sessions[index].messages || []), {role: 'user', content}, doneMessage];
  state.sessions[index].err = null;
  renderCard(index);
  flushDeferredRefresh();
  return;
 }
 try {
  const sessions = await fetch('/api/sessions').then(result => result.json());
  if (index >= 0) {
   state.sessions[index] = sessions.find(session => session.id === id) || state.sessions[index];
   const retryDetails = retries.length ? '\n' + retries.join('\n') : '';
   state.sessions[index].err = fatal ? '[失败] ' + fatal + retryDetails : null;
   renderCard(index);
  }
 } catch (error) {
  if (index >= 0) state.sessions[index].err = '[失败] ' + (fatal || '无法刷新会话') + '; ' + String(error);
  assistantMessage.classList.add('err');
  liveText += '\n[' + (fatal || '无法刷新会话') + ']';
  paint();
 }
 flushDeferredRefresh();
}

function broadcast() {
 const textarea = $('bc');
 const text = textarea.value.trim();
 if (!text) return;
 for (const session of state.sessions) send(session.id, text);
 textarea.value = '';
 fitComposer(textarea);
}

async function undo(id) {
 await post('/api/undo', {id});
 const sessions = await fetch('/api/sessions').then(response => response.json());
 const index = state.sessions.findIndex(session => session.id === id);
 if (index >= 0) {
  state.sessions[index] = sessions.find(session => session.id === id) || state.sessions[index];
  renderCard(index);
 }
}

async function resetSession(id) {
 if (!confirm(`清空 #${id} 的对话?`)) return;
 await post('/api/reset', {id});
 const index = state.sessions.findIndex(session => session.id === id);
 if (index >= 0) {
  state.sessions[index].messages = [];
  state.sessions[index].err = null;
  renderCard(index);
 }
}

async function undoAll() {
 if (!confirm('对所有卡片撤回最近一轮?')) return;
 await Promise.all(state.sessions.map(session => post('/api/undo', {id: session.id})));
 refresh();
}

async function resetAll() {
 if (!confirm('清空所有卡片的对话历史?')) return;
 await Promise.all(state.sessions.map(session => post('/api/reset', {id: session.id})));
 refresh();
}

function doExport() {
 const date = new Date();
 const part = value => String(value).padStart(2, '0');
 const stamp = `${date.getFullYear()}${part(date.getMonth() + 1)}${part(date.getDate())}-${part(date.getHours())}${part(date.getMinutes())}${part(date.getSeconds())}`;
 const link = document.createElement('a');
 link.href = `/api/export?ts=${stamp}`;
 document.body.appendChild(link);
 link.click();
 link.remove();
}

async function copyMsg(id, index, button) {
 const session = state.sessions.find(item => item.id === id);
 if (!session?.messages[index]) return;
 try {
  await navigator.clipboard.writeText(session.messages[index].content);
 } catch (error) {
  const textarea = document.createElement('textarea');
  textarea.value = session.messages[index].content;
  document.body.appendChild(textarea);
  textarea.select();
  document.execCommand('copy');
  textarea.remove();
 }
 const original = button.innerHTML;
 button.textContent = '✓';
 setTimeout(() => { button.innerHTML = original; }, 800);
}

function metaPop(id, index, source) {
 const card = $(`c_${id}`);
 const old = card?.querySelector('.mpop');
 if (old) {
  old.remove();
  return;
 }
 const session = state.sessions.find(item => item.id === id);
 const message = session?.messages[index];
 if (!card || !message) return;
 const meta = message.meta || {};
 const usage = meta.usage;
 const lines = [];
 if (usage) {
  lines.push(`输入 tokens: ${usage.in}`, `输出 tokens: ${usage.out}`);
  if (usage.think) lines.push(`思考 tokens: ${usage.think}`);
  if (usage.cache_creation != null || usage.cache_read != null) {
   lines.push(`缓存创建 tokens: ${usage.cache_creation || 0}`, `缓存命中 tokens: ${usage.cache_read || 0}`, `缓存命中率: ${usage.in ? ((usage.cache_read || 0) * 100 / usage.in).toFixed(1) : '0.0'}%`);
  }
  lines.push(`合计: ${usage.in + usage.out + (usage.think || 0)}`);
 } else {
  lines.push(`输出估算: ~${estTokens(message.content)} tok(按字符数/2)`);
 }
 if (meta.ms != null) lines.push(`总耗时: ${(meta.ms / 1000).toFixed(2)}s`);
 if (meta.first_ms != null) lines.push(`首字延迟: ${(meta.first_ms / 1000).toFixed(2)}s`);
 lines.push(`正文字符: ${textLen(message.content)}`);
 const popover = document.createElement('div');
 popover.className = 'mpop';
 popover.textContent = lines.join('\n');
 popover.title = '点击关闭';
 const rect = source.getBoundingClientRect();
 const cardRect = card.getBoundingClientRect();
 popover.style.top = `${Math.min(Math.max(34, rect.top - cardRect.top - 10), card.clientHeight - 140)}px`;
 card.appendChild(popover);
 popover.addEventListener('click', () => popover.remove(), {once: true});
}

export function bindSessionEvents() {
 const grid = $('grid');
 grid.addEventListener('click', event => {
  const control = event.target.closest('[data-action]');
  if (!control) return;
  const {action, sessionId, messageIndex} = control.dataset;
  if (action === 'add-card') addCard();
  if (action === 'card-undo') undo(sessionId);
  if (action === 'card-reset') resetSession(sessionId);
  if (action === 'card-delete') delCard(sessionId);
  if (action === 'params-open') openParams(sessionId);
  if (action === 'params-close') control.closest('.pop')?.remove();
  if (action === 'params-save') saveParams(sessionId);
  if (action === 'send-or-stop') sendOrStop(sessionId);
  if (action === 'copy-message') copyMsg(sessionId, Number(messageIndex), control);
  if (action === 'message-meta') metaPop(sessionId, Number(messageIndex), control);
 });
 grid.addEventListener('change', event => {
  const control = event.target.closest('[data-action]');
  if (!control) return;
  if (control.dataset.action === 'card-set') cardSet(Number(control.dataset.index), control.dataset.key, control.value);
  if (control.dataset.action === 'params-thinking') setThinkingBudgetVisibility(control.dataset.sessionId, control.value);
 });
 grid.addEventListener('input', event => {
  if (event.target.dataset.action === 'composer-input') fitComposer(event.target);
 });
 grid.addEventListener('keydown', event => {
  if (event.target.dataset.action === 'composer-input' && event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
   event.preventDefault();
   sendOrStop(event.target.dataset.sessionId);
  }
  const add = event.target.closest('#addcard[data-action="add-card"]');
  if (add && (event.key === 'Enter' || event.key === ' ')) {
   event.preventDefault();
   addCard();
  }
 });
 document.addEventListener('click', event => {
  const control = event.target.closest('[data-action]');
  if (!control) return;
  if (control.dataset.action === 'undo-all') undoAll();
  if (control.dataset.action === 'reset-all') resetAll();
  if (control.dataset.action === 'export-sessions') doExport();
  if (control.dataset.action === 'broadcast') broadcast();
 });
 const broadcastInput = $('bc');
 broadcastInput.addEventListener('input', () => fitComposer(broadcastInput));
 broadcastInput.addEventListener('keydown', event => {
  if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
   event.preventDefault();
   broadcast();
  }
 });
}
