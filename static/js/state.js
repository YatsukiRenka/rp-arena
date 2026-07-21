// SPDX-License-Identifier: AGPL-3.0-only
export const state = {
 sessions: [],
 config: null,
 profiles: null,
 deferredRefresh: false,
 addCardPending: false,
 activeSends: new Map(),
};

let view = {
 drawProfileSelector() {},
 render() {},
};

export function attachStateView(nextView) {
 view = {...view, ...nextView};
}

export async function refresh() {
 const [sessions, config, profiles] = await Promise.all([
  fetch('/api/sessions').then(response => response.json()),
  fetch('/api/config').then(response => response.json()),
  fetch('/api/profiles').then(response => response.json()),
 ]);
 state.config = config;
 state.profiles = profiles;
 view.drawProfileSelector();
 const grid = document.getElementById('grid');
 if (state.activeSends.size && grid?.children.length) {
  state.deferredRefresh = true;
  return;
 }
 state.sessions = sessions;
 view.render();
}

export function flushDeferredRefresh() {
 if (state.activeSends.size || !state.deferredRefresh) return;
 state.deferredRefresh = false;
 setTimeout(() => refresh(), 0);
}
