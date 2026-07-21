// SPDX-License-Identifier: AGPL-3.0-only
function esc(s){return String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;')
 .replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');}
function textLen(s){return [...String(s||'')].length;}
function estTokens(s){return Math.ceil(textLen(s)/2);}
function safeHref(raw){
 try{const u=new URL(String(raw).trim());return u.protocol=='http:'||u.protocol=='https:'?u.href:null;}
 catch(e){return null;}}
function inlineMd(value){
 const stash=[];
 const hold=html=>`\uE000${stash.push(html)-1}\uE001`;
 let text=String(value??'').replace(/[\uE000\uE001]/g,'');
 text=text.replace(/`([^`\n]+)`/g,(_,code)=>hold(`<code>${esc(code)}</code>`));
 text=text.replace(/\[([^\]\n]+)\]\((https?:\/\/[^)\s]+)\)/gi,(all,label,href)=>{
  const safe=safeHref(href);
  return safe?hold(`<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>`):all;});
 text=text.replace(/<(https?:\/\/[^>\s]+)>/gi,(all,href)=>{
  const safe=safeHref(href);
  return safe?hold(`<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer">${esc(href)}</a>`):all;});
 text=esc(text);
 text=text.replace(/~~([^~\n]+)~~/g,'<del>$1</del>');
 text=text.replace(/\*\*\*([^*\n]+)\*\*\*/g,'<strong><em>$1</em></strong>');
 text=text.replace(/\*\*([^*\n]+)\*\*/g,'<strong>$1</strong>');
 text=text.replace(/(^|[^\w*])\*([^*\n]+)\*(?![\w*])/g,'$1<em>$2</em>');
 return text.replace(/\uE000(\d+)\uE001/g,(_,i)=>stash[Number(i)]||'');}
