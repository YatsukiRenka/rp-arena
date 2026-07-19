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
 if(event.key!='Escape')return;
 if($('feditor').style.display=='block')$('feditor').style.display='none';
 else if($('settings').style.display=='block')closeSettings();
});

syncSidebarForViewport();
applyTheme(localStorage.getItem('rpa_theme')||'light');
refresh();
