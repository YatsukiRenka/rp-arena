// SPDX-License-Identifier: AGPL-3.0-only
async function profAct(act,name,extra){
 if(!name)return alert('先输入/选择方案名');
 const r=await post('/api/profiles',{action:act,name,...(extra||{})});
 if(!r||r.ok===false){alert('失败: '+(r&&r.error||'未知错误'));drawProfSel();return;}
 await refresh();
 if($('settings').style.display=='block')openSettings();
}
function profName(n){return n.replace(/[\\/:*?"<>|\s]+/g,'_');}
async function exportProf(){
 const n=$('pm_sel').value;if(!n)return;
 if(PROFS&&n==PROFS.current)await post('/api/profiles',{action:'save',name:n});
 const r=await fetch('/api/file?path='+encodeURIComponent('configs/'+n+'.json')).then(response=>response.json());
 if(!r.ok||!r.content)return alert('导出失败: '+(r.error||'快照为空'));
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([r.content],{type:'application/json'}));a.download=n+'.rparena.json';a.click();URL.revokeObjectURL(a.href);
}
function importProf(){
 const inp=document.createElement('input');inp.type='file';inp.accept='.json,application/json';
 inp.onchange=async()=>{
  const f=inp.files[0];if(!f)return;
  let data;try{data=JSON.parse(await f.text());}catch(e){return alert('JSON 解析失败: '+e);}
  if(!data.channels&&!data.prompts&&!data.sessions)return alert('不是 RP Arena 配置方案文件');
  let name=prompt('导入为方案名:',data.profile||f.name.replace(/\.rparena\.json$|\.json$/i,''));
  if(!name)return;name=profName(name);
  if(PROFS&&name==PROFS.current)return alert('不能覆盖当前使用中的方案,请换个名字');
  if(PROFS&&PROFS.list.includes(name)&&!confirm('方案 '+name+' 已存在,覆盖其配置?'))return;
  data.profile=name;
  const r=await post('/api/file',{path:'configs/'+name+'.json',content:JSON.stringify(data,null,1)});
  if(!r.ok)return alert('写入失败: '+r.error);
  await refresh();if($('settings').style.display=='block')openSettings();
  alert('已导入方案 '+name+',从下拉框切换使用');
 };
 inp.click();
}
async function renameProf(){
 const old=$('pm_sel').value,name=$('pm_name').value.trim();
 if(!name)return alert('在「新方案名」里输入新名称');
 await profAct('rename',profName(name),{old});
}

let SETTINGS_RETURN_FOCUS=null,FILE_RETURN_FOCUS=null;
async function openSettings(){
 const dialog=$('settings'),wasOpen=dialog.style.display=='block';
 if(!wasOpen)SETTINGS_RETURN_FOCUS=document.activeElement;
 CFG=await fetch('/api/config').then(response=>response.json());
 PROFS=await fetch('/api/profiles').then(response=>response.json());
 drawProfSel();
 $('pm_sel').innerHTML=PROFS.list.map(n=>`<option value="${esc(n)}" ${n==PROFS.current?'selected':''}>${esc(n)}${n==PROFS.current?'(当前)':''}</option>`).join('');
 $('ge_cols').value=String(((CFG.ui||{}).columns)||0);$('ge_h').value=savedCardH();$('ge_log').value=CFG.log_level||'INFO';
 drawCh();drawPr();dialog.style.display='block';tab(document.querySelector('.tab.on')?.dataset.t||'ge');
 if(!wasOpen)requestAnimationFrame(()=>document.querySelector('.tab.on')?.focus());
}
function closeSettings(){
 $('settings').style.display='none';refresh();
 const target=SETTINGS_RETURN_FOCUS;SETTINGS_RETURN_FOCUS=null;
 requestAnimationFrame(()=>{if(target?.isConnected)target.focus();});
}
function tab(t,moveFocus=false){
 for(const el of document.querySelectorAll('.tab')){const on=el.dataset.t==t;el.classList.toggle('on',on);el.setAttribute('aria-selected',String(on));el.tabIndex=on?0:-1;if(on&&moveFocus)el.focus();}
 for(const name of ['ge','ch','pr','us','ab'])$('t_'+name).style.display=t==name?'':'none';
 if(t=='us')loadUsage();if(t=='ab')loadAbout();
}

function activeDialog(){
 if($('feditor').style.display=='block')return $('feditor');
 if($('settings').style.display=='block')return $('settings');
 return null;
}
function dialogFocusables(dialog){
 return [...dialog.querySelectorAll('button,[href],input,select,textarea,[tabindex]:not([tabindex="-1"])')]
  .filter(el=>!el.disabled&&!el.hidden&&el.offsetParent!==null);
}
function trapDialogFocus(e,dialog){
 const items=dialogFocusables(dialog);if(!items.length)return;
 const first=items[0],last=items[items.length-1];
 if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
 else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
}

let CH_OPEN={};
function drawCh(){
 const box=$('chBox');box.innerHTML='';
 CFG.channels.forEach((c,i)=>{
  const d=document.createElement('div');d.className='chbox';
  const open=!!CH_OPEN[c.id];
  const head=`<div class="frow" style="cursor:pointer" onclick="CH_OPEN['${esc(c.id)}']=!CH_OPEN['${esc(c.id)}'];drawCh()">
   <b>${open?'▾':'▸'} ${esc(c.id)}</b>
   <span class="hint">${esc(c.name||'')} · ${esc(c.type||'openai')} · ${(c.models||[]).length} 个模型</span>
   <span style="flex:1"></span>
   <button class="warn fx" onclick="event.stopPropagation();if(confirm('删除渠道 ${esc(c.id)}?')){CFG.channels.splice(${i},1);drawCh();}">删除渠道</button></div>`;
  let body='';
  if(open){
   const models=(c.models||[]).map((m,j)=>`
    <div class="mitem"><span>${esc(m)}</span><span class="st" id="mst_${i}_${j}"></span>
     ${c.type=='anthropic'?(m.includes('[1m]')
      ?`<label class="fx hint" style="font-size:12px" title="模型名自带[1m],恒开"><input type="checkbox" checked disabled> 1m</label>`
      :`<label class="fx" style="font-size:12px" title="为该模型附带 1M 上下文 beta 头"><input type="checkbox" ${(c.ctx1m||{})[m]?'checked':''} onchange="tog1m(${i},${j},this)"> 1m</label>`):''}
     <button class="sec fx" onclick="testModel(${i},${j})">测试</button>
     <button class="warn fx" onclick="CFG.channels[${i}].models.splice(${j},1);drawCh()">删</button></div>`).join('');
   body=`<div class="frow">
     <span class="lab">id</span><input style="flex:0 1 110px" value="${esc(c.id)}" onchange="chRename(${i},this.value)">
     <span class="lab">名称</span><input style="flex:0 1 140px" value="${esc(c.name||'')}" onchange="CFG.channels[${i}].name=this.value">
     <span class="lab">type</span><select class="fx" onchange="CFG.channels[${i}].type=this.value;drawCh()">
      ${['openai','anthropic','gemini'].map(t=>`<option ${c.type==t?'selected':''}>${t}</option>`).join('')}</select>
     ${c.type=='anthropic'?`<label class="fx" style="font-size:12px"><input type="checkbox" ${c.cc_disguise!==false?'checked':''} onchange="CFG.channels[${i}].cc_disguise=this.checked"> 伪装Claude Code</label>`:''}</div>
    <div class="frow"><span class="lab" style="width:64px">base_url</span><input value="${esc(c.base_url||'')}" onchange="CFG.channels[${i}].base_url=this.value"></div>
    <div class="frow"><span class="lab" style="width:64px">api_key</span><input type="password" value="${esc(c.api_key||'')}" onchange="CFG.channels[${i}].api_key=this.value"></div>
    <div class="lab">模型列表</div>
    <div class="mlist">${models||'<div class="mitem hint">(空)</div>'}</div>
    <div class="frow"><input id="addm_${i}" placeholder="模型名,手动添加">
     <button class="sec fx" onclick="const v=$('addm_${i}').value.trim();if(v){(CFG.channels[${i}].models=CFG.channels[${i}].models||[]).push(v);drawCh();}">添加</button>
     <button class="sec fx" onclick="fetchModels(${i})">从上游获取</button></div>`;
  }
  d.innerHTML=head+body;box.appendChild(d);
 });
}
function addCh(){const id='ch'+(CFG.channels.length+1);CFG.channels.push({id,name:'',type:'openai',base_url:'',api_key:'',models:[]});CH_OPEN[id]=true;drawCh();}
function tog1m(i,j,el){const c=CFG.channels[i];const m=c.models[j];c.ctx1m=c.ctx1m||{};if(el.checked)c.ctx1m[m]=true;else delete c.ctx1m[m];}
function chRename(i,v){
 const old=CFG.channels[i].id;v=v.trim();
 if(!v||v==old)return;
 if(CFG.channels.some((c,j)=>j!=i&&c.id==v)){alert('渠道 id「'+v+'」已存在');drawCh();return;}
 CFG.channels[i].id=v;
 let n=0;for(const s of CFG.sessions)if(s.channel==old){s.channel=v;n++;}
 for(const s of S)if(s.channel==old)s.channel=v;
 CH_OPEN[v]=CH_OPEN[old];delete CH_OPEN[old];drawCh();
 if(n)alert(n+' 张卡片已跟随改为渠道「'+v+'」(点「保存配置」生效)');
}
async function fetchModels(i){
 await post('/api/config',CFG);
 const r=await fetch('/api/models?channel='+encodeURIComponent(CFG.channels[i].id)).then(response=>response.json());
 if(r.error)return alert('失败: '+r.error);
 const merged=[...new Set([...(CFG.channels[i].models||[]),...r])];
 const added=merged.length-(CFG.channels[i].models||[]).length;
 CFG.channels[i].models=merged;drawCh();alert(`上游返回 ${r.length} 个,新增 ${added} 个,当前共 ${merged.length} 个`);
}
async function testModel(i,j){
 await post('/api/config',CFG);
 const st=$('mst_'+i+'_'+j);st.textContent='测试中…';st.style.color='var(--muted)';
 const r=await post('/api/test_model',{channel:CFG.channels[i].id,model:CFG.channels[i].models[j]});
 if(r.ok){st.textContent='✓ '+r.latency+'s '+(r.reply||'');st.style.color='var(--accent)';}
 else{st.textContent='✗ '+r.error;st.style.color='var(--err)';st.title=r.error;}
}

let PR_OPEN={};
function drawPr(){
 const box=$('prBox');box.innerHTML='';
 CFG.prompts.forEach((p,i)=>{
  const d=document.createElement('div');d.className='pbox';
  const open=!!PR_OPEN[p.id];
  const head=`<div class="frow" style="cursor:pointer" onclick="PR_OPEN['${esc(p.id)}']=!PR_OPEN['${esc(p.id)}'];drawPr()">
   <b>${open?'▾':'▸'} ${esc(p.id)}</b><span class="hint">${esc(p.name||'')}</span><span style="flex:1"></span>
   <button class="sec fx" title="从风月平台游戏卡 JSON 导入 pre_prompt 与世界书" onclick="event.stopPropagation();importCard(${i})">导入</button>
   <button class="sec fx" title="导出为风月平台游戏卡 JSON(非消息体字段留空)" onclick="event.stopPropagation();exportCard(${i})">导出</button>
   <button class="warn fx" onclick="event.stopPropagation();if(confirm('删除档案 ${esc(p.id)}?')){CFG.prompts.splice(${i},1);drawPr();}">删除</button></div>`;
  let body='';
  if(open){
   const reprows=(p.replacements||[]).map((r,k)=>`<div class="frow reprow">
    <textarea rows="1" placeholder="查找文本(在拼装完的 System 里整体匹配)" onchange="CFG.prompts[${i}].replacements[${k}][0]=this.value">${esc(r[0]||'')}</textarea>
    <span class="fx">→</span>
    <textarea rows="1" placeholder="替换为(留空 = 删除该段)" onchange="CFG.prompts[${i}].replacements[${k}][1]=this.value">${esc(r[1]||'')}</textarea>
    <button class="warn fx" onclick="CFG.prompts[${i}].replacements.splice(${k},1);drawPr()">删</button></div>`).join('');
   body=`<div class="frow">
   <span class="lab">id</span><input style="flex:0 1 120px" value="${esc(p.id)}" onchange="prRename(${i},this.value)">
   <span class="lab">名称</span><input style="flex:0 1 160px" value="${esc(p.name||'')}" onchange="CFG.prompts[${i}].name=this.value">
   <span class="lab">扫描深度</span><input style="flex:0 1 56px" value="${p.scan_depth||10}" onchange="CFG.prompts[${i}].scan_depth=parseInt(this.value)||10"></div>
   ${['base_prompt_file','worldbook_file'].map(k=>`
    <div class="frow"><span class="lab" style="width:130px">${k}</span>
    <input value="${esc(p[k]||'')}" onchange="CFG.prompts[${i}].${k}=this.value">
    <button class="sec fx" onclick="editFile(CFG.prompts[${i}].${k})">编辑</button></div>`).join('')}
   <div style="margin:3px 0"><span class="lab">自定义提示词(以[用户自定义提示词]标签拼入 System)</span>
    <textarea placeholder="此处输入自定义提示词, 可用于填写预设人设/额外规则等内容" onchange="CFG.prompts[${i}].persona=this.value">${esc(p.persona||'')}</textarea></div>
   <div style="margin:6px 0 2px"><span class="lab">替换规则 —— 拼装完 System 后依序执行:左框文本被整体替换为右框文本(右框留空即删除)。不改源文件即可做删协议、改措辞、A/B 消融等变体。</span></div>
   ${reprows}
   <div class="frow"><button class="sec fx" onclick="(CFG.prompts[${i}].replacements=CFG.prompts[${i}].replacements||[]).push(['','']);drawPr()">+ 添加规则</button></div>
   <div class="frow" style="margin-top:6px">
    <span class="lab fx">预览用模拟消息</span><input id="pv_in_${i}" placeholder="模拟最近一条玩家消息,用于触发世界书关键词(如:Jill Dana)">
    <button class="sec fx" onclick="previewPr(${i})">预览拼装结果</button><span class="hint fx" id="pv_n_${i}"></span></div>
   <textarea id="pv_out_${i}" readonly style="display:none;height:220px;font-family:Consolas,monospace;font-size:12px"></textarea>`;
  }
  d.innerHTML=head+body;box.appendChild(d);
 });
}

const CARD_TPL={"name":"","description":"","language":"zh-Hans","summary":"","world_book":[],"cg_book":[],"pre_text":"","post_text":"","is_anonymous":false,"banned_words":[],"pre_prompt":"","cover":null,"cover_tiny":"","opening_statement":"","suggested_questions":[],"suggested_questions_after_answer":{"enabled":true},"bg_image":"","bg_mobile":"","category":0,"builtInCss":"","mod_permission":4,"shortcut_commands":[],"is_available_not_public":true,"preset_type":1,"preset_chats":[],"tags":[],"type":1,"bgm":{"tracks":[],"autoplay":true},"default_sent_message_count":4};
function importCard(i){
 const inp=document.createElement('input');inp.type='file';inp.accept='.json,application/json';
 inp.onchange=async()=>{
  const f=inp.files[0];if(!f)return;
  let data;try{data=JSON.parse(await f.text());}catch(e){return alert('JSON 解析失败: '+e);}
  const p=CFG.prompts[i];const base=data.pre_prompt||'';const wb=data.world_book||[];
  if(!base&&!wb.length)return alert('该文件里没有 pre_prompt 或 world_book 字段');
  if(base){const fp=`assets/import_${p.id}_prompt.md`;await post('/api/file',{path:fp,content:base});p.base_prompt_file=fp;}
  if(wb.length){const fp=`assets/import_${p.id}_worldbook.json`;await post('/api/file',{path:fp,content:JSON.stringify({world_book:wb},null,1)});p.worldbook_file=fp;}
  if(!p.name&&data.name)p.name=data.name;
  await post('/api/config',CFG);drawPr();alert(`已导入:pre_prompt ${base.length} 字符,世界书 ${wb.length} 条(已写入 assets/ 并保存配置)`);
 };
 inp.click();
}
async function exportCard(i){
 const p=CFG.prompts[i];
 let base='';if(p.base_prompt_file){const r=await fetch('/api/file?path='+encodeURIComponent(p.base_prompt_file)).then(response=>response.json());base=r.content||'';}
 let wb=[];if(p.worldbook_file){const r=await fetch('/api/file?path='+encodeURIComponent(p.worldbook_file)).then(response=>response.json());try{wb=(JSON.parse(r.content)||{}).world_book||[];}catch(e){}}
 const card={...CARD_TPL,name:p.name||p.id,pre_prompt:base,world_book:wb};
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(card,null,1)],{type:'application/json'}));a.download=(p.name||p.id)+'.json';a.click();URL.revokeObjectURL(a.href);
}
async function previewPr(i){
 const r=await post('/api/preview',{prompt:CFG.prompts[i],sample:$('pv_in_'+i).value});
 const out=$('pv_out_'+i),n=$('pv_n_'+i);
 if(!r.ok){n.textContent='✗ '+r.error;return;}
 out.style.display='block';out.value=r.system;n.textContent=r.chars+' 字符';
}
function addPr(){const id='p'+(CFG.prompts.length+1);CFG.prompts.push({id,name:'',base_prompt_file:'',worldbook_file:'',persona:'',scan_depth:10,replacements:[]});PR_OPEN[id]=true;drawPr();}
function prRename(i,v){
 const old=CFG.prompts[i].id;v=v.trim();
 if(!v||v==old)return;
 if(CFG.prompts.some((p,j)=>j!=i&&p.id==v)){alert('档案 id「'+v+'」已存在');drawPr();return;}
 CFG.prompts[i].id=v;
 let n=0;for(const s of CFG.sessions)if(s.prompt==old){s.prompt=v;n++;}
 for(const s of S)if(s.prompt==old)s.prompt=v;
 PR_OPEN[v]=PR_OPEN[old];delete PR_OPEN[old];drawPr();
 if(n)alert(n+' 张卡片已跟随改为档案「'+v+'」(点「保存配置」生效)');
}
async function saveCfg(){const r=await post('/api/config',CFG);alert(r.ok?'已保存':'保存失败: '+r.error);refresh();}

let FPATH=null;
async function editFile(path){
 if(!path)return alert('先填文件路径');
 FILE_RETURN_FOCUS=document.activeElement;
 FPATH=path;
 const r=await fetch('/api/file?path='+encodeURIComponent(path)).then(response=>response.json());
 if(!r.ok)return alert(r.error);
 $('fname').textContent=path;$('ftext').value=r.content;$('feditor').style.display='block';requestAnimationFrame(()=>$('ftext').focus());
}
function closeFileEditor(){
 $('feditor').style.display='none';
 const target=FILE_RETURN_FOCUS;FILE_RETURN_FOCUS=null;
 requestAnimationFrame(()=>{if(target?.isConnected)target.focus();});
}
async function saveFile(){const r=await post('/api/file',{path:FPATH,content:$('ftext').value});alert(r.ok?'已保存':'失败: '+r.error);}
