// SPDX-License-Identifier: AGPL-3.0-only
import {$} from '@rpa/api';
import {attachStateView, refresh} from '@rpa/state';
import {applyGrid, drawProfileSelector, render} from '@rpa/render';
import {bindSessionEvents} from '@rpa/sessions';
import {activeDialog, bindSettingsEvents, closeFileEditor, closeSettings, openSettings, tab, trapDialogFocus} from '@rpa/settings';
import {applyTheme, bindAboutEvents} from '@rpa/about';

let gridResizeFrame = 0;

addEventListener('resize', () => {
 cancelAnimationFrame(gridResizeFrame);
 gridResizeFrame = requestAnimationFrame(applyGrid);
});

document.addEventListener('keydown', event => {
 const dialog = activeDialog();
 if (event.key === 'Escape') {
  if (dialog === $('feditor')) closeFileEditor();
  else if (dialog === $('settings')) closeSettings();
  return;
 }
 const currentTab = event.target.closest?.('.tab');
 if (dialog === $('settings') && currentTab && ['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
  const tabs = [...document.querySelectorAll('.tab')];
  let index = tabs.indexOf(currentTab);
  if (event.key === 'Home') index = 0;
  else if (event.key === 'End') index = tabs.length - 1;
  else index = (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
  event.preventDefault();
  tab(tabs[index].dataset.tab, true);
  return;
 }
 if (event.key === 'Tab' && dialog) trapDialogFocus(event, dialog);
});

attachStateView({drawProfileSelector, render});
bindSessionEvents();
bindSettingsEvents();
bindAboutEvents({openSettings});
applyTheme(localStorage.getItem('rpa_theme') || 'light');
refresh();
