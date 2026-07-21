// SPDX-License-Identifier: AGPL-3.0-only
async function cardSet(i,key,val){
 CFG.sessions[i][key]=val;S[i][key]=val;
 if(key=='channel'){const ms=chModels(val);if(ms.length){CFG.sessions[i].model=ms[0];S[i].model=ms[0];}}
 await post('/api/config',CFG);renderCard(i);
}

function nextId(){let mx=0;for(const s of CFG.sessions){const n=parseInt(s.id);if(!isNaN(n)&&n>mx)mx=n;}return String(mx+1);}
async function addCard(){
 if(ADD_CARD_PENDING)return;
 const ch=CFG.channels[0];if(!ch)return alert('先在设置里添加渠道');
 const session={id:nextId(),channel:ch.id,model:(ch.models||[])[0]||'',prompt:(CFG.prompts[0]||{}).id||'',params:{temperature:0.8,max_tokens:2000,stream:true}};
 ADD_CARD_PENDING=true;CFG.sessions.push(session);
 const add=$('addcard');add?.classList.add('busy');add?.setAttribute('aria-busy','true');
 try{
  const r=await post('/api/config',CFG);if(r&&r.ok===false)throw new Error(r.error||'保存失败');
  const live={...session,params:{...session.params},messages:[],err:null};S.push(live);
  const card=createCardElement(live,S.length-1),holder=$('addcard');
  if(holder)holder.before(card);else $('grid').appendChild(card);
  updateSessionCount();applyGrid();
 }catch(e){CFG.sessions=CFG.sessions.filter(s=>s.id!=session.id);alert('添加会话失败: '+e);}
 finally{ADD_CARD_PENDING=false;const current=$('addcard');current?.classList.remove('busy');current?.removeAttribute('aria-busy');}
}
async function delCard(id){
 if(!confirm('确认删除卡片 #'+id+'?(对话历史文件保留在 state/ 下)'))return;
 CFG.sessions=CFG.sessions.filter(s=>s.id!=id);
 await post('/api/config',CFG);refresh();
}

function openParams(id){
 const card=$('c_'+id);
 const old=card.querySelector('.pop');if(old){old.remove();return;}
 const s=CFG.sessions.find(x=>x.id==id);const p=s.params||{};
 const d=document.createElement('div');d.className='pop';
 d.innerHTML=`<h4>参数 <span class="hint">#${id}</span></h4>
  <div class="mrow"><span>temperature</span><input id="pp_temp_${id}" type="number" step="0.1" value="${p.temperature??''}"></div>
  <div class="mrow"><span>max_tokens</span><input id="pp_max_${id}" type="number" step="100" value="${p.max_tokens??''}"></div>
  <div class="mrow"><span>流式输出</span><select id="pp_stream_${id}">
   <option value="on" ${p.stream!==false?'selected':''}>开启(默认)</option>
   <option value="off" ${p.stream===false?'selected':''}>关闭</option></select></div>
  <div class="mrow"><span>思维预算</span><select id="pp_think_${id}" onchange="$('pp_tbr_${id}').style.display=this.value=='custom'?'flex':'none'">
   ${[['','不设置(跟随默认)'],['off','关闭思考'],['low','低(≈2k)'],['medium','中(≈8k)'],['high','高(≈16k)'],['custom','自定义 tokens']].map(([v,t])=>`<option value="${v}" ${(p.thinking_mode||'')==v?'selected':''}>${t}</option>`).join('')}</select></div>
  <div class="mrow" id="pp_tbr_${id}" style="display:${p.thinking_mode=='custom'?'flex':'none'}">
   <span>预算 tokens</span><input id="pp_tb_${id}" type="number" step="1024" value="${p.thinking_budget||4096}"></div>
  <div style="display:flex;gap:8px;justify-content:flex-end">
   <button class="sec" onclick="this.closest('.pop').remove()">取消</button>
   <button onclick="saveParams('${id}')">保存</button></div>`;
 card.appendChild(d);
}
async function saveParams(id){
 const s=CFG.sessions.find(x=>x.id==id);s.params=s.params||{};
 const v=k=>$(`pp_${k}_${id}`).value;
 if(v('temp')!=='')s.params.temperature=parseFloat(v('temp'));else delete s.params.temperature;
 if(v('max')!=='')s.params.max_tokens=parseInt(v('max'));else delete s.params.max_tokens;
 s.params.stream=v('stream')!='off';
 const tm=v('think');
 if(tm)s.params.thinking_mode=tm;else delete s.params.thinking_mode;
 if(tm=='custom')s.params.thinking_budget=parseInt(v('tb'))||4096;else delete s.params.thinking_budget;
 delete s.params.context_1m;
 await post('/api/config',CFG);$('c_'+id).querySelector('.pop')?.remove();
}

