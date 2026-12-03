import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function readJson(rel) {
  return JSON.parse(fs.readFileSync(path.join(root, rel), 'utf8'));
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

const manifest = readJson('manifest.json');
for (const field of ['display_name', 'js', 'css', 'author', 'version', 'description']) {
  assert(typeof manifest[field] === 'string' && manifest[field].length > 0, `manifest.${field} must be a non-empty string`);
}

const en = readJson('i18n/en.json');
const zh = readJson('i18n/zh-CN.json');
const enKeys = Object.keys(en).sort();
const zhKeys = Object.keys(zh).sort();
assert(JSON.stringify(enKeys) === JSON.stringify(zhKeys), 'i18n en/zh-CN keys must match');

const config = readJson('config.example.json');
for (const field of ['compactMode', 'debugMode', 'panelWidth', 'confirmDestructive', 'language']) {
  assert(Object.prototype.hasOwnProperty.call(config.settings, field), `config example missing settings.${field}`);
}

const css = fs.readFileSync(path.join(root, 'style.css'), 'utf8');
const openBraces = (css.match(/{/g) || []).length;
const closeBraces = (css.match(/}/g) || []).length;
assert(openBraces === closeBraces, `CSS braces unbalanced: ${openBraces} open vs ${closeBraces} close`);

const index = fs.readFileSync(path.join(root, 'index.js'), 'utf8');
assert(!index.includes('innerHTML'), 'index.js must not use innerHTML');
assert(index.includes('extensionSettings'), 'index.js should persist under extensionSettings');

console.log('validation passed:', enKeys.length, 'i18n keys,', openBraces, 'CSS rules pairs');
