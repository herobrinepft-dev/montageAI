// État global de l'interface + bus d'événements interne
import { call } from './api.js';
import { debounce, toast } from './util.js';

const listeners = {};
export const store = {
  project: null,
  catalog: null,
  settings: {},
  canUndo: false, canRedo: false, dirty: false,
  duration: 0,
  time: 0,
  playing: false,
  selection: new Set(),
  selectedMedia: null,
  tool: 'select',
  snap: true,
  ripple: false,
  pps: 80,            // pixels par seconde (zoom timeline)
  loop: false,
  jobs: {},

  on(ev, fn) { (listeners[ev] ||= []).push(fn); return () => listeners[ev] = listeners[ev].filter(f => f !== fn); },
  emit(ev, data) { (listeners[ev] || []).forEach(fn => { try { fn(data); } catch (e) { console.error(e); } }); },

  get fps() { return this.project?.settings?.fps || 30; },
  clip(id) { return this.project?.clips?.[id]; },
  media(id) { return this.project?.media?.[id]; },
  track(id) { return this.project?.tracks?.find(t => t.id === id); },
  clipsOn(trackId) { return Object.values(this.project?.clips || {}).filter(c => c.trackId === trackId).sort((a, b) => a.start - b.start); },

  setState(state) {
    this.project = state.project;
    this.canUndo = state.canUndo; this.canRedo = state.canRedo; this.dirty = state.dirty;
    this.duration = state.duration;
    for (const id of [...this.selection]) if (!this.project.clips[id]) this.selection.delete(id);
    this.emit('project', this.project);
  },

  setTime(t, src = 'ui') {
    const fps = this.fps;
    t = Math.max(0, Math.round(t * fps) / fps);
    if (!this.playing) t = Math.min(t, Math.max(this.duration, 0));
    this.time = t;
    this.emit('time', { t, src });
    reportUi();
  },

  select(ids, additive = false) {
    if (!additive) this.selection.clear();
    for (const id of [].concat(ids || [])) {
      if (additive && this.selection.has(id)) this.selection.delete(id); else this.selection.add(id);
    }
    this.emit('selection', this.selection);
    reportUi();
  },

  // Appel API avec gestion d'erreur uniforme
  async run(method, params = {}, { silent = false } = {}) {
    try { return await call(method, params); }
    catch (e) { if (!silent) toast(e.message, 'error', 6000); throw e; }
  },
};

const reportUi = debounce(() => {
  call('report_ui_state', { playhead: store.time, selection: [...store.selection] }).catch(() => {});
}, 350);

window.__store = store;   // débogage
