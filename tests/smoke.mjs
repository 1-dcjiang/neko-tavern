import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const code = fs.readFileSync(path.join(root, 'index.js'), 'utf8');

function makeElement(tag) {
  return {
    tagName: tag,
    children: [],
    dataset: {},
    classList: { toggle() {}, add() {}, remove() {}, contains: () => false },
    style: { setProperty() {} },
    append(...nodes) {
      this.children.push(...nodes);
    },
    appendChild(node) {
      this.children.push(node);
    },
    remove() {},
    replaceChildren(...nodes) {
      this.children = [...nodes];
    },
    addEventListener() {},
    setAttribute() {},
    querySelector() {
      return null;
    },
    textContent: '',
    value: '',
    checked: false,
    maxLength: 0,
  };
}

const sandbox = {
  console,
  crypto: globalThis.crypto,
  navigator: { language: 'zh-CN' },
  window: {},
  SillyTavern: {
    getContext: () => ({
      extensionSettings: {},
      saveSettingsDebounced() {},
    }),
  },
  document: {
    readyState: 'complete',
    createElement: makeElement,
    body: { append() {} },
    querySelector: () => null,
    querySelectorAll: () => [],
    getElementById: () => makeElement('section'),
    addEventListener() {},
  },
  URL: globalThis.URL,
  setTimeout,
  clearTimeout,
};

vm.createContext(sandbox);
vm.runInContext(code, sandbox, { filename: 'index.js' });

const ext = sandbox.window.ToolboxExtension;
const internals = ext._internals;

let passed = 0;
function assert(condition, message) {
  if (!condition) throw new Error(message);
  passed += 1;
}

const defaults = {
  compactMode: false,
  debugMode: false,
  panelWidth: 360,
  confirmDestructive: true,
  language: 'auto',
};

const merged = internals.mergeSettings({ panelWidth: 400, unknownKey: 9 }, defaults);
assert(merged.panelWidth === 400, 'mergeSettings should keep known override');
assert(merged.confirmDestructive === true, 'mergeSettings should fill missing defaults');
assert(merged.unknownKey === undefined, 'mergeSettings must not copy unknown keys');

assert(internals.sanitizeText('  a   b\n c ', 5) === 'a b c', 'sanitizeText collapses whitespace');
assert(internals.sanitizeText('1234567890', 3) === '123', 'sanitizeText respects limit');

const entry = internals.createMemoryEntry({ text: '  喜欢猫  ', tag: '  偏好  ', source: ' user ' });
assert(entry.text === '喜欢猫', 'entry text is sanitized');
assert(entry.tag === '偏好', 'entry tag is sanitized');
assert(entry.source === 'user', 'entry source falls back to user');
assert(entry.pinned === false, 'new entry is not pinned');
assert(typeof entry.id === 'string' && entry.id.length > 0, 'entry gets an id');

const entries = [
  { text: '喜欢猫', tag: '偏好', source: 'user' },
  { text: '工作安排', tag: 'todo', source: 'script' },
];
assert(internals.filterEntries(entries, '猫').length === 1, 'filter matches text');
assert(internals.filterEntries(entries, 'todo').length === 1, 'filter matches tag');
assert(internals.filterEntries(entries, '').length === 2, 'empty query returns all');

const messages = [
  { mes: '你好', role: 'user' },
  { mes: '你好呀', role: 'assistant' },
  { mes: '', is_user: true },
];
const stats = internals.countChatStats(messages);
assert(stats.messages === 3, 'stats counts messages');
assert(stats.user === 2, 'stats counts user messages');
assert(stats.assistant === 1, 'stats counts assistant messages');
assert(stats.roughTokens === Math.ceil(7 / 4), 'stats estimates rough tokens');

const normalizedSettings = internals.normalizeSettings({
  settings: { panelWidth: 9999, language: 'fr', compactMode: 'yes', confirmDestructive: 0 },
});
assert(normalizedSettings.panelWidth === 480, 'panelWidth clamps to max');
assert(normalizedSettings.language === 'auto', 'invalid language falls back to auto');
assert(normalizedSettings.compactMode === true, 'compactMode coerces to boolean');
assert(normalizedSettings.confirmDestructive === false, 'confirmDestructive coerces to boolean');

assert(internals.clampPanelWidth(200) === 300, 'clampPanelWidth lower bound');
assert(internals.clampPanelWidth(600) === 480, 'clampPanelWidth upper bound');
assert(internals.clampPanelWidth(355) === 360, 'clampPanelWidth steps by 10');

const validMemory = internals.normalizeMemoryEntry({ text: '  记  ', tag: 't', source: 'script' });
assert(validMemory.text === '记', 'memory entry normalizes text');
assert(validMemory.pinned === false, 'memory entry defaults pinned false');
assert(internals.normalizeMemoryEntry({ text: '  ' }) === null, 'empty memory entry rejected');

const validReply = internals.normalizeQuickReply({ label: 'l', snippet: 's' });
assert(validReply.label === 'l' && validReply.snippet === 's', 'quick reply normalizes');
assert(internals.normalizeQuickReply({ label: '', snippet: 's' }) === null, 'empty reply rejected');

const sorted = internals.sortPinnedFirst([{ pinned: false }, { pinned: true }]);
assert(sorted[0].pinned === true && sorted[1].pinned === false, 'pinned entries sort first');

const state = internals.getState();
assert(Array.isArray(state.memories), 'state exposes memories array');
assert(Array.isArray(state.quickReplies), 'state exposes quick replies array');

ext.open();
ext.close();
ext.toggle();

console.log(`smoke tests passed: ${passed}`);
