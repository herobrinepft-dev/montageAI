// Pont entre l'interface et le moteur Python (HTTP local + Server-Sent Events + liaisons TkWebView)
export const TOKEN = new URLSearchParams(location.search).get('t') || '';

export async function call(method, params = {}) {
  const r = await fetch('/api/call', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Token': TOKEN },
    body: JSON.stringify({ method, params }),
  });
  const j = await r.json();
  if (!j.ok) throw new Error(j.error || 'Erreur');
  return j.result;
}

export function events(handler, onStatus) {
  let es;
  const connect = () => {
    es = new EventSource('/api/events?t=' + encodeURIComponent(TOKEN));
    es.onopen = () => onStatus && onStatus(true);
    es.onmessage = (e) => { try { handler(JSON.parse(e.data)); } catch (err) { console.error(err); } };
    es.onerror = () => { onStatus && onStatus(false); es.close(); setTimeout(connect, 1500); };
  };
  connect();
}

export const mediaUrl = (id) => `/media/${id}?t=${encodeURIComponent(TOKEN)}`;
export const assetUrl = (id, what, v = '') => `/asset/${id}/${what}?t=${encodeURIComponent(TOKEN)}&v=${encodeURIComponent(v)}`;
export const fileUrl = (path) => `/file?path=${encodeURIComponent(path)}&t=${encodeURIComponent(TOKEN)}&v=${Date.now()}`;

export async function upload(file) {
  const r = await fetch(`/api/upload?name=${encodeURIComponent(file.name)}&t=${encodeURIComponent(TOKEN)}`, { method: 'POST', body: file });
  const j = await r.json();
  if (!j.ok) throw new Error(j.error);
  return j.result;
}

// ---- fenêtre native (TkWebView) ; repli silencieux dans un navigateur
const host = () => typeof window.win_minimize === 'function';
export const win = {
  isNative: host,
  minimize: () => host() && window.win_minimize(),
  maximize: () => host() ? window.win_maximize() : (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()),
  close: () => host() ? window.win_close() : window.close(),
  drag: () => host() && window.win_drag(),
  resizeStart: (edge) => host() && window.win_resize_start(edge),
  resizeMove: () => host() && window.win_resize_move(),
  resizeEnd: () => host() && window.win_resize_end(),
  async dialog(kind, opts = {}) {
    if (typeof window.win_dialog === 'function') {
      const r = await window.win_dialog(kind, opts);
      const v = Array.isArray(r) ? r[0] : r;
      if (v && v.error) throw new Error(v.error);
      return v;
    }
    // Navigateur : saisie manuelle du chemin
    const p = prompt(kind.startsWith('open') ? 'Chemin du fichier (séparez plusieurs fichiers par ;)' : 'Chemin de destination', opts.name || '');
    if (!p) return null;
    return kind === 'open_media' ? p.split(';').map(s => s.trim()).filter(Boolean) : p;
  },
};
