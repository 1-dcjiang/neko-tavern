import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function readText(rel) {
  return fs.readFileSync(path.join(root, rel), 'utf8');
}

function readJson(rel) {
  return JSON.parse(readText(rel));
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

const version = readText('VERSION.txt').trim();
const manifest = readJson('manifest.json');
const pkg = readJson('package.json');

assert(/^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/.test(version), `VERSION.txt ${version} is not semver`);
assert(manifest.version === version, `manifest.version ${manifest.version} !== VERSION.txt ${version}`);
assert(pkg.version === version, `package.json version ${pkg.version} !== VERSION.txt ${version}`);

for (const field of ['display_name', 'js', 'css', 'author', 'homePage', 'description']) {
  assert(typeof manifest[field] === 'string' && manifest[field].length > 0, `manifest.${field} must be a non-empty string`);
}
assert(manifest.js === 'index.js', 'manifest.js must point to index.js');
assert(manifest.css === 'style.css', 'manifest.css must point to style.css');

const requiredFiles = [
  'README.md',
  'CHANGELOG.md',
  'LICENSE',
  'PLAN.md',
  'config.example.json',
  'docs/guide.md',
  'docs/design.md',
  'i18n/en.json',
  'i18n/zh-CN.json',
];
for (const rel of requiredFiles) {
  assert(fs.existsSync(path.join(root, rel)), `missing required file: ${rel}`);
}

const index = readText('index.js');
assert(!index.includes('innerHTML'), 'index.js must not use innerHTML');
assert(!/\beval\s*\(/.test(index), 'index.js must not use eval()');
assert(!/document\.write\s*\(/.test(index), 'index.js must not use document.write()');
assert(index.includes('textContent'), 'index.js should write user-facing text via textContent');
assert(index.includes('extensionSettings'), 'index.js should persist under extensionSettings');

const en = readJson('i18n/en.json');
const zh = readJson('i18n/zh-CN.json');
const enKeys = Object.keys(en).sort();
const zhKeys = Object.keys(zh).sort();
assert(JSON.stringify(enKeys) === JSON.stringify(zhKeys), 'i18n en/zh-CN keys must match');

const css = readText('style.css');
const openBraces = (css.match(/{/g) || []).length;
const closeBraces = (css.match(/}/g) || []).length;
assert(openBraces === closeBraces, `CSS braces unbalanced: ${openBraces} open vs ${closeBraces} close`);

console.log(`contract passed: v${version}, ${enKeys.length} i18n keys, ${openBraces} CSS brace pairs`);
