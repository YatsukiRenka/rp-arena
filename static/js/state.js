// SPDX-License-Identifier: AGPL-3.0-only
let S=[],CFG=null,PROFS=null,DEFERRED_REFRESH=false,ADD_CARD_PENDING=false;
const ACTIVE_SENDS=new Map();

async function refresh(){
 const [freshS,freshCFG,freshPROFS]=await Promise.all([
  fetch('/api/sessions').then(response=>response.json()),
  fetch('/api/config').then(response=>response.json()),
  fetch('/api/profiles').then(response=>response.json()),
 ]);
 CFG=freshCFG;PROFS=freshPROFS;drawProfSel();
 if(ACTIVE_SENDS.size&&$('grid').children.length){DEFERRED_REFRESH=true;return;}
 S=freshS;render();
}

function flushDeferredRefresh(){
 if(ACTIVE_SENDS.size||!DEFERRED_REFRESH)return;
 DEFERRED_REFRESH=false;setTimeout(()=>refresh(),0);
}

function drawProfSel(){
 const el=$('profSel');if(!el||!PROFS)return;
 el.innerHTML=PROFS.list.map(name=>`<option ${name==PROFS.current?'selected':''}>${esc(name)}</option>`).join('');
}