function md(value){
 const lines=String(value??'').replace(/\r\n?/g,'\n').split('\n');
 let out='',inCode=false,code=[];
 const flushCode=()=>{out+=`<pre><code>${esc(code.join('\n'))}</code></pre>`;code=[];};
 for(const line of lines){
  if(/^\s*```/.test(line)){if(inCode){flushCode();inCode=false;}else inCode=true;continue;}
  if(inCode){code.push(line);continue;}
  let m;
  if(!line.trim()){out+='<div class="mdblank"></div>';continue;}
  if((m=line.match(/^(#{1,6})\s+(.+)$/))){
   const level=m[1].length;out+=`<div class="mdh mdh${level}">${inlineMd(m[2])}</div>`;
  }else if(/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)){
   out+='<hr>';
  }else if((m=line.match(/^\s*>\s?(.*)$/))){
   out+=`<blockquote>${inlineMd(m[1])}</blockquote>`;
  }else if((m=line.match(/^(\s*)[-+*]\s+(.+)$/))){
   const pad=Math.min(m[1].replace(/\t/g,'    ').length,12)*12;
   out+=`<div class="mdli" style="padding-left:${pad}px"><span class="mdmark">•</span><span>${inlineMd(m[2])}</span></div>`;
  }else if((m=line.match(/^(\s*)(\d+)[.)]\s+(.+)$/))){
   const pad=Math.min(m[1].replace(/\t/g,'    ').length,12)*12;
   out+=`<div class="mdli" style="padding-left:${pad}px"><span class="mdmark">${m[2]}.</span><span>${inlineMd(m[3])}</span></div>`;
  }else out+=`<div class="mdline">${inlineMd(line)}</div>`;
 }
 if(inCode)flushCode();
 return out;
}

function chModels(chId){const ch=CFG.channels.find(c=>c.id==chId);return (ch&&ch.models)||[];}
function savedCardH(){return (((CFG&&CFG.ui)||{}).card_height)||540;}
function cardH(){
 const preferred=savedCardH();
 if(window.innerWidth<744)return preferred;
 const dock=document.querySelector('.broadcast-dock');
 const dockH=Math.max(dock?dock.offsetHeight:0,62);
 const twoRowFit=Math.floor((window.innerHeight-dockH-52)/2);
 return Math.max(220,Math.min(preferred,twoRowFit));}
function applyGrid(){
 const g=$('grid');if(!g)return;
 const requested=Number((((CFG||{}).ui||{}).columns)||0);
 const width=Math.max(g.clientWidth||window.innerWidth||360,280);
 const style=getComputedStyle(g);
 const available=Math.max(Math.min(width,1920)-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight),240);
 const autoMin=available>=1280?400:320;
 const autoFit=Math.max(1,Math.floor((available+12)/(autoMin+12)));
 const denseFit=Math.max(1,Math.floor((available+12)/(300+12)));
 const itemCount=Math.max(1,S.length+1);
 const cols=requested>0?Math.min(requested,denseFit):Math.min(autoFit,itemCount);
 g.style.gridTemplateColumns=`repeat(${cols},minmax(0,1fr))`;
 const h=cardH();
 for(const el of g.querySelectorAll('.card,#addcard')){
  el.style.height=h+'px';
  if(el.classList.contains('card'))el.classList.toggle('compact-card',h<360);
 }}

function messageFootHtml(s,m,k){
 const u=m.meta&&m.meta.usage;
 let foot=`<div class="mfoot"><button class="mcopy" title="复制原文" aria-label="复制这条消息" onclick="copyMsg('${s.id}',${k},this)"><svg class="icon"><use href="#i-copy"/></svg></button><span style="flex:1"></span>`;
 if(m.role!='user'){
  const tok=u?(u.in+u.out+(u.think||0))+' tok':'~'+estTokens(m.content)+' tok';
  const ms=m.meta&&m.meta.ms!=null?' · '+(m.meta.ms/1000).toFixed(1)+'s':'';
  foot+=`<span class="mmeta" title="点击查看明细" onclick="metaPop('${s.id}',${k},this)">${tok}${ms}</span>`;
 }
 return foot+'</div>';}
function messageHtml(s,m,k){return `<div class="${m.role=='user'?'u':'a'}"><div class="markdown">${md(m.content)}</div>${messageFootHtml(s,m,k)}</div>`;}

function cardHtml(s,i){
 const models=[...new Set([s.model,...chModels(s.channel)].filter(Boolean))];
 const ch=CFG.channels.find(c=>c.id==s.channel);
 const title=[ch&&(ch.name||ch.id),s.model].filter(Boolean).join(' · ')||'未配置模型';
 let h=`<div class="chead">
  <div class="card-identity"><span class="cid">#${esc(s.id)}</span><span class="card-title" title="${esc(title)}">${esc(title)}</span></div>
  <div class="card-actions" aria-label="会话 #${esc(s.id)} 工具">
   <button class="sec" title="撤销一轮" aria-label="撤销会话 #${esc(s.id)} 最近一轮" onclick="undo('${s.id}')"><svg class="icon"><use href="#i-undo"/></svg></button>
   <button class="sec" title="清空历史" aria-label="清空会话 #${esc(s.id)} 历史" onclick="resetS('${s.id}')"><svg class="icon"><use href="#i-reset"/></svg></button>
   <button class="sec" title="生成参数" aria-label="设置会话 #${esc(s.id)} 参数" onclick="openParams('${s.id}')"><svg class="icon"><use href="#i-sliders"/></svg></button>
   <button class="warn" title="删除会话" aria-label="删除会话 #${esc(s.id)}" onclick="delCard('${s.id}')"><svg class="icon"><use href="#i-trash"/></svg></button>
  </div>
  <div class="card-selectors">
   <select title="渠道" aria-label="会话 #${esc(s.id)} 渠道" onchange="cardSet(${i},'channel',this.value)">
    ${CFG.channels.some(c=>c.id==s.channel)?'':`<option value="${esc(s.channel)}" selected>⚠ ${esc(s.channel)}（失效）</option>`}
    ${CFG.channels.map(c=>`<option value="${esc(c.id)}" ${s.channel==c.id?'selected':''}>${esc(c.name||c.id)}</option>`).join('')}</select>
   <select title="模型" aria-label="会话 #${esc(s.id)} 模型" onchange="cardSet(${i},'model',this.value)">
    ${models.map(m=>`<option value="${esc(m)}" ${s.model==m?'selected':''}>${esc(m)}</option>`).join('')}</select>
   <select title="提示词" aria-label="会话 #${esc(s.id)} 提示词" onchange="cardSet(${i},'prompt',this.value)">
    ${CFG.prompts.map(p=>`<option value="${esc(p.id)}" ${s.prompt==p.id?'selected':''}>${esc(p.name||p.id)}</option>`).join('')}</select>
  </div>
 </div><div class="hist" id="h_${s.id}" aria-label="会话 #${esc(s.id)} 消息记录">`;
 s.messages.forEach((m,k)=>{h+=messageHtml(s,m,k);});
 if(!s.messages.length&&!s.err)h+=`<div class="empty-history"><svg class="icon"><use href="#i-bubble"/></svg><b>等待第一条消息</b><span>独立输入，或使用页面底部群发与全部模型同时开始。</span></div>`;
 if(s.err)h+=`<div class="a err">${esc(s.err)}</div>`;
 h+=`</div><div class="row"><textarea id="in_${s.id}" rows="1" aria-label="会话 #${esc(s.id)} 输入" placeholder="输入消息…" oninput="fitComposer(this)" onkeydown="cardKeydown(event,'${s.id}')"></textarea><button id="send_${s.id}" class="send-button" title="发送（⌘↵）" aria-label="发送到会话 #${esc(s.id)}" onclick="sendOrStop('${s.id}')"><svg class="icon"><use href="#i-send"/></svg></button></div>`;
 return h;}

function createCardElement(s,i,draft=''){
 const c=document.createElement('article');c.className='card';c.id='c_'+s.id;c.style.height=cardH()+'px';c.setAttribute('aria-label','会话 #'+s.id);
 c.innerHTML=cardHtml(s,i);
 const input=c.querySelector('.row textarea');if(draft&&input)input.value=draft;
 const hist=c.querySelector('.hist');hist.scrollTop=hist.scrollHeight;
 return c;}
function createAddCard(){
 const add=document.createElement('div');add.id='addcard';add.style.height=cardH()+'px';add.tabIndex=0;add.setAttribute('role','button');add.setAttribute('aria-label','添加会话');
 add.innerHTML='<span class="add-icon"><svg class="icon"><use href="#i-plus"/></svg></span><span class="add-title">添加会话</span><span class="add-subtitle">创建一个独立模型对话</span>';
 add.onclick=addCard;add.onkeydown=e=>{if(e.key=='Enter'||e.key==' '){e.preventDefault();addCard();}};
 return add;}
function updateSessionCount(){if($('sessionCount'))$('sessionCount').textContent=S.length+' 个会话';}
function render(){
 const y=window.scrollY;
 const drafts={};for(const s of S){const ta=$('in_'+s.id);if(ta)drafts[s.id]=ta.value;}
 const g=$('grid');g.innerHTML='';
 S.forEach((s,i)=>g.appendChild(createCardElement(s,i,drafts[s.id]||'')));
 g.appendChild(createAddCard());updateSessionCount();applyGrid();window.scrollTo(0,y);}
function renderCard(i){
 const s=S[i];const c=$('c_'+s.id);if(!c)return;
 const draft=$('in_'+s.id)?.value||'';
 c.innerHTML=cardHtml(s,i);if(draft)$('in_'+s.id).value=draft;
 const hist=c.querySelector('.hist');hist.scrollTop=hist.scrollHeight;c.classList.toggle('compact-card',cardH()<360);}
function cardKeydown(e,id){if(e.key=='Enter'&&(e.metaKey||e.ctrlKey)){e.preventDefault();sendOrStop(id);}}
function fitComposer(el){el.style.height='auto';el.style.height=Math.min(el.scrollHeight,96)+'px';}
