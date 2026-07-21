// SPDX-License-Identifier: AGPL-3.0-only
import {$, post} from '@rpa/api';
import {state, refresh} from '@rpa/state';
import {applyGrid, drawProfileSelector, esc, savedCardH} from '@rpa/render';
import {clearUsageDates, loadAbout, loadUsage, resetUsage} from '@rpa/about';

async function profAct(action, name, extra) {
 if (!name) {
  alert('先输入/选择方案名');
  return;
 }
 const response = await post('/api/profiles', {action, name, ...(extra || {})});
 if (!response || response.ok === false) {
  alert('失败: ' + (response?.error || '未知错误'));
  drawProfileSelector();
  return;
 }
 await refresh();
 if ($('settings').style.display === 'block') openSettings();
}

function profName(name) {
 return name.replace(/[\\/:*?"<>|\s]+/g, '_');
}

async function exportProf() {
 const name = $('pm_sel').value;
 if (!name) return;
 if (state.profiles && name === state.profiles.current) await post('/api/profiles', {action: 'save', name});
 const response = await fetch('/api/file?path=' + encodeURIComponent('configs/' + name + '.json')).then(result => result.json());
 if (!response.ok || !response.content) {
  alert('导出失败: ' + (response.error || '快照为空'));
  return;
 }
 const link = document.createElement('a');
 link.href = URL.createObjectURL(new Blob([response.content], {type: 'application/json'}));
 link.download = name + '.rparena.json';
 link.click();
 URL.revokeObjectURL(link.href);
}

function importProf() {
 const input = document.createElement('input');
 input.type = 'file';
 input.accept = '.json,application/json';
 input.addEventListener('change', async () => {
  const file = input.files[0];
  if (!file) return;
  let data;
  try {
   data = JSON.parse(await file.text());
  } catch (error) {
   alert('JSON 解析失败: ' + error);
   return;
  }
  if (!data.channels && !data.prompts && !data.sessions) {
   alert('不是 RP Arena 配置方案文件');
   return;
  }
  let name = prompt('导入为方案名:', data.profile || file.name.replace(/\.rparena\.json$|\.json$/i, ''));
  if (!name) return;
  name = profName(name);
  if (state.profiles && name === state.profiles.current) {
   alert('不能覆盖当前使用中的方案,请换个名字');
   return;
  }
  if (state.profiles && state.profiles.list.includes(name) && !confirm('方案 ' + name + ' 已存在,覆盖其配置?')) return;
  data.profile = name;
  const response = await post('/api/file', {path: 'configs/' + name + '.json', content: JSON.stringify(data, null, 1)});
  if (!response.ok) {
   alert('写入失败: ' + response.error);
   return;
  }
  await refresh();
  if ($('settings').style.display === 'block') openSettings();
  alert('已导入方案 ' + name + ',从下拉框切换使用');
 });
 input.click();
}

async function renameProf() {
 const old = $('pm_sel').value;
 const name = $('pm_name').value.trim();
 if (!name) {
  alert('在「新方案名」里输入新名称');
  return;
 }
 await profAct('rename', profName(name), {old});
}

let settingsReturnFocus = null;
let fileReturnFocus = null;

export async function openSettings() {
 const dialog = $('settings');
 const wasOpen = dialog.style.display === 'block';
 if (!wasOpen) settingsReturnFocus = document.activeElement;
 const [config, profiles] = await Promise.all([
  fetch('/api/config').then(response => response.json()),
  fetch('/api/profiles').then(response => response.json()),
 ]);
 state.config = config;
 state.profiles = profiles;
 drawProfileSelector();
 $('pm_sel').innerHTML = state.profiles.list.map(name => `<option value="${esc(name)}" ${name === state.profiles.current ? 'selected' : ''}>${esc(name)}${name === state.profiles.current ? '(当前)' : ''}</option>`).join('');
 $('ge_cols').value = String(((state.config.ui || {}).columns) || 0);
 $('ge_h').value = savedCardH();
 $('ge_log').value = state.config.log_level || 'INFO';
 drawCh();
 drawPr();
 dialog.style.display = 'block';
 tab(document.querySelector('.tab.on')?.dataset.tab || 'ge');
 if (!wasOpen) requestAnimationFrame(() => document.querySelector('.tab.on')?.focus());
}

export function closeSettings() {
 $('settings').style.display = 'none';
 refresh();
 const target = settingsReturnFocus;
 settingsReturnFocus = null;
 requestAnimationFrame(() => {
  if (target?.isConnected) target.focus();
 });
}

export function tab(name, moveFocus = false) {
 for (const control of document.querySelectorAll('.tab')) {
  const selected = control.dataset.tab === name;
  control.classList.toggle('on', selected);
  control.setAttribute('aria-selected', String(selected));
  control.tabIndex = selected ? 0 : -1;
  if (selected && moveFocus) control.focus();
 }
 for (const section of ['ge', 'ch', 'pr', 'us', 'ab']) $('t_' + section).hidden = section !== name;
 if (name === 'us') loadUsage();
 if (name === 'ab') loadAbout();
}

export function activeDialog() {
 if ($('feditor').style.display === 'block') return $('feditor');
 if ($('settings').style.display === 'block') return $('settings');
 return null;
}

function dialogFocusables(dialog) {
 return [...dialog.querySelectorAll('button,[href],input,select,textarea,[tabindex]:not([tabindex="-1"])')]
  .filter(element => !element.disabled && !element.hidden && element.offsetParent !== null);
}

export function trapDialogFocus(event, dialog) {
 const items = dialogFocusables(dialog);
 if (!items.length) return;
 const first = items[0];
 const last = items[items.length - 1];
 if (event.shiftKey && document.activeElement === first) {
  event.preventDefault();
  last.focus();
 } else if (!event.shiftKey && document.activeElement === last) {
  event.preventDefault();
  first.focus();
 }
}

let channelOpen = {};

function drawCh() {
 const box = $('chBox');
 box.innerHTML = '';
 state.config.channels.forEach((channel, index) => {
  const card = document.createElement('div');
  card.className = 'chbox';
  const open = !!channelOpen[channel.id];
  const models = (channel.models || []).map((model, modelIndex) => `
    <div class="mitem"><span>${esc(model)}</span><span class="st" id="mst_${index}_${modelIndex}"></span>
     ${channel.type === 'anthropic' ? (model.includes('[1m]')
      ? '<label class="fx hint" title="模型名自带[1m],恒开"><input type="checkbox" checked disabled> 1m</label>'
      : `<label class="fx" title="为该模型附带 1M 上下文 beta 头"><input type="checkbox" data-action="channel-ctx1m" data-model-index="${modelIndex}" ${(channel.ctx1m || {})[model] ? 'checked' : ''}> 1m</label>`) : ''}
     <button class="sec fx" data-action="channel-model-test" data-model-index="${modelIndex}">测试</button>
     <button class="warn fx" data-action="channel-model-remove" data-model-index="${modelIndex}">删</button></div>`).join('');
  card.innerHTML = `<div class="frow" data-role="channel-head">
   <b>${open ? '▾' : '▸'} ${esc(channel.id)}</b>
   <span class="hint">${esc(channel.name || '')} · ${esc(channel.type || 'openai')} · ${(channel.models || []).length} 个模型</span>
   <span class="head-spacer"></span>
   <button class="warn fx" data-action="channel-remove">删除渠道</button></div>
   ${open ? `<div class="frow">
     <span class="lab">id</span><input class="compact-input" value="${esc(channel.id)}" data-action="channel-id">
     <span class="lab">名称</span><input class="compact-input" value="${esc(channel.name || '')}" data-action="channel-name">
     <span class="lab">type</span><select class="fx" data-action="channel-type">
      ${['openai', 'anthropic', 'gemini'].map(type => `<option ${channel.type === type ? 'selected' : ''}>${type}</option>`).join('')}</select>
     ${channel.type === 'anthropic' ? `<label class="fx"><input type="checkbox" data-action="channel-disguise" ${channel.cc_disguise !== false ? 'checked' : ''}> 伪装Claude Code</label>` : ''}</div>
    <div class="frow"><span class="lab base-label">base_url</span><input value="${esc(channel.base_url || '')}" data-action="channel-base-url"></div>
    <div class="frow"><span class="lab base-label">api_key</span><input type="password" value="${esc(channel.api_key || '')}" data-action="channel-api-key"></div>
    <div class="lab">模型列表</div>
    <div class="mlist">${models || '<div class="mitem hint">(空)</div>'}</div>
    <div class="frow"><input data-role="add-model" placeholder="模型名,手动添加">
     <button class="sec fx" data-action="channel-model-add">添加</button>
     <button class="sec fx" data-action="channel-model-fetch">从上游获取</button></div>` : ''}`;
  bindChannelCard(card, channel, index);
  box.appendChild(card);
 });
}

function bindChannelCard(card, channel, index) {
 const header = card.querySelector('[data-role="channel-head"]');
 header.addEventListener('click', event => {
  if (event.target.closest('[data-action]')) return;
  channelOpen[channel.id] = !channelOpen[channel.id];
  drawCh();
 });
 card.addEventListener('click', event => {
  const control = event.target.closest('[data-action]');
  if (!control) return;
  const action = control.dataset.action;
  const modelIndex = Number(control.dataset.modelIndex);
  if (action === 'channel-remove') {
   if (confirm('删除渠道 ' + channel.id + '?')) {
    state.config.channels.splice(index, 1);
    drawCh();
   }
  }
  if (action === 'channel-model-remove') {
   channel.models.splice(modelIndex, 1);
   drawCh();
  }
  if (action === 'channel-model-test') testModel(index, modelIndex);
  if (action === 'channel-model-add') {
   const input = card.querySelector('[data-role="add-model"]');
   const value = input.value.trim();
   if (!value) return;
   channel.models = channel.models || [];
   channel.models.push(value);
   drawCh();
  }
  if (action === 'channel-model-fetch') fetchModels(index);
 });
 card.addEventListener('change', event => {
  const control = event.target;
  const action = control.dataset.action;
  if (action === 'channel-id') chRename(index, control.value);
  if (action === 'channel-name') channel.name = control.value;
  if (action === 'channel-type') {
   channel.type = control.value;
   drawCh();
  }
  if (action === 'channel-disguise') channel.cc_disguise = control.checked;
  if (action === 'channel-base-url') channel.base_url = control.value;
  if (action === 'channel-api-key') channel.api_key = control.value;
  if (action === 'channel-ctx1m') toggle1m(index, Number(control.dataset.modelIndex), control.checked);
 });
}

function addCh() {
 const id = 'ch' + (state.config.channels.length + 1);
 state.config.channels.push({id, name: '', type: 'openai', base_url: '', api_key: '', models: []});
 channelOpen[id] = true;
 drawCh();
}

function toggle1m(channelIndex, modelIndex, checked) {
 const channel = state.config.channels[channelIndex];
 const model = channel.models[modelIndex];
 channel.ctx1m = channel.ctx1m || {};
 if (checked) channel.ctx1m[model] = true;
 else delete channel.ctx1m[model];
}

function chRename(index, value) {
 const channel = state.config.channels[index];
 const old = channel.id;
 const next = value.trim();
 if (!next || next === old) return;
 if (state.config.channels.some((item, itemIndex) => itemIndex !== index && item.id === next)) {
  alert('渠道 id「' + next + '」已存在');
  drawCh();
  return;
 }
 channel.id = next;
 let changed = 0;
 for (const session of state.config.sessions) {
  if (session.channel === old) {
   session.channel = next;
   changed++;
  }
 }
 for (const session of state.sessions) if (session.channel === old) session.channel = next;
 channelOpen[next] = channelOpen[old];
 delete channelOpen[old];
 drawCh();
 if (changed) alert(changed + ' 张卡片已跟随改为渠道「' + next + '」(点「保存配置」生效)');
}

async function fetchModels(index) {
 await post('/api/config', state.config);
 const response = await fetch('/api/models?channel=' + encodeURIComponent(state.config.channels[index].id)).then(result => result.json());
 if (response.error) {
  alert('失败: ' + response.error);
  return;
 }
 const current = state.config.channels[index].models || [];
 const merged = [...new Set([...current, ...response])];
 const added = merged.length - current.length;
 state.config.channels[index].models = merged;
 drawCh();
 alert('上游返回 ' + response.length + ' 个,新增 ' + added + ' 个,当前共 ' + merged.length + ' 个');
}

async function testModel(channelIndex, modelIndex) {
 await post('/api/config', state.config);
 const status = $('mst_' + channelIndex + '_' + modelIndex);
 status.textContent = '测试中…';
 status.style.color = 'var(--muted)';
 const response = await post('/api/test_model', {channel: state.config.channels[channelIndex].id, model: state.config.channels[channelIndex].models[modelIndex]});
 if (response.ok) {
  status.textContent = '✓ ' + response.latency + 's ' + (response.reply || '');
  status.style.color = 'var(--accent)';
 } else {
  status.textContent = '✗ ' + response.error;
  status.style.color = 'var(--err)';
  status.title = response.error;
 }
}

let promptOpen = {};

function drawPr() {
 const box = $('prBox');
 box.innerHTML = '';
 state.config.prompts.forEach((prompt, index) => {
  const card = document.createElement('div');
  card.className = 'pbox';
  const open = !!promptOpen[prompt.id];
  const replacements = (prompt.replacements || []).map((replacement, replacementIndex) => `<div class="frow reprow">
    <textarea rows="1" placeholder="查找文本(在拼装完的 System 里整体匹配)" data-action="prompt-replacement" data-replacement-index="${replacementIndex}" data-replacement-part="0">${esc(replacement[0] || '')}</textarea>
    <span class="fx">→</span>
    <textarea rows="1" placeholder="替换为(留空 = 删除该段)" data-action="prompt-replacement" data-replacement-index="${replacementIndex}" data-replacement-part="1">${esc(replacement[1] || '')}</textarea>
    <button class="warn fx" data-action="prompt-replacement-remove" data-replacement-index="${replacementIndex}">删</button></div>`).join('');
  card.innerHTML = `<div class="frow" data-role="prompt-head">
   <b>${open ? '▾' : '▸'} ${esc(prompt.id)}</b><span class="hint">${esc(prompt.name || '')}</span><span class="head-spacer"></span>
   <button class="sec fx" title="从风月平台游戏卡 JSON 导入 pre_prompt 与世界书" data-action="prompt-card-import">导入</button>
   <button class="sec fx" title="导出为风月平台游戏卡 JSON(非消息体字段留空)" data-action="prompt-card-export">导出</button>
   <button class="warn fx" data-action="prompt-remove">删除</button></div>
   ${open ? `<div class="frow">
   <span class="lab">id</span><input class="compact-input" value="${esc(prompt.id)}" data-action="prompt-id">
   <span class="lab">名称</span><input class="compact-input" value="${esc(prompt.name || '')}" data-action="prompt-name">
   <span class="lab">扫描深度</span><input class="tiny-input" value="${prompt.scan_depth || 10}" data-action="prompt-depth"></div>
   ${['base_prompt_file', 'worldbook_file'].map(key => `<div class="frow"><span class="lab file-label">${key}</span>
    <input value="${esc(prompt[key] || '')}" data-action="prompt-file" data-file-key="${key}">
    <button class="sec fx" data-action="prompt-file-edit" data-file-key="${key}">编辑</button></div>`).join('')}
   <div class="prompt-persona"><span class="lab">自定义提示词(以[用户自定义提示词]标签拼入 System)</span>
    <textarea placeholder="此处输入自定义提示词, 可用于填写预设人设/额外规则等内容" data-action="prompt-persona">${esc(prompt.persona || '')}</textarea></div>
   <div class="prompt-explain"><span class="lab">替换规则 —— 拼装完 System 后依序执行:左框文本被整体替换为右框文本(右框留空即删除)。不改源文件即可做删协议、改措辞、A/B 消融等变体。</span></div>
   ${replacements}
   <div class="frow"><button class="sec fx" data-action="prompt-replacement-add">+ 添加规则</button></div>
   <div class="frow preview-row">
    <span class="lab fx">预览用模拟消息</span><input data-role="preview-input" placeholder="模拟最近一条玩家消息,用于触发世界书关键词(如:Jill Dana)">
    <button class="sec fx" data-action="prompt-preview">预览拼装结果</button><span class="hint fx" data-role="preview-count"></span></div>
   <textarea data-role="preview-output" readonly hidden></textarea>` : ''}`;
  bindPromptCard(card, prompt, index);
  box.appendChild(card);
 });
}

function bindPromptCard(card, prompt, index) {
 const header = card.querySelector('[data-role="prompt-head"]');
 header.addEventListener('click', event => {
  if (event.target.closest('[data-action]')) return;
  promptOpen[prompt.id] = !promptOpen[prompt.id];
  drawPr();
 });
 card.addEventListener('click', event => {
  const control = event.target.closest('[data-action]');
  if (!control) return;
  const action = control.dataset.action;
  if (action === 'prompt-remove') {
   if (confirm('删除档案 ' + prompt.id + '?')) {
    state.config.prompts.splice(index, 1);
    drawPr();
   }
  }
  if (action === 'prompt-card-import') importCard(index);
  if (action === 'prompt-card-export') exportCard(index);
  if (action === 'prompt-replacement-remove') {
   prompt.replacements.splice(Number(control.dataset.replacementIndex), 1);
   drawPr();
  }
  if (action === 'prompt-replacement-add') {
   prompt.replacements = prompt.replacements || [];
   prompt.replacements.push(['', '']);
   drawPr();
  }
  if (action === 'prompt-file-edit') editFile(prompt[control.dataset.fileKey]);
  if (action === 'prompt-preview') previewPr(index, card);
 });
 card.addEventListener('change', event => {
  const control = event.target;
  const action = control.dataset.action;
  if (action === 'prompt-id') prRename(index, control.value);
  if (action === 'prompt-name') prompt.name = control.value;
  if (action === 'prompt-depth') prompt.scan_depth = parseInt(control.value, 10) || 10;
  if (action === 'prompt-file') prompt[control.dataset.fileKey] = control.value;
  if (action === 'prompt-persona') prompt.persona = control.value;
  if (action === 'prompt-replacement') prompt.replacements[Number(control.dataset.replacementIndex)][Number(control.dataset.replacementPart)] = control.value;
 });
}

const cardTemplate = {"name":"","description":"","language":"zh-Hans","summary":"","world_book":[],"cg_book":[],"pre_text":"","post_text":"","is_anonymous":false,"banned_words":[],"pre_prompt":"","cover":null,"cover_tiny":"","opening_statement":"","suggested_questions":[],"suggested_questions_after_answer":{"enabled":true},"bg_image":"","bg_mobile":"","category":0,"builtInCss":"","mod_permission":4,"shortcut_commands":[],"is_available_not_public":true,"preset_type":1,"preset_chats":[],"tags":[],"type":1,"bgm":{"tracks":[],"autoplay":true},"default_sent_message_count":4};

function importCard(index) {
 const input = document.createElement('input');
 input.type = 'file';
 input.accept = '.json,application/json';
 input.addEventListener('change', async () => {
  const file = input.files[0];
  if (!file) return;
  let data;
  try {
   data = JSON.parse(await file.text());
  } catch (error) {
   alert('JSON 解析失败: ' + error);
   return;
  }
  const prompt = state.config.prompts[index];
  const base = data.pre_prompt || '';
  const worldbook = data.world_book || [];
  if (!base && !worldbook.length) {
   alert('该文件里没有 pre_prompt 或 world_book 字段');
   return;
  }
  if (base) {
   const path = 'assets/import_' + prompt.id + '_prompt.md';
   await post('/api/file', {path, content: base});
   prompt.base_prompt_file = path;
  }
  if (worldbook.length) {
   const path = 'assets/import_' + prompt.id + '_worldbook.json';
   await post('/api/file', {path, content: JSON.stringify({world_book: worldbook}, null, 1)});
   prompt.worldbook_file = path;
  }
  if (!prompt.name && data.name) prompt.name = data.name;
  await post('/api/config', state.config);
  drawPr();
  alert('已导入:pre_prompt ' + base.length + ' 字符,世界书 ' + worldbook.length + ' 条(已写入 assets/ 并保存配置)');
 });
 input.click();
}

async function exportCard(index) {
 const prompt = state.config.prompts[index];
 let base = '';
 if (prompt.base_prompt_file) {
  const response = await fetch('/api/file?path=' + encodeURIComponent(prompt.base_prompt_file)).then(result => result.json());
  base = response.content || '';
 }
 let worldbook = [];
 if (prompt.worldbook_file) {
  const response = await fetch('/api/file?path=' + encodeURIComponent(prompt.worldbook_file)).then(result => result.json());
  try {
   worldbook = (JSON.parse(response.content) || {}).world_book || [];
  } catch (error) {
   worldbook = [];
  }
 }
 const card = {...cardTemplate, name: prompt.name || prompt.id, pre_prompt: base, world_book: worldbook};
 const link = document.createElement('a');
 link.href = URL.createObjectURL(new Blob([JSON.stringify(card, null, 1)], {type: 'application/json'}));
 link.download = (prompt.name || prompt.id) + '.json';
 link.click();
 URL.revokeObjectURL(link.href);
}

async function previewPr(index, card) {
 const response = await post('/api/preview', {prompt: state.config.prompts[index], sample: card.querySelector('[data-role="preview-input"]').value});
 const output = card.querySelector('[data-role="preview-output"]');
 const count = card.querySelector('[data-role="preview-count"]');
 if (!response.ok) {
  count.textContent = '✗ ' + response.error;
  return;
 }
 output.hidden = false;
 output.value = response.system;
 count.textContent = response.chars + ' 字符';
}

function addPr() {
 const id = 'p' + (state.config.prompts.length + 1);
 state.config.prompts.push({id, name: '', base_prompt_file: '', worldbook_file: '', persona: '', scan_depth: 10, replacements: []});
 promptOpen[id] = true;
 drawPr();
}

function prRename(index, value) {
 const prompt = state.config.prompts[index];
 const old = prompt.id;
 const next = value.trim();
 if (!next || next === old) return;
 if (state.config.prompts.some((item, itemIndex) => itemIndex !== index && item.id === next)) {
  alert('档案 id「' + next + '」已存在');
  drawPr();
  return;
 }
 prompt.id = next;
 let changed = 0;
 for (const session of state.config.sessions) {
  if (session.prompt === old) {
   session.prompt = next;
   changed++;
  }
 }
 for (const session of state.sessions) if (session.prompt === old) session.prompt = next;
 promptOpen[next] = promptOpen[old];
 delete promptOpen[old];
 drawPr();
 if (changed) alert(changed + ' 张卡片已跟随改为档案「' + next + '」(点「保存配置」生效)');
}

async function saveCfg() {
 const response = await post('/api/config', state.config);
 alert(response.ok ? '已保存' : '保存失败: ' + response.error);
 refresh();
}

let filePath = null;

async function editFile(path) {
 if (!path) {
  alert('先填文件路径');
  return;
 }
 fileReturnFocus = document.activeElement;
 filePath = path;
 const response = await fetch('/api/file?path=' + encodeURIComponent(path)).then(result => result.json());
 if (!response.ok) {
  alert(response.error);
  return;
 }
 $('fname').textContent = path;
 $('ftext').value = response.content;
 $('feditor').style.display = 'block';
 requestAnimationFrame(() => $('ftext').focus());
}

export function closeFileEditor() {
 $('feditor').style.display = 'none';
 const target = fileReturnFocus;
 fileReturnFocus = null;
 requestAnimationFrame(() => {
  if (target?.isConnected) target.focus();
 });
}

async function saveFile() {
 const response = await post('/api/file', {path: filePath, content: $('ftext').value});
 alert(response.ok ? '已保存' : '失败: ' + response.error);
}

function updateGeneralControl(action, value) {
 state.config.ui = state.config.ui || {};
 if (action === 'general-columns') state.config.ui.columns = parseInt(value, 10);
 if (action === 'general-height') state.config.ui.card_height = parseInt(value, 10) || 540;
 if (action === 'general-log') state.config.log_level = value;
 applyGrid();
}

export function bindSettingsEvents() {
 $('profSel').addEventListener('change', event => profAct('load', event.target.value));
 const settings = $('settings');
 settings.addEventListener('click', event => {
  const control = event.target.closest('[data-action]');
  if (!control) return;
  const action = control.dataset.action;
  if (action === 'tab') tab(control.dataset.tab);
  if (action === 'save-config') saveCfg();
  if (action === 'close-settings') closeSettings();
  if (action === 'profile-switch') profAct('load', $('pm_sel').value);
  if (action === 'profile-export') exportProf();
  if (action === 'profile-delete') {
   const name = $('pm_sel').value;
   if (confirm('删除方案 ' + name + '?(其对话历史保留在 state/ 下)')) profAct('del', name);
  }
  if (action === 'profile-new') profAct('new', $('pm_name').value);
  if (action === 'profile-save') profAct('save', $('pm_name').value);
  if (action === 'profile-rename') renameProf();
  if (action === 'profile-import') importProf();
  if (action === 'channel-add') addCh();
  if (action === 'prompt-add') addPr();
  if (action === 'usage-load') loadUsage();
  if (action === 'usage-clear-dates') clearUsageDates();
  if (action === 'usage-reset') resetUsage();
  if (action === 'file-save') saveFile();
  if (action === 'file-close') closeFileEditor();
 });
 settings.addEventListener('change', event => {
  const action = event.target.dataset.action;
  if (['general-columns', 'general-height', 'general-log'].includes(action)) updateGeneralControl(action, event.target.value);
  if (action === 'usage-scope') loadUsage();
 });
}
