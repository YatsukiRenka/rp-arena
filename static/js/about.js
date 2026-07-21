// SPDX-License-Identifier: AGPL-3.0-only
import {$, post} from '@rpa/api';
import {state} from '@rpa/state';
import {esc, md} from '@rpa/render';

const numberFormatter = new Intl.NumberFormat('zh-CN');
let updateInfo = null;

function fmtNum(value) {
 return numberFormatter.format(Number(value) || 0);
}

function syncUsageProfiles(names, selected) {
 const element = $('us_scope');
 if (!element) return;
 const unique = [...new Set((names || []).filter(Boolean))].sort((left, right) => left.localeCompare(right, 'zh-CN'));
 const wanted = selected == null ? (element.value || '*') : selected;
 element.innerHTML = '<option value="*">全部方案</option>' + unique.map(name => `<option value="${esc(name)}">${esc(name)}</option>`).join('');
 element.value = [...element.options].some(option => option.value === wanted) ? wanted : '*';
}

export function clearUsageDates() {
 $('us_start').value = '';
 $('us_end').value = '';
 loadUsage();
}

function usageTime(row) {
 const timestamp = String(row.timestamp || '');
 const short = timestamp.length >= 19 ? timestamp.slice(5, 19).replace('T', ' ') : timestamp;
 return (row.approx_date ? '≈' : '') + short;
}

function usageCell(value, estimated) {
 if (value == null) return '—';
 return (estimated ? '~' : '') + fmtNum(value);
}

export async function loadUsage() {
 const rows = $('us_rows');
 rows.innerHTML = '<tr><td colspan="12" class="hint">统计中…</td></tr>';
 try {
  const scope = $('us_scope').value || '*';
  const start = $('us_start').value;
  const end = $('us_end').value;
  if (start && end && start > end) throw new Error('开始日期不能晚于结束日期');
  const query = new URLSearchParams({profile: scope});
  if (start) query.set('start', start);
  if (end) query.set('end', end);
  const response = await fetch('/api/usage?' + query);
  const data = await response.json();
  if (!response.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + response.status));
  const summary = data.summary || {};
  syncUsageProfiles(data.profiles || [], data.profile || scope);
  const range = (data.start_date || data.end_date) ? (data.start_date || '最早') + ' 至 ' + (data.end_date || '今天') : '全部日期';
  $('us_profile').textContent = (data.profile === '*' ? '全部方案' : '方案: ' + data.profile) + ' · ' + range + (data.events_truncated ? ' · 仅显示最近 ' + fmtNum((data.events || []).length) + ' 条(另有 ' + fmtNum(data.events_truncated) + ' 条较早记录计入汇总)' : '');
  $('us_requests').textContent = fmtNum(summary.requests ?? summary.replies);
  $('us_input').textContent = fmtNum(summary.input_tokens);
  $('us_output').textContent = fmtNum(summary.output_tokens);
  $('us_cache_creation').textContent = fmtNum(summary.cache_creation_tokens);
  $('us_cache_read').textContent = fmtNum(summary.cache_read_tokens);
  $('us_cache_rate').textContent = (Number(summary.cache_hit_rate) || 0).toFixed(1) + '%';
  const list = data.events || [];
  rows.innerHTML = list.length ? list.map(row => `<tr>
   <td>${esc(usageTime(row))}</td><td>${esc(String(row.profile || ''))}</td><td>#${esc(String(row.session || ''))}</td>
   <td>${esc(String(row.channel || '') || '—')}</td><td>${esc(String(row.model || '') || '—')}</td><td>${esc(String(row.prompt || '') || '—')}</td>
   <td>${usageCell(row.estimated ? null : row.input_tokens)}</td><td>${row.estimated ? usageCell(row.estimated_output_tokens, true) : usageCell(row.output_tokens)}</td>
   <td>${usageCell(row.estimated ? null : row.thinking_tokens)}</td><td>${usageCell(row.cache_creation_tokens)}</td><td>${usageCell(row.cache_read_tokens)}</td>
   <td>${row.elapsed_ms != null ? (row.elapsed_ms / 1000).toFixed(1) + 's' : '—'}</td></tr>`).join('')
   : '<tr><td colspan="12" class="hint">该方案与日期区段没有用量记录</td></tr>';
 } catch (error) {
  rows.innerHTML = `<tr><td colspan="12" class="err">统计加载失败: ${esc(String(error.message || error))}</td></tr>`;
 }
}

export async function resetUsage() {
 if (!confirm('清空全部方案的所有用量统计记录?\n此操作不可恢复,不影响对话历史与配置。')) return;
 try {
  const response = await fetch('/api/usage/reset', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
  const data = await response.json();
  if (!response.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + response.status));
  loadUsage();
 } catch (error) {
  alert('清空失败: ' + String(error.message || error));
 }
}

