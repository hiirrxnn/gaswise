#!/usr/bin/env node
/*
 * solc CLI shim backed by the npm (Emscripten) solc build.
 *
 * Exposes the npm solc package through the subset of the solc command line that crytic-compile / Slither
 * actually uses: --version, --standard-json, and --combined-json.
 *
 * It performs no analysis of its own: it forwards the sources to the real solc compiler and
 * re-shapes solc's standard-json output into combined-json form.
 */
const fs = require('fs');
const path = require('path');
// Dispatch to the npm solc build matching the source's declared pragma, so 0.4.x-era
// contracts are compiled by a 0.4.x compiler rather than being rejected by 0.8.x.
// One solc npm package directory per minor version, e.g. solc_versions/0.4 = solc@0.4.26.
const BASE = process.env.SOLCJS_DIR || require('path').join(__dirname, 'solc_versions');
const VERS = { '0.4': BASE + '/0.4', '0.5': BASE + '/0.5',
               '0.6': BASE + '/0.6', '0.7': BASE + '/0.6',
               '0.8': BASE + '/0.8' };
function pickModule(srcTexts) {
  if (process.env.SOLCJS_MODULE) return process.env.SOLCJS_MODULE;
  for (const t of srcTexts) {
    const m = /pragma\s+solidity\s+[^;]*?(\d+)\.(\d+)/.exec(t || '');
    if (m) {
      const key = m[1] + '.' + m[2];
      if (VERS[key]) return VERS[key];
    }
  }
  return BASE + '/0.8';
}

const argv = process.argv.slice(2);
let combinedVersion = '';
if (argv.includes('--version')) {
  const solc0 = require(process.env.SOLCJS_MODULE || BASE + '/0.8');
  process.stdout.write('solc, the solidity compiler commandline interface\nVersion: ' +
                       solc0.version() + '\n');
  process.exit(0);
}

// solc < 0.5 exposes the standard-json entry point under a different name.
function compileStandard(solc, jsonInput, cb) {
  // Order matters: solc 0.4.x/0.5.x DO expose `compile`, but with the legacy
  // compile(source, optimize) signature that returns an object rather than a JSON
  // string. compileStandardWrapper is the standard-json entry point on those builds,
  // so it must be preferred when present.
  if (typeof solc.compileStandardWrapper === 'function') {
    return solc.compileStandardWrapper(jsonInput, cb && cb.import);
  }
  if (typeof solc.compileStandard === 'function') {
    return solc.compileStandard(jsonInput, cb && cb.import);
  }
  if (typeof solc.compile === 'function') {
    const r = solc.compile(jsonInput, cb);
    if (typeof r === 'string') return r;
  }
  throw new Error('no usable standard-json entry point in this solc build');
}

function findImport(p) {
  const cands = [p, path.resolve(process.cwd(), p)];
  for (const c of cands) {
    try { return { contents: fs.readFileSync(c, 'utf8') }; } catch (e) {}
  }
  return { error: 'File not found: ' + p };
}

if (argv.includes('--standard-json')) {
  let input = '';
  process.stdin.on('data', d => input += d);
  process.stdin.on('end', () => {
    let texts = [];
    try {
      const j = JSON.parse(input);
      texts = Object.values(j.sources || {}).map(v => v.content || '');
    } catch (e) {}
    const solc = require(pickModule(texts));
    process.stdout.write(compileStandard(solc, input, { import: findImport }));
  });
  return;
}

// --combined-json <fields> <file...>
const ci = argv.indexOf('--combined-json');
const fields = ci >= 0 ? argv[ci + 1].split(',') : [];
const files = argv.filter((a, i) => !a.startsWith('--') &&
                          i !== ci + 1 &&
                          !(ci >= 0 && argv[i - 1] === '--allow-paths') &&
                          a.endsWith('.sol'));

const sources = {};
for (const f of files) sources[f] = { content: fs.readFileSync(f, 'utf8') };

const input = {
  language: 'Solidity',
  sources,
  settings: {
    outputSelection: {
      '*': {
        '*': ['abi', 'evm.bytecode.object', 'evm.deployedBytecode.object',
              'evm.bytecode.sourceMap', 'evm.deployedBytecode.sourceMap',
              'evm.methodIdentifiers', 'userdoc', 'devdoc'],
        '': ['ast']
      }
    }
  }
};

const solc = require(pickModule(Object.values(sources).map(s => s.content)));
combinedVersion = solc.version();
const out = JSON.parse(compileStandard(solc, JSON.stringify(input), { import: findImport }));
const fatal = (out.errors || []).filter(e => e.severity === 'error');
if (fatal.length) {
  process.stderr.write(fatal.map(e => e.formattedMessage || e.message).join('\n') + '\n');
  process.exit(1);
}

const combined = { contracts: {}, sources: {}, version: combinedVersion };
for (const file of Object.keys(out.contracts || {})) {
  for (const name of Object.keys(out.contracts[file])) {
    const c = out.contracts[file][name];
    const e = {};
    if (fields.includes('abi')) e.abi = JSON.stringify(c.abi);
    if (fields.includes('bin')) e.bin = (c.evm.bytecode || {}).object || '';
    if (fields.includes('bin-runtime')) e['bin-runtime'] = (c.evm.deployedBytecode || {}).object || '';
    if (fields.includes('srcmap')) e.srcmap = (c.evm.bytecode || {}).sourceMap || '';
    if (fields.includes('srcmap-runtime')) e['srcmap-runtime'] = (c.evm.deployedBytecode || {}).sourceMap || '';
    if (fields.includes('hashes')) e.hashes = c.evm.methodIdentifiers || {};
    if (fields.includes('userdoc')) e.userdoc = c.userdoc || {};
    if (fields.includes('devdoc')) e.devdoc = c.devdoc || {};
    combined.contracts[file + ':' + name] = e;
  }
}
for (const file of Object.keys(out.sources || {})) {
  combined.sources[file] = { AST: out.sources[file].ast, id: out.sources[file].id };
}
process.stdout.write(JSON.stringify(combined));
