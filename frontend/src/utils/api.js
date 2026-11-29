/**
 * api.js — HTTP client for all backend communication
 *
 * SESSION: Backend sets cookie (he_session) on /profile switch.
 *          Browser sends it automatically (credentials: include).
 *          Frontend has zero session logic.
 */
import config from './config';
import { getIdToken } from './auth';

async function apiFetch(path, options = {}) {
  const token = await getIdToken();
  const res = await fetch(`${config.apiUrl}${path}`, {
    ...options,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
      ...options.headers,
    },
  });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

export const api = {
  getState: () => apiFetch('/state'),
  getProfiles: () => apiFetch('/profiles'),
  getSettings: () => apiFetch('/settings'),
  post: (path, body) => apiFetch(path, { method: 'POST', body: JSON.stringify(body) }),
  warmup: () => apiFetch('/warmup', { method: 'POST', body: JSON.stringify({}) }).catch(() => {}),
  switchProfile: (profileId) => apiFetch('/profile', {
    method: 'POST',
    body: JSON.stringify({ profile_id: profileId }),
  }),
  simulate: (event) => apiFetch('/simulate', {
    method: 'POST',
    body: JSON.stringify({ event }),
  }),
  // The only way Open Banking consent is granted: the chat's Allow button and the consent modal.
  consent: (decision) => apiFetch('/consent', {
    method: 'POST',
    body: JSON.stringify({ scope: 'open_banking', decision }),
  }),
  dismiss: (alertId) => apiFetch('/dismiss', {
    method: 'POST',
    body: JSON.stringify({ alert_id: alertId }),
  }),
  search: (query, noBudgetCap) => apiFetch('/search', {
    method: 'POST',
    body: JSON.stringify({ query, no_budget_cap: noBudgetCap || false }),
  }),
  chat: (prompt, history) => apiFetch('/chat', {
    method: 'POST',
    body: JSON.stringify({ prompt, history }),
  }),
};
