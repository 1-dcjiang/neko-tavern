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
    toggleAttribute() {},
    querySelector() {
      return null;
    },
    querySelectorAll() {
      return [];
    },
    textContent: '',
    value: '',
    checked: false,
    maxLength: 0,
  };
}

const subscribedEvents = [];
const sharedSettings = {};
const sandbox = {
  console,
  crypto: globalThis.crypto,
  navigator: { language: 'zh-CN' },
  window: {},
  SillyTavern: {
    getContext: () => ({
      extensionSettings: sharedSettings,
      saveSettingsDebounced() {},
      eventSource: { on: (type) => subscribedEvents.push(type) },
      event_types: {
        MESSAGE_RECEIVED: 1,
        MESSAGE_SENT: 1,
        MESSAGE_DELETED: 1,
        MESSAGE_EDITED: 1,
        MESSAGE_SWIPED: 1,
        CHAT_CHANGED: 1,
        WORLDINFO_UPDATED: 1,
      },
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
  { mes: '系统旁白', is_system: true },
];
const stats = internals.countChatStats(messages);
assert(stats.messages === 4, 'stats counts messages');
assert(stats.user === 2, 'stats counts user messages');
assert(stats.assistant === 1, 'stats counts assistant messages');
assert(stats.system === 1, 'stats counts system messages separately');
assert(stats.roughTokens === 9, 'stats estimates CJK-weighted rough tokens');

assert(internals.estimateTokens('hello world') === Math.ceil(11 / 4), 'estimateTokens counts latin chars / 4');
assert(internals.estimateTokens('你好') === 2, 'estimateTokens counts CJK chars one each');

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

// loadState: duplicate ids are deduped, dirty fields normalized.
sharedSettings.SillyTavernToolbox = {
  settings: { panelWidth: 240, language: 'xx' },
  memories: [
    { id: 'dup', text: '第一条', tag: 'a', source: 'user' },
    { id: 'dup', text: '重复 id', tag: 'b', source: 'script' },
    { text: '  脏数据  ', pinned: 0 },
  ],
  quickReplies: [
    { id: 'r1', label: '回复一', snippet: '内容一' },
    { id: 'r1', label: '重复', snippet: '内容二' },
  ],
};
internals.loadState();
const loaded = internals.getState();
assert(loaded.memories.length === 2, 'duplicate memory ids are deduped');
assert(loaded.memories[0].text === '第一条', 'first duplicate kept');
assert(loaded.memories[1].pinned === false, 'dirty pinned flag coerced to boolean');
assert(loaded.quickReplies.length === 1, 'duplicate reply ids are deduped');
assert(loaded.settings.panelWidth === 300, 'loaded settings clamp width');
assert(loaded.settings.language === 'auto', 'loaded settings fallback language');

// registerEvents subscribes to the expected ST events.
internals.registerEvents();
assert(subscribedEvents.length === 7, `registerEvents subscribes 7 events, got ${subscribedEvents.length}`);
assert(subscribedEvents.every((type) => type), 'every subscription resolves to a registered event type');

// Public API surface works without throwing.
ext.open();
ext.close();
ext.toggle();
const settingsCopy = ext.getSettings();
assert(typeof settingsCopy === 'object' && settingsCopy.language === 'auto', 'getSettings returns a settings copy');

// Inline i18n dictionary must match external JSON in both directions.
const enJson = JSON.parse(fs.readFileSync(path.join(root, 'i18n/en.json'), 'utf8'));
const zhJson = JSON.parse(fs.readFileSync(path.join(root, 'i18n/zh-CN.json'), 'utf8'));
const dictEn = internals.dictionary['en'];
const dictZh = internals.dictionary['zh-CN'];
const dictEnKeys = Object.keys(dictEn).sort();
const dictZhKeys = Object.keys(dictZh).sort();
const enJsonKeys = Object.keys(enJson).sort();
const zhJsonKeys = Object.keys(zhJson).sort();
assert(JSON.stringify(dictEnKeys) === JSON.stringify(enJsonKeys), 'inline en keys match en.json');
assert(JSON.stringify(dictZhKeys) === JSON.stringify(zhJsonKeys), 'inline zh-CN keys match zh-CN.json');
assert(JSON.stringify(enJsonKeys) === JSON.stringify(zhJsonKeys), 'en.json and zh-CN.json keys match');
for (const key of dictEnKeys) {
  assert(typeof dictEn[key] === 'string' && dictEn[key].length > 0, `en dictionary value for ${key} is non-empty`);
  assert(typeof dictZh[key] === 'string' && dictZh[key].length > 0, `zh-CN dictionary value for ${key} is non-empty`);
}

console.log(`smoke tests passed: ${passed}`);
