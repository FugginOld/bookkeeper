const assert = require('node:assert');
const fs = require('node:fs');
const vm = require('node:vm');
const src = fs.readFileSync(__dirname + '/../app/static/theme.js', 'utf8');

function load(stored, deviceDark) {
  let onChange;
  const mq = { matches: deviceDark, addEventListener: (_, f) => { onChange = f; } };
  const ctx = {
    document: { documentElement: { dataset: {} } },
    localStorage: { getItem: (k) => { assert.equal(k, 'bk.theme'); if (stored instanceof Error) throw stored; return stored; } },
    matchMedia: () => mq,
  };
  vm.runInNewContext(src, ctx);
  return { theme: () => ctx.document.documentElement.dataset.theme, device: (d) => { mq.matches = d; onChange(); } };
}

for (const [stored, deviceDark, want] of [
  [null, false, 'light'], [null, true, 'dark'],
  ['"system"', true, 'dark'], ['"light"', true, 'light'], ['"dark"', false, 'dark'],
  ['junk', true, 'dark'], [new Error('blocked'), true, 'dark'],
]) assert.equal(load(stored, deviceDark).theme(), want, `${stored} ${deviceDark}`);

const sys = load(null, false); sys.device(true); assert.equal(sys.theme(), 'dark');
const fixed = load('"light"', false); fixed.device(true); assert.equal(fixed.theme(), 'light');
console.log('theme ok');
