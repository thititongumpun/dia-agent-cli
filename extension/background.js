// Thin relay: page logic lives in the CLI, so this file rarely needs reloading in Dia.
import { TOKEN, PORT } from './config.js'; // written by `diactl setup`

const BRIDGE = `http://127.0.0.1:${PORT}`;
const headers = { 'content-type': 'application/json', 'x-dia-token': TOKEN };
const attached = new Map(); // tabId -> Promise, so parallel commands attach once
const dialogs = new Map(); // tabId -> { accept, seen }
const shown = new Map(); // windowId -> the tab the owner is looking at

// In a tab borrowed from the owner, act only around a command; the rest of the time it is theirs.
const owned = new Set();
const lastCommand = new Map(); // tabId -> ms
const driving = (tabId) => attached.has(tabId) && (owned.has(tabId) || Date.now() - lastCommand.get(tabId) < 1500);
function touch(tabId, mine) {
  lastCommand.set(tabId, Date.now());
  if (mine) owned.add(tabId);
}

const cdp = (tabId, method, params = {}) => chrome.debugger.sendCommand({ tabId }, method, params);

function attach(tabId) {
  if (!attached.has(tabId)) {
    const p = (async () => {
      try {
        await chrome.debugger.attach({ tabId }, '1.3');
      } catch (e) {
        // Still ours after a worker restart; if it is not, the next command fails by itself.
        if (!/already attached/i.test(e.message)) throw e;
      }
      await cdp(tabId, 'Page.enable'); // needed for dialog events
      await cdp(tabId, 'Emulation.setFocusEmulationEnabled', { enabled: true }); // no background throttling
    })();
    attached.set(tabId, p);
    p.catch(() => attached.delete(tabId));
  }
  return attached.get(tabId);
}
chrome.debugger.onDetach.addListener(({ tabId }) => attached.delete(tabId));

// An open dialog blocks every command on the page, so answer it at once.
chrome.debugger.onEvent.addListener(({ tabId }, method, params) => {
  if (method !== 'Page.javascriptDialogOpening' || !driving(tabId)) return;
  const d = dialogs.get(tabId) || { accept: false, seen: [] };
  dialogs.set(tabId, d);
  const accept = d.accept || params.type === 'alert' || params.type === 'beforeunload';
  d.seen.push({ type: params.type, message: params.message, accepted: accept });
  cdp(tabId, 'Page.handleJavaScriptDialog', { accept }).catch(() => {});
});

// A page the agent drives may open a tab in front: put the owner's tab back.
// tab.openerTabId is no use here: Chrome sets it to the tab in front, not to the page that opened it.
const openedBy = new Map(); // tabId -> the agent tab that opened it
const before = new Map(); // windowId -> the tab shown before the current one
const restore = (windowId, tabId) => {
  openedBy.get(tabId).restored = true;
  const back = before.get(windowId);
  // No tab to go back to: the page opened a window of its own, so take that out of the way.
  (back ? chrome.tabs.update(back, { active: true }) : chrome.windows.update(windowId, { state: 'minimized' })).catch(() => {});
};
chrome.webNavigation.onCreatedNavigationTarget.addListener(({ sourceTabId, tabId }) => {
  if (!driving(sourceTabId)) return;
  openedBy.set(tabId, { from: sourceTabId });
  for (const [windowId, id] of shown) if (id === tabId) restore(windowId, tabId);
});
chrome.tabs.onActivated.addListener(({ tabId, windowId }) => {
  if (shown.get(windowId) !== tabId) before.set(windowId, shown.get(windowId));
  shown.set(windowId, tabId);
  const o = openedBy.get(tabId);
  if (o && !o.restored) restore(windowId, tabId); // only once: later the owner may open it
});
chrome.tabs.onRemoved.addListener((tabId) => [openedBy, owned, lastCommand, dialogs].forEach((m) => m.delete(tabId)));
chrome.tabs.query({ active: true }).then((tabs) => tabs.forEach((t) => shown.set(t.windowId, t.id)));

const ops = {
  async tabs() {
    return (await chrome.tabs.query({})).map(({ id, active, title, url }) =>
      ({ id, active, title, url, openedBy: openedBy.get(id)?.from }));
  },
  async open() {
    return { id: (await chrome.tabs.create({ url: 'about:blank', active: false })).id };
  },
  async close({ tabId }) {
    await chrome.tabs.remove(tabId);
  },
  async detach({ tabId }) {
    [dialogs, owned, lastCommand].forEach((m) => m.delete(tabId));
    // onDetach does not fire for our own detach.
    if (attached.delete(tabId)) await chrome.debugger.detach({ tabId });
  },
  async cdp({ tabId, mine, method, params }) {
    touch(tabId, mine);
    await attach(tabId);
    try {
      return await cdp(tabId, method, params);
    } finally {
      touch(tabId, mine); // a slow command keeps the tab ours until it ends
    }
  },
  // Returns the dialogs answered since the last call and sets the answer for the next ones.
  async dialogs({ tabId, mine, accept }) {
    touch(tabId, mine);
    const seen = dialogs.get(tabId)?.seen || [];
    dialogs.set(tabId, { accept: !!accept, seen: [] });
    return seen;
  },
};

async function handle({ id, op, args }) {
  let out;
  try {
    if (!Object.hasOwn(ops, op)) throw new Error(`the extension does not know "${op}": reload it in chrome://extensions`);
    out = { id, ok: true, result: await ops[op](args) };
  } catch (e) {
    out = { id, ok: false, error: String(e?.message || e) };
  }
  await fetch(BRIDGE + '/result', { method: 'POST', headers, body: JSON.stringify(out) }).catch(() => {});
}

let polling = false;
async function poll() {
  if (polling) return;
  polling = true;
  // An MV3 worker is suspended after 30 s without a chrome.* call; a pending fetch does not count.
  const beat = setInterval(() => chrome.runtime.getPlatformInfo(() => {}), 20000);
  try {
    for (;;) {
      const res = await fetch(BRIDGE + '/poll', { method: 'POST', headers, cache: 'no-store' });
      if (res.status === 200) handle(await res.json());
      else if (res.status !== 204) throw new Error('relay answered ' + res.status);
    }
  } catch {
    // Relay is not running: retry below, or on the alarm if the worker was suspended.
  } finally {
    clearInterval(beat);
    polling = false;
    setTimeout(poll, 2000);
  }
}
chrome.alarms.create('poll', { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(poll);
chrome.runtime.onStartup.addListener(poll);
chrome.runtime.onInstalled.addListener(poll);
poll();
