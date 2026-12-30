'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync, spawnSync } = require('node:child_process');

const scriptPath = path.join(__dirname, '..', 'antigravity-gpt.cjs');
const lease = require(scriptPath);

test('requiring antigravity-gpt.cjs does not run CLI main', () => {
  assert.equal(lease.VERSION, '1.0.0');
  assert.equal(typeof lease.lastCatalog, 'function');
  assert.equal(typeof lease.isOwnedTaskAction, 'function');
  assert.equal(typeof lease.runWorkerTick, 'function');
  assert.equal(typeof lease.detectTaskMode, 'function');
});

test('CLI --help, --version, and doctor --json work cleanly', () => {
  const helpOut = execFileSync(process.execPath, [scriptPath, '--help'], { encoding: 'utf8' });
  assert.match(helpOut, /install \[--monitor-only\]/);
  assert.match(helpOut, /doctor \[--json\]/);
  const verOut = execFileSync(process.execPath, [scriptPath, '--version'], { encoding: 'utf8' });
  assert.equal(verOut.trim(), 'antigravity-gpt-kit 1.0.0');

  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'agy-doc-test-'));
  try {
    const res = spawnSync(process.execPath, [scriptPath, 'doctor', '--json'], {
      encoding: 'utf8',
      env: {
        ...process.env,
        AGY_STATE_DIR: path.join(tmp, 'state'),
        AGY_GEMINI_CONFIG_DIR: path.join(tmp, 'gemini'),
        AGY_LEASE_TASK: 'AgyDocTestTask_NonExistent',
      },
    });
    assert.equal(res.status, 1);
    const parsed = JSON.parse(res.stdout);
    assert.equal(parsed.version, '1.0.0');
    assert.equal(parsed.mode, 'doctor');
    assert.equal(parsed.ok, false);

    // Unsupported flag rejected cleanly
    const bad = spawnSync(process.execPath, [scriptPath, 'status', '--monitor-only'], { encoding: 'utf8' });
    assert.equal(bad.status, 1);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('lastCatalog caches metadata and resets on scope changes', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'agy-lease-test-'));
  const cache = path.join(dir, 'run', 'lease-catalog-status.json');
  try {
    const diagWithEntry = {
      startedAt: '2026-01-01T00:00:00Z',
      counts: { catalog: 3 },
      recent: [{ kind: 'catalog', added: true, time: '2026-01-01T00:01:00Z' }]
    };
    const diagRotated = {
      startedAt: '2026-01-01T00:00:00Z',
      counts: { catalog: 3 },
      recent: []
    };

    const readonly = lease.lastCatalog(diagWithEntry, 'a'.repeat(32), 'ep-1', 1234, cache, false);
    assert.deepEqual(readonly, { kind: 'catalog', added: true, time: '2026-01-01T00:01:00Z' });
    assert.equal(fs.existsSync(cache), false);

    lease.lastCatalog(diagWithEntry, 'a'.repeat(32), 'ep-1', 1234, cache, true);
    assert.equal(fs.existsSync(cache), true);

    assert.deepEqual(
      lease.lastCatalog(diagRotated, 'a'.repeat(32), 'ep-1', 1234, cache, false),
      { added: true, time: '2026-01-01T00:01:00Z' }
    );

    assert.equal(lease.lastCatalog(diagRotated, 'b'.repeat(32), 'ep-1', 1234, cache, false), undefined);
    assert.equal(lease.lastCatalog(diagRotated, 'a'.repeat(32), 'ep-2', 1234, cache, false), undefined);
    assert.equal(lease.lastCatalog(diagRotated, 'a'.repeat(32), 'ep-1', 9999, cache, false), undefined);
    assert.equal(
      lease.lastCatalog({ ...diagRotated, startedAt: '2026-01-01T00:05:00Z' }, 'a'.repeat(32), 'ep-1', 1234, cache, false),
      undefined
    );
    assert.equal(
      lease.lastCatalog({ ...diagRotated, counts: { catalog: 4 } }, 'a'.repeat(32), 'ep-1', 1234, cache, false),
      undefined
    );
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('runWorkerTick supports active renewal, native yield, plugin disable, and monitor-only mode', async () => {
  const baseSession = { epoch: 'ep-1', version: '2.43.1', urls: { cloud: 'http://127.0.0.1:4321' } };
  const makeGate = (record, publishResult = true) => {
    const calls = [];
    return {
      calls,
      clockSkewMs: 2000,
      ttlMs: 30000,
      readRecord: () => record,
      publishLease: (...args) => { calls.push(args); return publishResult; },
    };
  };
  const now = 1_000_000;

  // 1) Active renewal publishes lease when existing lease is expired and hostPid is verified
  const g1 = makeGate({ epoch: 'ep-1', hostPid: 200, pid: 999, time: now - 25_000 });
  const r1 = await lease.runWorkerTick({
    gate: g1, dir: '/d', build: 'b'.repeat(32), pluginDisabled: false, session: baseSession,
    priorEpoch: 'ep-1', priorHostPid: 0, myPid: 100, now,
    exists: pid => pid === 200 || pid === 999,
    findHostPid: async () => 200,
  });
  assert.equal(r1.renewed, true);
  assert.equal(r1.yielded, false);
  assert.equal(g1.calls.length, 1);

  // 2) Native-lease yield skips publishLease when another live PID holds a fresh lease
  const g2 = makeGate({ epoch: 'ep-1', hostPid: 200, pid: 555, time: now - 2_000 });
  const r2 = await lease.runWorkerTick({
    gate: g2, dir: '/d', build: 'b'.repeat(32), pluginDisabled: false, session: baseSession,
    priorEpoch: 'ep-1', priorHostPid: 200, myPid: 100, now,
    exists: pid => pid === 200 || pid === 555,
    findHostPid: async () => 200,
  });
  assert.equal(r2.yielded, true);
  assert.equal(r2.renewed, false);
  assert.equal(g2.calls.length, 0);

  // 3) Plugin disabled skips both findHostPid and publishLease
  let probed = false;
  const g3 = makeGate(undefined);
  const r3 = await lease.runWorkerTick({
    gate: g3, dir: '/d', build: 'b'.repeat(32), pluginDisabled: true, session: baseSession,
    priorEpoch: 'ep-1', priorHostPid: 200, myPid: 100, now,
    exists: () => true,
    findHostPid: async () => { probed = true; return 200; },
  });
  assert.equal(r3.state, 'Plugin disabled');
  assert.equal(probed, false);
  assert.equal(g3.calls.length, 0);

  // 4) --monitor-only NEVER calls publishLease or findHostPid even when lease is expired
  let probedMonitor = false;
  const g4 = makeGate({ epoch: 'ep-1', hostPid: 200, pid: 555, time: now - 25_000 });
  const r4 = await lease.runWorkerTick({
    monitorOnly: true, gate: g4, dir: '/d', build: 'b'.repeat(32), pluginDisabled: false, session: baseSession,
    priorEpoch: 'ep-1', priorHostPid: 200, myPid: 100, now,
    exists: pid => pid === 200,
    findHostPid: async () => { probedMonitor = true; return 200; },
  });
  assert.equal(probedMonitor, false);
  assert.equal(g4.calls.length, 0);
  assert.equal(r4.renewed, false);
  assert.match(r4.state, /monitor-only/);
});

test('validateTaskName allows safe identifiers and rejects metacharacters', () => {
  assert.equal(lease.validateTaskName(undefined), 'AntigravityGPTLease');
  assert.equal(lease.validateTaskName('Custom_Lease-1'), 'Custom_Lease-1');
  assert.throws(() => lease.validateTaskName('bad name; rm -rf'));
  assert.throws(() => lease.validateTaskName('a'.repeat(65)));
});

test('isOwnedTaskAction and detectTaskMode support renew and monitor-only modes strictly', () => {
  const me = path.resolve(scriptPath);
  const nodeExe = path.resolve(process.execPath);
  const conhost = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'conhost.exe');
  const renewArgs = lease.buildExpectedWorkerArgs(nodeExe, me, false);
  const monitorArgs = lease.buildExpectedWorkerArgs(nodeExe, me, true);

  assert.equal(lease.isOwnedTaskAction(conhost, renewArgs, me, nodeExe), true);
  assert.equal(lease.isOwnedTaskAction(conhost, monitorArgs, me, nodeExe), true);
  assert.equal(lease.isOwnedTaskAction(conhost, `${renewArgs} --extra`, me, nodeExe), false);
  assert.equal(lease.isOwnedTaskAction(conhost, `--headless "${nodeExe}" --jitless "${me}.bak" worker`, me, nodeExe), false);
  assert.equal(lease.isOwnedTaskAction(conhost, `--headless "C:\\other\\node.exe" --jitless "${me}" worker`, me, nodeExe), false);
  assert.equal(lease.isOwnedTaskAction('C:\\Windows\\System32\\cmd.exe', renewArgs, me, nodeExe), false);

  assert.equal(lease.detectTaskMode('Ready', renewArgs), 'renew');
  assert.equal(lease.detectTaskMode('Ready', monitorArgs), 'monitor-only');
  assert.equal(lease.detectTaskMode('Not installed', ''), 'none');
  assert.equal(lease.detectTaskMode('Other script (Ready)', ''), 'other-script');
});

