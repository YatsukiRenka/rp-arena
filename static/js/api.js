// SPDX-License-Identifier: AGPL-3.0-only
export const $ = id => document.getElementById(id);

export async function post(url, body) {
 const response = await fetch(url, {
  method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify(body),
 });
 return response.json();
}