function setSendButtonState(id,sending){
 const button=$('send_'+id);if(!button)return;
 button.dataset.sending=String(sending);
 button.title=sending?'停止生成':'发送（⌘↵）';
 button.setAttribute('aria-label',sending?'停止会话 #'+id+' 生成':'发送到会话 #'+id);
 button.querySelector('use')?.setAttribute('href',sending?'#i-stop':'#i-send');
}
function stopSend(id){ACTIVE_SENDS.get(id)?.abort();}
function sendOrStop(id){if(ACTIVE_SENDS.has(id))stopSend(id);else send(id);}

async function send(id,text){
 const ta=$('in_'+id);const t=(text!==undefined?text:(ta?.value||'')).trim();
 if(!t||ACTIVE_SENDS.has(id))return;
 const controller=new AbortController();ACTIVE_SENDS.set(id,controller);setSendButtonState(id,true);
 const card=$('c_'+id);card?.classList.add('busy');card?.setAttribute('aria-busy','true');
 const hist=$('h_'+id);
 const ud=document.createElement('div');ud.className='u';ud.innerHTML=`<div class="markdown">${md(t)}</div>`;hist.appendChild(ud);
 const ad=document.createElement('div');ad.className='a live';ad.setAttribute('aria-live','polite');
 const liveBody=document.createElement('div');liveBody.className='markdown';ad.appendChild(liveBody);hist.appendChild(ad);
 hist.scrollTop=hist.scrollHeight;
 if(text===undefined&&ta){ta.value='';fitComposer(ta);}
 let retries=[],fatal=null,stopped=false,doneOk=false,doneMessage=null,res=null,liveText='',paintQueued=false;
 const paint=()=>{paintQueued=false;if(!ad.isConnected)return;liveBody.innerHTML=md(liveText);hist.scrollTop=hist.scrollHeight;};
 const queuePaint=()=>{if(paintQueued)return;paintQueued=true;requestAnimationFrame(paint);};
 try{
  res=await fetch('/api/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id,text:t}),signal:controller.signal});
  if(!res.body)throw new Error('响应正文不可读取');
  const reader=res.body.getReader();const dec=new TextDecoder();let buf='';
  while(true){
   const {done,value}=await reader.read();if(done)break;
   buf+=dec.decode(value,{stream:true});
   let idx;
   while((idx=buf.indexOf('\n\n'))>=0){
    const line=buf.slice(0,idx).trim();buf=buf.slice(idx+2);
    if(!line.startsWith('data:'))continue;
    const d=JSON.parse(line.slice(5));
    if(d.t=='d'){liveText+=d.text;queuePaint();}
    else if(d.t=='retry'){retries.push('重试'+d.n+': '+d.error);liveText+='\n[重试'+d.n+': '+d.error+']\n';queuePaint();}
    else if(d.t=='e')fatal=d.error;
    else if(d.t=='done'){doneOk=true;doneMessage=d.message||null;}
   }
   if(doneOk||fatal)break;
  }
 }catch(e){if(e.name=='AbortError')stopped=true;else fatal='连接中断: '+e;}
 paint();
 ACTIVE_SENDS.delete(id);setSendButtonState(id,false);card?.classList.remove('busy');card?.removeAttribute('aria-busy');ad.classList.remove('live');
 if(stopped){
  ad.classList.add('stopped');liveText+=(liveText?'\n\n':'')+'[已停止生成]';paint();
  if(!ACTIVE_SENDS.size)DEFERRED_REFRESH=false;
  return;
 }
 if(!doneOk&&!fatal)fatal='服务端无有效响应(HTTP '+(res?res.status:'?')+'),详见 logs/ 下日志';
 const i=S.findIndex(x=>x.id==id);
 if(doneOk&&doneMessage&&i>=0){
  S[i].messages=[...(S[i].messages||[]),{role:'user',content:t},doneMessage];
  S[i].err=null;renderCard(i);flushDeferredRefresh();return;
 }
 try{
  const all=await fetch('/api/sessions').then(response=>response.json());
  if(i>=0){S[i]=all.find(x=>x.id==id)||S[i];S[i].err=fatal?('[失败] '+fatal+(retries.length?'\n'+retries.join('\n'):'')):null;renderCard(i);}
 }catch(e){
  if(i>=0)S[i].err='[失败] '+(fatal||'无法刷新会话')+'; '+String(e);
  ad.classList.add('err');liveText+='\n['+(fatal||'无法刷新会话')+']';paint();
 }
 flushDeferredRefresh();
}

function broadcast(){const t=$('bc').value.trim();if(!t)return;for(const s of S)send(s.id,t);$('bc').value='';fitComposer($('bc'));}
async function undo(id){
 await post('/api/undo',{id});
 const all=await fetch('/api/sessions').then(response=>response.json());
 const i=S.findIndex(x=>x.id==id);if(i>=0){S[i]=all.find(x=>x.id==id)||S[i];renderCard(i);}
}
async function resetS(id){if(!confirm('清空 #'+id+' 的对话?'))return;await post('/api/reset',{id});const i=S.findIndex(x=>x.id==id);if(i>=0){S[i].messages=[];S[i].err=null;renderCard(i);}}
async function undoAll(){if(!confirm('对所有卡片撤回最近一轮?'))return;await Promise.all(S.map(s=>post('/api/undo',{id:s.id})));refresh();}
async function resetAll(){if(!confirm('清空所有卡片的对话历史?'))return;await Promise.all(S.map(s=>post('/api/reset',{id:s.id})));refresh();}
function doExport(){
 const d=new Date(),p=n=>String(n).padStart(2,'0');
 const ts=`${d.getFullYear()}${p(d.getMonth()+1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
 const a=document.createElement('a');a.href='/api/export?ts='+ts;document.body.appendChild(a);a.click();a.remove();
}
async function copyMsg(id,k,btn){
 const s=S.find(x=>x.id==id);if(!s)return;
 try{await navigator.clipboard.writeText(s.messages[k].content);}
 catch(e){const ta=document.createElement('textarea');ta.value=s.messages[k].content;document.body.appendChild(ta);ta.select();document.execCommand('copy');ta.remove();}
 const t=btn.textContent;btn.textContent='✓';setTimeout(()=>btn.textContent=t,800);
}
function metaPop(id,k,el){
 const card=$('c_'+id);const old=card.querySelector('.mpop');if(old){old.remove();return;}
 const s=S.find(x=>x.id==id);const m=s.messages[k];const meta=m.meta||{};const u=meta.usage;const lines=[];
 if(u){
  lines.push('输入 tokens: '+u.in,'输出 tokens: '+u.out);
  if(u.think)lines.push('思考 tokens: '+u.think);
  if(u.cache_creation!=null||u.cache_read!=null){lines.push('缓存创建 tokens: '+(u.cache_creation||0),'缓存命中 tokens: '+(u.cache_read||0),'缓存命中率: '+(u.in?((u.cache_read||0)*100/u.in).toFixed(1):'0.0')+'%');}
  lines.push('合计: '+(u.in+u.out+(u.think||0)));
 }else lines.push('输出估算: ~'+estTokens(m.content)+' tok(按字符数/2)');
 if(meta.ms!=null)lines.push('总耗时: '+(meta.ms/1000).toFixed(2)+'s');
 if(meta.first_ms!=null)lines.push('首字延迟: '+(meta.first_ms/1000).toFixed(2)+'s');
 lines.push('正文字符: '+textLen(m.content));
 const d=document.createElement('div');d.className='mpop';d.textContent=lines.join('\n');d.title='点击关闭';
 const r=el.getBoundingClientRect(),cr=card.getBoundingClientRect();
 d.style.top=Math.min(Math.max(34,r.top-cr.top-10),card.clientHeight-140)+'px';
 card.appendChild(d);d.onclick=()=>d.remove();
}