test('task ownership handles foreign task on status and escapes nodePath with spaces', () => {
  const source = fs.readFileSync(scriptPath, 'utf8');
  assert.match(source, /Other script \(/);
  assert.equal(source.includes("[^\\s\"]*node\\.exe"), false);
  assert.match(source, /\$nodeWorkerPattern = '\^"\?' \+ \[regex\]::Escape\(\$nodePath\)/);
  assert.match(source, /if \(\$env:AGY_LEASE_ACTION -eq 'status'\)/);
  assert.match(source, /if \(\$env:AGY_LEASE_ACTION -eq 'status-detail'\)/);
});

test('resolveGatePath enforces build format and containment', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'agy-gate-test-'));
  try {
    const build = '0'.repeat(32);
    const gateDir = path.join(dir, 'runtime', build, 'restart2351', 'router', 'lease');
    fs.mkdirSync(gateDir, { recursive: true });
    const gateFile = path.join(gateDir, 'gate.mjs');
    fs.writeFileSync(gateFile, 'export const ok = true;\n');

    assert.equal(lease.resolveGatePath(dir, build), fs.realpathSync(gateFile));
    assert.throws(() => lease.resolveGatePath(dir, '../evil'));
    assert.equal(lease.isPathInside(path.join(dir, '..', 'outside.mjs'), dir), false);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('redactMessage strips home dir, newlines, and excessive length', () => {
  const sample = `failed at ${path.join(os.homedir(), 'secret')}\nline2`;
  const clean = lease.redactMessage(sample);
  assert.equal(clean.includes(os.homedir()), false);
  assert.equal(clean.includes('\n'), false);
  assert.equal(lease.redactMessage('a'.repeat(400)).length, 200);
});
