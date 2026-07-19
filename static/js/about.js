// SPDX-License-Identifier: AGPL-3.0-only
const NUM=new Intl.NumberFormat('zh-CN');
function fmtNum(v){return NUM.format(Number(v)||0);}
function syncUsageProfiles(names,selected){
 const el=$('us_scope');if(!el)return;
 const unique=[...new Set((names||[]).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
 const wanted=selected==null?(el.value||'*'):selected;
 el.innerHTML='<option value="*">全部方案</option>'+unique.map(n=>`<option value="${esc(n)}">${esc(n)}</option>`).join('');
 el.value=[...el.options].some(o=>o.value==wanted)?wanted:'*';
}
function clearUsageDates(){$('us_start').value='';$('us_end').value='';loadUsage();}
function usageTime(r){const t=String(r.timestamp||'');const short=t.length>=19?t.slice(5,19).replace('T',' '):t;return (r.approx_date?'≈':'')+short;}
function usageCell(v,estimated){if(v==null)return '—';return (estimated?'~':'')+fmtNum(v);}
async function loadUsage(){
 const rows=$('us_rows');rows.innerHTML='<tr><td colspan="12" class="hint">统计中…</td></tr>';
 try{
  const scope=$('us_scope').value||'*',start=$('us_start').value,end=$('us_end').value;
  if(start&&end&&start>end)throw new Error('开始日期不能晚于结束日期');
  const q=new URLSearchParams({profile:scope});if(start)q.set('start',start);if(end)q.set('end',end);
  const res=await fetch('/api/usage?'+q),data=await res.json();
  if(!res.ok||data.ok===false)throw new Error(data.error||('HTTP '+res.status));
  const summary=data.summary||{};
  syncUsageProfiles(data.profiles||[],data.profile||scope);
  const range=(data.start_date||data.end_date)?`${data.start_date||'最早'} 至 ${data.end_date||'今天'}`:'全部日期';
  $('us_profile').textContent=`${data.profile=='*'?'全部方案':'方案: '+data.profile} · ${range}`+(data.events_truncated?` · 仅显示最近 ${fmtNum((data.events||[]).length)} 条(另有 ${fmtNum(data.events_truncated)} 条较早记录计入汇总)`:'' );
  $('us_requests').textContent=fmtNum(summary.requests??summary.replies);
  $('us_input').textContent=fmtNum(summary.input_tokens);$('us_output').textContent=fmtNum(summary.output_tokens);
  $('us_cache_creation').textContent=fmtNum(summary.cache_creation_tokens);$('us_cache_read').textContent=fmtNum(summary.cache_read_tokens);
  $('us_cache_rate').textContent=(Number(summary.cache_hit_rate)||0).toFixed(1)+'%';
  const list=data.events||[];
  rows.innerHTML=list.length?list.map(r=>`<tr>
   <td>${esc(usageTime(r))}</td><td>${esc(String(r.profile||''))}</td><td>#${esc(String(r.session||''))}</td>
   <td>${esc(String(r.channel||'')||'—')}</td><td>${esc(String(r.model||'')||'—')}</td><td>${esc(String(r.prompt||'')||'—')}</td>
   <td>${usageCell(r.estimated?null:r.input_tokens)}</td><td>${r.estimated?usageCell(r.estimated_output_tokens,true):usageCell(r.output_tokens)}</td>
   <td>${usageCell(r.estimated?null:r.thinking_tokens)}</td><td>${usageCell(r.cache_creation_tokens)}</td><td>${usageCell(r.cache_read_tokens)}</td>
   <td>${r.elapsed_ms!=null?(r.elapsed_ms/1000).toFixed(1)+'s':'—'}</td></tr>`).join('')
   :'<tr><td colspan="12" class="hint">该方案与日期区段没有用量记录</td></tr>';
 }catch(e){rows.innerHTML=`<tr><td colspan="12" class="err">统计加载失败: ${esc(String(e.message||e))}</td></tr>`;}
}
async function resetUsage(){
 if(!confirm('清空全部方案的所有用量统计记录?\n此操作不可恢复,不影响对话历史与配置。'))return;
 try{
  const res=await fetch('/api/usage/reset',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}),data=await res.json();
  if(!res.ok||data.ok===false)throw new Error(data.error||('HTTP '+res.status));
  loadUsage();
 }catch(e){alert('清空失败: '+String(e.message||e));}
}
async function loadAbout(){
 try{
  const data=await fetch('/api/about').then(response=>response.json());
  $('ab_version').textContent='v'+(data.version||'');$('ab_profile').textContent=data.profile||'default';$('ab_python').textContent=data.python||'—';$('ab_log').textContent=data.log_level||'INFO';
  $('ab_license').textContent=data.license||'AGPL-3.0-only';$('ab_license').href=data.license_url||'https://github.com/YatsukiRenka/rp-arena/blob/main/LICENSE';
  $('ab_copyright').textContent=data.copyright||'Copyright (C) 2026 Yatsuki Renka';
  $('ab_privacy').textContent=data.local_only&&data.telemetry===false?'配置、密钥、会话和统计均保存在本地;应用仅监听本机且不包含遥测上传。':'请检查当前实例的网络与遥测配置。';
 }catch(e){$('ab_version').textContent='信息加载失败';}
}

let UPDATE_INFO=null;
function fmtBytes(v){const n=Number(v)||0;if(!n)return '未知大小';if(n<1024)return n+' B';if(n<1024*1024)return (n/1024).toFixed(1)+' KB';return (n/1024/1024).toFixed(1)+' MB';}
async function checkUpdate(){
 const btn=$('up_check'),status=$('up_status'),apply=$('up_apply'),notes=$('up_notes'),link=$('up_release');
 btn.disabled=true;apply.hidden=true;status.textContent='正在连接 GitHub…';notes.innerHTML='';notes.style.display='none';link.style.display='none';
 try{
  const response=await fetch('/api/update/check',{cache:'no-store'}),data=await response.json();
  if(!response.ok||!data.ok)throw new Error(data.error||'检查失败');
  UPDATE_INFO=data;link.href=data.release_url||'#';link.style.display='inline-block';
  if(data.notes){notes.innerHTML=md(data.notes);notes.style.display='block';}
  if(data.available){status.textContent=`发现 v${data.latest_version} · ${fmtBytes(data.asset_size)}`;apply.hidden=false;apply.disabled=!data.can_apply;if(!data.can_apply)status.textContent+=' · Release 缺少可校验安装包';}
  else if(data.ahead)status.textContent=`当前 v${data.current_version} 高于最新 Release v${data.latest_version}`;
  else status.textContent=`当前 v${data.current_version} 已是最新版`;
 }catch(e){UPDATE_INFO=null;status.textContent='检查失败: '+String(e.message||e);}
 finally{btn.disabled=false;}
}
async function applyUpdate(){
 if(!UPDATE_INFO||!UPDATE_INFO.available||!UPDATE_INFO.can_apply)return;
 const target=UPDATE_INFO.latest_version,btn=$('up_apply'),check=$('up_check'),status=$('up_status');
 if(!confirm(`更新到 v${target}?\n\n当前设置会先保存，服务随后重启；程序文件会自动备份，健康检查失败时自动回滚。`))return;
 btn.disabled=true;check.disabled=true;status.textContent='正在保存配置并下载更新…';
 try{
  const saved=await post('/api/config',CFG);if(!saved.ok)throw new Error('保存配置失败: '+(saved.error||'未知错误'));
  const response=await fetch('/api/update/apply',{method:'POST',headers:{'Content-Type':'application/json','X-RP-Arena-Update':'1'},body:'{}'}),data=await response.json();
  if(!response.ok||!data.ok)throw new Error(data.error||'更新启动失败');
  status.textContent=`v${target} 已下载并校验，正在重启…`;waitForUpdatedVersion(target);
 }catch(e){status.textContent='更新失败: '+String(e.message||e);btn.disabled=false;check.disabled=false;}
}
async function waitForUpdatedVersion(target){
 const status=$('up_status');await new Promise(resolve=>setTimeout(resolve,1800));
 for(let i=0;i<60;i++){
  try{const response=await fetch('/api/about?update_poll='+Date.now(),{cache:'no-store'});if(response.ok){const data=await response.json();if(data.version==target){status.textContent=`已更新到 v${target}，正在刷新页面…`;location.replace('/?updated='+Date.now());return;}}}catch(e){}
  await new Promise(resolve=>setTimeout(resolve,1500));
 }
 status.textContent='未能自动确认更新结果，请查看更新窗口或 .updates/updater.log 后手动刷新。';$('up_check').disabled=false;
}

function applyTheme(theme){
 document.body.classList.toggle('light',theme=='light');
 const btn=$('themeBtn'),next=theme=='light'?'深色':'浅色';
 btn.innerHTML=`<svg class="icon"><use href="#i-${theme=='light'?'moon':'sun'}"/></svg><span class="side-label">切换到${next}外观</span>`;
 btn.setAttribute('aria-label','切换为'+next+'外观');localStorage.setItem('rpa_theme',theme);
}
function toggleTheme(){applyTheme(document.body.classList.contains('light')?'dark':'light');}
function syncSidebarForViewport(){
 const mobile=window.innerWidth<744;
 if(mobile)document.body.classList.remove('sidebar-collapsed');
 else{document.body.classList.remove('sidebar-open');document.body.classList.toggle('sidebar-collapsed',localStorage.getItem('rpa_sidebar')=='collapsed');}
 const collapsed=document.body.classList.contains('sidebar-collapsed');const toggle=document.querySelector('.sidebar-toggle');
 if(toggle){toggle.setAttribute('aria-label',collapsed?'展开侧边栏':(mobile?'关闭侧边栏':'收起侧边栏'));toggle.title=toggle.getAttribute('aria-label');}
 document.querySelector('.mobile-sidebar-trigger')?.setAttribute('aria-expanded',String(document.body.classList.contains('sidebar-open')));
}
function toggleSidebar(force){
 const mobile=window.innerWidth<744;
 if(mobile){const open=typeof force=='boolean'?force:!document.body.classList.contains('sidebar-open');document.body.classList.toggle('sidebar-open',open);}
 else{const collapsed=!document.body.classList.contains('sidebar-collapsed');document.body.classList.toggle('sidebar-collapsed',collapsed);localStorage.setItem('rpa_sidebar',collapsed?'collapsed':'expanded');}
 syncSidebarForViewport();requestAnimationFrame(applyGrid);
}