export async function loadAbout() {
 try {
  const data = await fetch('/api/about').then(response => response.json());
  $('ab_version').textContent = 'v' + (data.version || '');
  $('ab_profile').textContent = data.profile || 'default';
  $('ab_python').textContent = data.python || '—';
  $('ab_log').textContent = data.log_level || 'INFO';
  $('ab_license').textContent = data.license || 'AGPL-3.0-only';
  $('ab_license').href = data.license_url || 'https://github.com/YatsukiRenka/rp-arena/blob/main/LICENSE';
  $('ab_copyright').textContent = data.copyright || 'Copyright (C) 2026 Yatsuki Renka';
  $('ab_privacy').textContent = data.local_only && data.telemetry === false ? '配置、密钥、会话和统计均保存在本地;应用仅监听本机且不包含遥测上传。' : '请检查当前实例的网络与遥测配置。';
 } catch (error) {
  $('ab_version').textContent = '信息加载失败';
 }
}

function fmtBytes(value) {
 const size = Number(value) || 0;
 if (!size) return '未知大小';
 if (size < 1024) return size + ' B';
 if (size < 1024 * 1024) return (size / 1024).toFixed(1) + ' KB';
 return (size / 1024 / 1024).toFixed(1) + ' MB';
}

export async function checkUpdate() {
 const button = $('up_check');
 const status = $('up_status');
 const apply = $('up_apply');
 const notes = $('up_notes');
 const link = $('up_release');
 button.disabled = true;
 apply.hidden = true;
 status.textContent = '正在连接 GitHub…';
 notes.innerHTML = '';
 notes.style.display = 'none';
 link.style.display = 'none';
 try {
  const response = await fetch('/api/update/check', {cache: 'no-store'});
  const data = await response.json();
  if (!response.ok || !data.ok) throw new Error(data.error || '检查失败');
  updateInfo = data;
  link.href = data.release_url || '#';
  link.style.display = 'inline-block';
  if (data.notes) {
   notes.innerHTML = md(data.notes);
   notes.style.display = 'block';
  }
  if (data.available) {
   status.textContent = '发现 v' + data.latest_version + ' · ' + fmtBytes(data.asset_size);
   apply.hidden = false;
   apply.disabled = !data.can_apply;
   if (!data.can_apply) status.textContent += ' · Release 缺少可校验安装包';
  } else if (data.ahead) {
   status.textContent = '当前 v' + data.current_version + ' 高于最新 Release v' + data.latest_version;
  } else {
   status.textContent = '当前 v' + data.current_version + ' 已是最新版';
  }
 } catch (error) {
  updateInfo = null;
  status.textContent = '检查失败: ' + String(error.message || error);
 } finally {
  button.disabled = false;
 }
}

export async function applyUpdate() {
 if (!updateInfo || !updateInfo.available || !updateInfo.can_apply) return;
 const target = updateInfo.latest_version;
 const apply = $('up_apply');
 const check = $('up_check');
 const status = $('up_status');
 if (!confirm('更新到 v' + target + '?\n\n当前设置会先保存，服务随后重启；程序文件会自动备份，健康检查失败时自动回滚。')) return;
 apply.disabled = true;
 check.disabled = true;
 status.textContent = '正在保存配置并下载更新…';
 try {
  const saved = await post('/api/config', state.config);
  if (!saved.ok) throw new Error('保存配置失败: ' + (saved.error || '未知错误'));
  const response = await fetch('/api/update/apply', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-RP-Arena-Update': '1'}, body: '{}'});
  const data = await response.json();
  if (!response.ok || !data.ok) throw new Error(data.error || '更新启动失败');
  status.textContent = 'v' + target + ' 已下载并校验，正在重启…';
  waitForUpdatedVersion(target);
 } catch (error) {
  status.textContent = '更新失败: ' + String(error.message || error);
  apply.disabled = false;
  check.disabled = false;
 }
}

async function waitForUpdatedVersion(target) {
 const status = $('up_status');
 await new Promise(resolve => setTimeout(resolve, 1800));
 for (let index = 0; index < 60; index++) {
  try {
   const response = await fetch('/api/about?update_poll=' + Date.now(), {cache: 'no-store'});
   if (response.ok) {
    const data = await response.json();
    if (data.version === target) {
     status.textContent = '已更新到 v' + target + '，正在刷新页面…';
     location.replace('/?updated=' + Date.now());
     return;
    }
   }
  } catch (error) {
   // Keep polling until the updater is ready or the bounded timeout elapses.
  }
  await new Promise(resolve => setTimeout(resolve, 1500));
 }
 status.textContent = '未能自动确认更新结果，请查看更新窗口或 .updates/updater.log 后手动刷新。';
 $('up_check').disabled = false;
}

export function applyTheme(theme) {
 document.body.classList.toggle('light', theme === 'light');
 const button = $('themeBtn');
 const next = theme === 'light' ? '深色' : '浅色';
 button.innerHTML = `<svg class="icon"><use href="#i-${theme === 'light' ? 'moon' : 'sun'}"/></svg>`;
 button.setAttribute('aria-label', '切换为' + next + '外观');
 button.title = '切换为' + next + '外观';
 localStorage.setItem('rpa_theme', theme);
}

function toggleTheme() {
 applyTheme(document.body.classList.contains('light') ? 'dark' : 'light');
}

export function bindAboutEvents({openSettings}) {
 document.addEventListener('click', event => {
  const control = event.target.closest('[data-action]');
  if (!control) return;
  if (control.dataset.action === 'toggle-theme') toggleTheme();
  if (control.dataset.action === 'open-settings') openSettings();
  if (control.dataset.action === 'update-check') checkUpdate();
  if (control.dataset.action === 'update-apply') applyUpdate();
 });
}
