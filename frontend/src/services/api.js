/**
 * FortniteAI Editor — API Service
 */
const API_BASE = 'http://localhost:8000/api';
const WS_BASE = 'ws://localhost:8000';

function getAuthToken() {
  return localStorage.getItem('fortnite_ai_token') || '';
}

function setAuthToken(token) {
  if (token) {
    localStorage.setItem('fortnite_ai_token', token);
  } else {
    localStorage.removeItem('fortnite_ai_token');
  }
}

function clearStoredAuth() {
  setAuthToken('');
  localStorage.removeItem('fortnite_ai_user');
}

async function request(path, options = {}) {
  const token = getAuthToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }

  if (!res.ok) {
    const detail = data?.detail || data?.message || `Request failed (${res.status})`;
    if (res.status === 401) {
      clearStoredAuth();
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('fortnite-auth-expired', {
          detail: detail,
        }));
      }
    }
    throw new Error(detail);
  }

  return data ?? {};
}

const api = {
  authToken: getAuthToken,

  clearAuth() {
    clearStoredAuth();
  },

  // Health
  async health() {
    return request('/health');
  },

  // Accounts
  async signup(username, password) {
    const form = new FormData();
    form.append('username', username);
    form.append('password', password);
    const data = await request('/accounts/signup', { method: 'POST', body: form });
    setAuthToken(data.token);
    localStorage.setItem('fortnite_ai_user', data.username);
    return data;
  },

  async login(username, password) {
    const form = new FormData();
    form.append('username', username);
    form.append('password', password);
    const data = await request('/accounts/login', { method: 'POST', body: form });
    setAuthToken(data.token);
    localStorage.setItem('fortnite_ai_user', data.username);
    return data;
  },

  async myProjects() {
    return request('/accounts/me/projects');
  },

  // Projects
  async createProject(name) {
    const form = new FormData();
    form.append('name', name);
    return request('/projects', { method: 'POST', body: form });
  },

  async listProjects() {
    return request('/projects');
  },

  async getProject(id) {
    return request(`/projects/${id}`);
  },

  async deleteProject(id) {
    return request(`/projects/${id}`, { method: 'DELETE' });
  },

  // Uploads
  async uploadStyleVideo(projectId, file) {
    const form = new FormData();
    form.append('file', file);
    return request(`/projects/${projectId}/style-videos`, {
      method: 'POST', body: form,
    });
  },

  async uploadRawFootage(projectId, file) {
    const form = new FormData();
    form.append('file', file);
    return request(`/projects/${projectId}/raw-footage`, {
      method: 'POST', body: form,
    });
  },

  async uploadMusic(projectId, file) {
    const form = new FormData();
    form.append('file', file);
    return request(`/projects/${projectId}/music`, {
      method: 'POST', body: form,
    });
  },

  // URL imports
  async importStyleVideoUrl(projectId, url) {
    const form = new FormData();
    form.append('url', url);
    return request(`/projects/${projectId}/style-videos/url`, { method: 'POST', body: form });
  },

  async importRawFootageUrl(projectId, url) {
    const form = new FormData();
    form.append('url', url);
    return request(`/projects/${projectId}/raw-footage/url`, { method: 'POST', body: form });
  },

  // Actions
  async analyzeStyle(projectId) {
    return request(`/projects/${projectId}/analyze-style`, {
      method: 'POST',
    });
  },

  async generateEdit(projectId, targetDuration = null, customInstructions = null) {
    const params = new URLSearchParams();
    if (targetDuration) params.append('target_duration', targetDuration);
    if (customInstructions) params.append('custom_instructions', customInstructions);
    const query = params.toString() ? `?${params.toString()}` : '';
    return request(`/projects/${projectId}/generate${query}`, {
      method: 'POST',
    });
  },

  // Download
  getDownloadUrl(projectId) {
    return `${API_BASE}/projects/${projectId}/download`;
  },

  async downloadProject(projectId) {
    const token = getAuthToken();
    const headers = new Headers();
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
    const res = await fetch(`${API_BASE}/projects/${projectId}/download`, {
      method: 'GET',
      headers,
    });
    if (!res.ok) {
      let msg = `Download failed (${res.status})`;
      try {
        const data = await res.json();
        msg = data?.detail || msg;
      } catch {
      }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const disposition = res.headers.get('content-disposition') || '';
    const match = disposition.match(/filename\*?=(?:UTF-8''|"?)([^";]+)/i);
    const filename = match ? decodeURIComponent(match[1].replace(/"/g, '').trim()) : null;
    return { blob, filename };
  },

  // Thumbnail
  getThumbnailUrl(projectId, type, index = 0) {
    return `${API_BASE}/projects/${projectId}/thumbnail/${type}/${index}`;
  },

  // WebSocket
  connectProgress(projectId, onMessage) {
    const ws = new WebSocket(`${WS_BASE}/ws/${projectId}`);
    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);
      onMessage(data);
    };
    ws.onerror = (err) => console.error('WS error:', err);
    return ws;
  },
};

export default api;
