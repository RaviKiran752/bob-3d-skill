#!/usr/bin/env node
'use strict';
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const SKILL_NAME = 'bob-3d';
const SRC = path.join(__dirname, '..', 'skill');
const pkg = require('../package.json');

function usage() {
  console.log(`${pkg.name} ${pkg.version}
Usage:
  bob-3d-skill install [--project] [--dir <skills-dir>]   copy the skill to ~/.claude/skills/${SKILL_NAME}
  bob-3d-skill uninstall [--project] [--dir <skills-dir>]
  bob-3d-skill path                                         print where the bundled skill lives
  bob-3d-skill doctor                                       check bob / python3 / ffmpeg are available
--project installs into ./.claude/skills instead of your home directory.`);
}

function targetRoot(args) {
  const i = args.indexOf('--dir');
  if (i >= 0) {
    if (!args[i + 1]) { console.error('--dir needs a value'); process.exit(2); }
    return path.resolve(args[i + 1]);
  }
  if (args.includes('--project')) return path.resolve('.claude', 'skills');
  return path.join(os.homedir(), '.claude', 'skills');
}

function copyDir(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const e of fs.readdirSync(src, { withFileTypes: true })) {
    if (e.name === '__pycache__') continue;
    const s = path.join(src, e.name), d = path.join(dst, e.name);
    if (e.isDirectory()) copyDir(s, d);
    else if (e.isFile()) { fs.copyFileSync(s, d); fs.chmodSync(d, fs.statSync(s).mode); }
  }
}

function probe(cmd, args) {
  const r = spawnSync(cmd, args, { encoding: 'utf8' });
  if (r.error || r.status !== 0) return null;
  return (r.stdout || r.stderr || '').trim().split('\n')[0];
}

const [cmd, ...args] = process.argv.slice(2);
switch (cmd) {
  case 'install': {
    const dst = path.join(targetRoot(args), SKILL_NAME);
    // Only ever replace a directory that this package created (marker file), never someone else's skill.
    if (fs.existsSync(dst) && !fs.existsSync(path.join(dst, '.installed-by-bob-3d-skill'))) {
      console.error(`Refusing to overwrite ${dst}: it exists and was not installed by this package.`);
      process.exit(1);
    }
    fs.rmSync(dst, { recursive: true, force: true });
    copyDir(SRC, dst);
    fs.writeFileSync(path.join(dst, '.installed-by-bob-3d-skill'), pkg.version + '\n');
    console.log(`Installed skill "${SKILL_NAME}" ${pkg.version} -> ${dst}`);
    console.log(`Wrapper: python3 ${path.join(dst, 'wrapper', 'bobkit.py')} check <script.pipe>`);
    console.log('Run `bob-3d-skill doctor` to check prerequisites. Restart Claude Code to pick the skill up.');
    break;
  }
  case 'uninstall': {
    const dst = path.join(targetRoot(args), SKILL_NAME);
    if (!fs.existsSync(dst)) { console.log(`Nothing at ${dst}`); break; }
    if (!fs.existsSync(path.join(dst, '.installed-by-bob-3d-skill'))) {
      console.error(`Refusing to remove ${dst}: not installed by this package.`); process.exit(1);
    }
    fs.rmSync(dst, { recursive: true, force: true });
    console.log(`Removed ${dst}`);
    break;
  }
  case 'path': console.log(SRC); break;
  case 'doctor': {
    const checks = [
      ['bob (required)', probe('bob', ['version'])],
      ['python3 (required)', probe('python3', ['--version'])],
      ['ffmpeg (optional, animations)', probe('ffmpeg', ['-version'])],
    ];
    let bad = false;
    for (const [n, v] of checks) { console.log(`${v ? 'ok     ' : 'MISSING'} ${n}${v ? ': ' + v : ''}`); if (!v && n.includes('required')) bad = true; }
    if (bad) console.log('Install Bob: https://github.com/bndrwe/bob (see its README).');
    process.exit(bad ? 1 : 0);
  }
  default: usage(); process.exit(cmd ? 2 : 0);
}
