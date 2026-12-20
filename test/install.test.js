'use strict';
const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const cli = path.join(__dirname, '..', 'bin', 'cli.js');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'bob3d-'));
const run = (...a) => spawnSync('node', [cli, ...a], { encoding: 'utf8' });

let r = run('install', '--dir', tmp);
assert.strictEqual(r.status, 0, r.stderr);
const dst = path.join(tmp, 'bob-3d');
for (const f of ['SKILL.md', 'wrapper/bobkit.py', 'examples/01_perfume.pipe', 'reference/field-notes.md'])
  assert.ok(fs.existsSync(path.join(dst, f)), 'missing ' + f);
assert.match(fs.readFileSync(path.join(dst, 'SKILL.md'), 'utf8'), /^---\nname: bob-3d\n/);

r = run('install', '--dir', tmp);                       // idempotent re-install over our own marker
assert.strictEqual(r.status, 0, r.stderr);

const foreign = path.join(tmp, 'bob-3d'); fs.rmSync(path.join(foreign, '.installed-by-bob-3d-skill'));
r = run('install', '--dir', tmp);                       // must refuse to clobber a dir we did not create
assert.notStrictEqual(r.status, 0);
r = run('uninstall', '--dir', tmp);
assert.notStrictEqual(r.status, 0);
fs.writeFileSync(path.join(foreign, '.installed-by-bob-3d-skill'), 'x');
r = run('uninstall', '--dir', tmp);
assert.strictEqual(r.status, 0, r.stderr);
assert.ok(!fs.existsSync(dst));
fs.rmSync(tmp, { recursive: true, force: true });
console.log('install tests passed');
