// SPDX-License-Identifier: AGPL-3.0-only
let GRID_RESIZE_FRAME=0;
addEventListener('resize',()=>{
 cancelAnimationFrame(GRID_RESIZE_FRAME);
 GRID_RESIZE_FRAME=requestAnimationFrame(()=>{syncSidebarForViewport();applyGrid();});
});

$('bc').addEventListener('keydown',event=>{
 if(event.key=='Enter'&&(event.metaKey||event.ctrlKey)){event.preventDefault();broadcast();}
});
document.addEventListener('keydown',event=>{
 const dialog=activeDialog();
 if(event.key=='Escape'){
  if(dialog===$('feditor'))closeFileEditor();
  else if(dialog===$('settings'))closeSettings();
  return;
 }
 const currentTab=event.target.closest?.('.tab');
 if(dialog===$('settings')&&currentTab&&['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){
  const tabs=[...document.querySelectorAll('.tab')];let index=tabs.indexOf(currentTab);
  if(event.key=='Home')index=0;
  else if(event.key=='End')index=tabs.length-1;
  else index=(index+(event.key=='ArrowRight'?1:-1)+tabs.length)%tabs.length;
  event.preventDefault();tab(tabs[index].dataset.t,true);return;
 }
 if(event.key=='Tab'&&dialog)trapDialogFocus(event,dialog);
});

syncSidebarForViewport();
applyTheme(localStorage.getItem('rpa_theme')||'light');
refresh();
