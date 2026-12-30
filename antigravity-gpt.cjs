'use strict';

const fs = require('node:fs');
const net = require('node:net');
const { homedir, tmpdir } = require('node:os');
const path = require('node:path');
const { execFile, execFileSync } = require('node:child_process');
const { promisify } = require('node:util');
const { pathToFileURL } = require('node:url');
const { setTimeout: sleep } = require('node:timers/promises');

const VERSION = '1.0.0';
const TASK_NAME_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;
const BUILD_PATTERN = /^[a-f0-9]{16,64}$/;
const heartbeatMs = 12_000;
const retryMs = 1_000;
const execute = promisify(execFile);

function resolveAbsoluteEnv(name, fallback) {
  const raw = process.env[name];
  if (!raw) return fallback;
  if (!path.isAbsolute(raw)) throw Error(`${name} must be an absolute path`);
  return path.resolve(raw);
}

function validateTaskName(name) {
  const candidate = name || 'AntigravityGPTLease';
  if (!TASK_NAME_PATTERN.test(candidate)) throw Error('Invalid scheduled task name');
  return candidate;
}

function getPaths() {
  const root = resolveAbsoluteEnv('AGY_STATE_DIR', path.join(homedir(), '.antigravity-native-model-router'));
  const geminiDir = resolveAbsoluteEnv('AGY_GEMINI_CONFIG_DIR', path.join(homedir(), '.gemini', 'config'));
  const localAppData = process.env.LOCALAPPDATA || tmpdir();
  const logFile = resolveAbsoluteEnv('AGY_GPT_LOG', path.join(localAppData, 'antigravity-gpt-sub', 'logs', 'antigravity-gpt.log'));
  const configFile = path.join(geminiDir, 'config.json');
  const catalogCache = path.join(root, 'run', 'lease-catalog-status.json');
  const taskName = validateTaskName(process.env.AGY_LEASE_TASK);
  return { root, geminiDir, logFile, configFile, catalogCache, taskName };
}

function powershellExe() {
  return path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
}

function redactMessage(message) {
  let text = String(message || '').split(/\r?\n/, 1)[0];
  const candidates = [homedir(), process.env.LOCALAPPDATA].filter(Boolean).sort((a, b) => b.length - a.length);
  for (const dir of candidates) {
    const escaped = dir.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    text = text.replace(new RegExp(escaped, 'gi'), '%USER_DIR%');
    const slashDir = dir.replace(/\\/g, '/');
    if (slashDir !== dir) {
      const escapedSlash = slashDir.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      text = text.replace(new RegExp(escapedSlash, 'gi'), '%USER_DIR%');
    }
  }
  return text.slice(0, 200);
}

function readJson(file) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '')); }
  catch (error) { if (error.code !== 'ENOENT') throw error; }
}

function isPathInside(candidate, base) {
  const resolvedBase = path.resolve(base);
  const resolvedCandidate = path.resolve(candidate);
  const normBase = process.platform === 'win32' ? resolvedBase.toLowerCase() : resolvedBase;
  const normCandidate = process.platform === 'win32' ? resolvedCandidate.toLowerCase() : resolvedCandidate;
  const sep = path.sep;
  return normCandidate.startsWith(normBase.endsWith(sep) ? normBase : normBase + sep);
}

function resolveGatePath(root, build) {
  if (!BUILD_PATTERN.test(build || '')) throw Error('Antigravity GPT plugin installation was not found');
  const gatePath = path.join(root, 'runtime', build, 'restart2351', 'router', 'lease', 'gate.mjs');
  if (!isPathInside(gatePath, root)) throw Error('Resolved gate path escapes state directory');
  const stat = fs.lstatSync(gatePath);
  if (stat.isSymbolicLink() || !stat.isFile()) throw Error('Gate module must be a regular file');
  const realRoot = fs.realpathSync(root);
  const realGate = fs.realpathSync(gatePath);
  if (!isPathInside(realGate, realRoot)) throw Error('Gate realpath escapes state directory');
  return realGate;
}

function installedBuild(root) {
  const owned = readJson(path.join(root, 'owned.json'));
  const build = owned && typeof owned === 'object' ? owned.build : undefined;
  if (!BUILD_PATTERN.test(build || '')) throw Error('Antigravity GPT plugin installation was not found');
  return build;
}

async function loadGate(root, build = installedBuild(root)) {
  const installedGate = resolveGatePath(root, build);
  return import(pathToFileURL(installedGate).href);
}

function processExists(pid) {
  if (!Number.isSafeInteger(pid) || pid <= 0) return false;
  try { process.kill(pid, 0); return true; }
  catch { return false; }
}

function log(message) {
  try {
    const { logFile } = getPaths();
    fs.mkdirSync(path.dirname(logFile), { recursive: true });
    if (fs.statSync(logFile, { throwIfNoEntry: false })?.size > 65_536) fs.truncateSync(logFile);
    fs.appendFileSync(logFile, `[${new Date().toISOString()}] ${redactMessage(message)}\r\n`);
  } catch { /* Log availability must not interrupt lease renewal or monitoring. */ }
}

const identifyHost = String.raw`
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$url = [uri]$env:AGY_LEASE_CLOUD
$endpoint = '127.0.0.1:' + $url.Port
$owner = @(& "$env:SystemRoot\System32\netstat.exe" -ano -p TCP | ForEach-Object {
    $fields = $_.Trim() -split '\s+'
    if ($fields.Count -eq 5 -and $fields[0] -eq 'TCP' -and $fields[1] -eq $endpoint -and
        $fields[2] -eq '0.0.0.0:0' -and $fields[3] -eq 'LISTENING' -and $fields[4] -match '^\d+$') {
        [int]$fields[4]
    }
} | Select-Object -Unique)
if ($owner.Count -ne 1) { return }
$desktop = Get-Process -Id $owner[0] -ErrorAction SilentlyContinue
if (-not $desktop -or $desktop.ProcessName -ne 'Antigravity' -or $desktop.FileVersion -ne $env:AGY_LEASE_VERSION) { return }
$servicePath = Join-Path (Split-Path -Parent $desktop.Path) 'resources\bin\language_server.exe'
$cloudFlag = '(?:^|\s)--cloud_code_endpoint(?:=|\s+)"?' + [regex]::Escape($env:AGY_LEASE_CLOUD) + '"?(?=\s|$)'
$services = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($desktop.Id) AND Name='language_server.exe'" |
    Where-Object { $_.ExecutablePath -eq $servicePath -and $_.CommandLine -cmatch $cloudFlag })
if ($services.Count -eq 1) { $services[0].ProcessId }
`;

async function languageServicePid(session) {
  const port = Number(new URL(session.urls.cloud).port);
  const listening = await new Promise(resolve => {
    const socket = net.connect({ host: '127.0.0.1', port, timeout: 500 });
    socket.once('connect', () => { socket.destroy(); resolve(true); });
    socket.once('error', () => resolve(false));
    socket.once('timeout', () => { socket.destroy(); resolve(false); });
  });
  if (!listening) return 0;
  const { stdout } = await execute(powershellExe(), ['-NoProfile', '-NonInteractive', '-Command', identifyHost], {
    windowsHide: true, timeout: 16000,
    env: { ...process.env, AGY_LEASE_CLOUD: session.urls.cloud, AGY_LEASE_VERSION: session.version }
  });
  return Number(stdout.trim()) || 0;
}

async function waitForNext(ms, watchDir, currentEpoch, gate) {
  let watcher;
  const controller = new AbortController();
  if (watchDir && gate) {
    try {
      watcher = fs.watch(watchDir, (_, filename) => {
        if (filename && filename !== 'active.json') return;
        const latest = gate.readSession(watchDir)?.epoch;
        if (latest && latest !== currentEpoch) controller.abort();
      });
      watcher.on('error', () => {});
    } catch { /* Directory may not exist yet. */ }
  }
  try { await sleep(ms, undefined, { signal: controller.signal }); }
  catch (error) { if (error.name !== 'AbortError') throw error; }
  finally { watcher?.close(); }
}

// Cache only boolean catalog availability and timestamp; never store requests, prompts, or credentials.
function lastCatalog(diag, build, epoch, hostPid, cache, save) {
  const latest = diag?.recent?.filter(x => x.kind === 'catalog').pop();
  const count = diag?.counts?.catalog;
  if (!epoch || !hostPid || !diag?.startedAt || !Number.isSafeInteger(count)) return latest;
  const scope = JSON.stringify([build, epoch, hostPid, diag.startedAt, count]);
  try {
    const prior = readJson(cache);
    if (!latest) return prior?.scope === scope ? prior.catalog : undefined;
    if (save && prior?.scope !== scope && typeof latest.added === 'boolean') {
      const tmp = cache + '.' + process.pid + '.tmp';
      const catalog = { added: latest.added, time: latest.time };
      fs.mkdirSync(path.dirname(cache), { recursive: true });
      fs.writeFileSync(tmp, JSON.stringify({ scope, catalog }));
      fs.renameSync(tmp, cache);
    }
  } catch { /* Diagnostic storage must not interrupt renewal. */ }
  return latest;
}

function escapeRegex(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function buildExpectedWorkerArgs(nodePath, scriptPath, monitorOnly = false) {
  const suffix = monitorOnly ? ' --monitor-only' : '';
  return `--headless "${path.resolve(nodePath)}" --jitless "${path.resolve(scriptPath)}" worker${suffix}`;
}

function isOwnedTaskAction(executePath, args, scriptPath, nodePath) {
  if (!executePath || !args || !scriptPath || !nodePath) return false;
  const expectedConhost = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'conhost.exe').toLowerCase();
  const normExec = String(executePath).trim().toLowerCase();
  if (normExec !== expectedConhost) return false;
  const expectedPattern = new RegExp(
    '^--headless\\s+"' + escapeRegex(path.resolve(nodePath)) + '"\\s+--jitless\\s+"' +
    escapeRegex(path.resolve(scriptPath)) + '"\\s+worker(?:\\s+--monitor-only)?$',
    'i'
  );
  return expectedPattern.test(String(args).trim());
}

function detectTaskMode(taskState, args) {
  if (!taskState || taskState === 'Not installed') return 'none';
  if (String(taskState).startsWith('Other script')) return 'other-script';
  if (/--monitor-only\s*$/i.test(String(args || '').trim())) return 'monitor-only';
  if (/\bworker\s*$/i.test(String(args || '').trim())) return 'renew';
  return 'unknown';
}

// Single cycle executed by worker(); dependency-injected for deterministic unit testing.
// Default mode reuses the installed router's own gate.publishLease() and yields immediately when native renewal is healthy.
// With monitorOnly=true, never calls publishLease() or findHostPid() (strictly passive read-only).
async function runWorkerTick(ctx) {
  const {
    monitorOnly = false,
    gate,
    dir,
    build,
    pluginDisabled,
    session,
    priorEpoch,
    priorHostPid,
    myPid = process.pid,
    now = Date.now(),
    exists = processExists,
    findHostPid = languageServicePid,
    readDiag = () => undefined,
    catalogCache,
  } = ctx;

  const epoch = session?.epoch;
  let hostPid = (pluginDisabled || epoch !== priorEpoch || !exists(priorHostPid)) ? 0 : priorHostPid;
  let state = '';
  let active = false;

  if (pluginDisabled) {
    state = 'Plugin disabled';
    return { state, active, epoch, hostPid: 0, renewed: false, yielded: false };
  }
  if (!session) {
    state = 'Waiting for compatible Antigravity router';
    return { state, active, epoch, hostPid: 0, renewed: false, yielded: false };
  }

  const beat = gate.readRecord(path.join(dir, `lease-${epoch}.json`));
  const age = now - beat?.time;

  if (monitorOnly) {
    const leaseValid = Boolean(
      beat && beat.epoch === epoch && Number.isSafeInteger(beat.time) &&
      age >= -gate.clockSkewMs && age < gate.ttlMs && exists(beat.pid)
    );
    const hostAlive = exists(beat?.hostPid);
    if (leaseValid && hostAlive) {
      state = `Monitoring healthy lease (host=${beat.hostPid})`;
      active = true;
      try { lastCatalog(readDiag(), build, epoch, beat.hostPid, catalogCache, true); } catch { /* retry next poll */ }
    } else if (hostAlive) {
      state = 'Lease expired or unconfirmed (monitor-only)';
    } else {
      state = 'Waiting for Antigravity language service (monitor-only)';
    }
    return { state, active, epoch, hostPid: hostAlive ? beat.hostPid : 0, renewed: false, yielded: false };
  }

  // Active sleep-resilient renewal mode: verify real Antigravity + matching language_server.exe first.
  hostPid ||= await findHostPid(session);
  if (!exists(hostPid)) {
    return { state: 'Waiting for Antigravity language service', active: false, epoch, hostPid: 0, renewed: false, yielded: false };
  }

  const nativeLease = Boolean(
    beat && beat.epoch === epoch && beat.hostPid === hostPid && beat.pid !== myPid &&
    age >= -gate.clockSkewMs && age < gate.ttlMs - heartbeatMs - 2000 && exists(beat.pid)
  );
  let renewed = false;
  let yielded = false;
  if (nativeLease) {
    state = `Plugin renewing active session (host=${hostPid})`;
    active = true;
    yielded = true;
  } else if (gate.publishLease(dir, session, myPid, hostPid)) {
    state = `Renewing active session (host=${hostPid})`;
    active = true;
    renewed = true;
  } else {
    state = 'Waiting for new Antigravity router session';
  }

  if (active) {
    try { lastCatalog(readDiag(), build, epoch, hostPid, catalogCache, true); } catch { /* retry next heartbeat */ }
  }
  return { state, active, epoch, hostPid, renewed, yielded };
}

// Reuses only the installed router's existing lease interface; never stores credentials or changes permissions.
async function worker(monitorOnly = false) {
  const { root, configFile, catalogCache } = getPaths();
  log(`${monitorOnly ? 'Monitor' : 'Worker'} started, pid=${process.pid}`);
  let build, gate, epoch, hostPid = 0, lastState, failures = 0;
  while (processExists(process.ppid)) {
    let state, watchDir, active = false;
    try {
      const nextBuild = installedBuild(root);
      if (nextBuild !== build) {
        gate = await loadGate(root, nextBuild);
        build = nextBuild;
        epoch = undefined;
        hostPid = 0;
      }
      const dir = gate.leaseRoot();
      watchDir = dir;
      const session = gate.readSession(dir);
      const pluginDisabled = readJson(configFile)?.plugins?.['native-probe-router']?.enabled === false;
      const tick = await runWorkerTick({
        monitorOnly,
        gate,
        dir,
        build,
        pluginDisabled,
        session,
        priorEpoch: epoch,
        priorHostPid: hostPid,
        readDiag: () => readJson(path.join(root, 'run', 'diagnostics.json')),
        catalogCache,
      });
      state = tick.state;
      active = tick.active;
      epoch = tick.epoch;
      hostPid = tick.hostPid;
      failures = 0;
    } catch {
      state = monitorOnly ? 'Monitor cycle error' : 'Renewal cycle error';
      failures++;
    }
    if (state !== lastState) { log(state); lastState = state; }
    if (failures >= 6) throw Error(monitorOnly ? 'Repeated monitor errors' : 'Repeated renewal errors');
    const delay = failures ? 2000 : active ? heartbeatMs : retryMs;
    await waitForNext(delay, watchDir, epoch, gate);
  }
  log(`${monitorOnly ? 'Monitor' : 'Worker'} stopped with its scheduled console`);
}

function task(action, options = {}) {
  const { taskName } = getPaths();
  const monitorOnly = Boolean(options.monitorOnly);
  const command = String.raw`
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$taskName = $env:AGY_LEASE_TASK
$nodePath = [IO.Path]::GetFullPath($env:AGY_LEASE_NODE)
$scriptPath = [IO.Path]::GetFullPath($env:AGY_LEASE_SCRIPT)
$conhostPath = [IO.Path]::GetFullPath((Join-Path $env:SystemRoot 'System32\conhost.exe'))
$expectedArgsPattern = '^--headless\s+"' + [regex]::Escape($nodePath) + '"\s+--jitless\s+"' + [regex]::Escape($scriptPath) + '"\s+worker(?:\s+--monitor-only)?$'
function Test-OwnedTask($record) {
  if (-not $record) { return $true }
  $actions = @($record.Actions)
  if ($actions.Count -ne 1) { return $false }
  $exec = [string]$actions[0].Execute
  $arg = [string]$actions[0].Arguments
  try {
    $resolvedExec = [IO.Path]::GetFullPath($exec.Trim()).ToLowerInvariant()
  } catch {
    return $false
  }
  if ($resolvedExec -ne $conhostPath.ToLowerInvariant()) { return $false }
  return ($arg.Trim() -imatch $expectedArgsPattern)
}
$existing = $null
try {
  $existing = Get-ScheduledTask -TaskName $taskName -ErrorAction Stop
} catch {
  if ($_.CategoryInfo.Category -ne 'ObjectNotFound' -and $_.Exception.Message -notmatch 'No MSFT_ScheduledTask objects found') {
    throw "Unable to inspect scheduled task '$taskName': $($_.Exception.Message)"
  }
}
if ($existing -and -not (Test-OwnedTask $existing)) {
  if ($env:AGY_LEASE_ACTION -eq 'status') {
    Write-Output ('Other script (' + [string]$existing.State + ')')
    return
  }
  if ($env:AGY_LEASE_ACTION -eq 'status-detail') {
    Write-Output (ConvertTo-Json @{ state = ('Other script (' + [string]$existing.State + ')'); args = '' } -Compress)
    return
  }
  throw "Existing scheduled task '$taskName' does not strictly match this script and node executable. Refusing to modify it."
}
switch ($env:AGY_LEASE_ACTION) {
  'install' {
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $suffix = if ($env:AGY_LEASE_MONITOR_ONLY -eq '1') { ' --monitor-only' } else { '' }
    $desc = if ($env:AGY_LEASE_MONITOR_ONLY -eq '1') {
      'Passively monitor local Antigravity GPT lease and catalog health.'
    } else {
      'Monitor and renew the local Antigravity GPT model lease via the installed plugin interface.'
    }
    $args = '--headless "' + $nodePath + '" --jitless "' + $scriptPath + '" worker' + $suffix
    $taskAction = New-ScheduledTaskAction -Execute $conhostPath -Argument $args
    $triggers = @(
      New-ScheduledTaskTrigger -AtLogOn -User $user
      New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval ([TimeSpan]::FromMinutes(1))
    )
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable -MultipleInstances IgnoreNew -RestartCount 999 -RestartInterval ([TimeSpan]::FromMinutes(1))
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $taskName -Principal $principal -Action $taskAction -Trigger $triggers -Settings $settings -Description $desc -Force | Out-Null
    Start-ScheduledTask -TaskName $taskName
  }
  'start' {
    if (-not $existing) { throw "Scheduled task '$taskName' is not installed." }
    Enable-ScheduledTask -TaskName $taskName | Out-Null
    Start-ScheduledTask -TaskName $taskName
  }
  'stop' {
    if (-not $existing) { return }
    Disable-ScheduledTask -TaskName $taskName | Out-Null
    Stop-ScheduledTask -TaskName $taskName
    $workerPattern = '^--headless\s+"' + [regex]::Escape($nodePath) + '"\s+--jitless\s+"' + [regex]::Escape($scriptPath) + '"\s+worker(?:\s+--monitor-only)?$'
    $nodeWorkerPattern = '^"?' + [regex]::Escape($nodePath) + '"?\s+--jitless\s+"' + [regex]::Escape($scriptPath) + '"\s+worker(?:\s+--monitor-only)?$'
    Get-CimInstance Win32_Process -Filter "Name='node.exe'" |
      Where-Object { $_.ExecutablePath -eq $nodePath -and ($_.CommandLine.Trim() -imatch $workerPattern -or $_.CommandLine.Trim() -imatch $nodeWorkerPattern) } |
      ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
  }
  'status' {
    if ($existing) { [string]$existing.State } else { 'Not installed' }
  }
  'status-detail' {
    if ($existing) {
      Write-Output (ConvertTo-Json @{ state = [string]$existing.State; args = [string]$existing.Actions[0].Arguments } -Compress)
    } else {
      Write-Output (ConvertTo-Json @{ state = 'Not installed'; args = '' } -Compress)
    }
  }
}
`;
  return execFileSync(powershellExe(), ['-NoProfile', '-NonInteractive', '-Command', command], {
    encoding: 'utf8', windowsHide: true, timeout: 15000,
    env: {
      ...process.env,
      AGY_LEASE_ACTION: action,
      AGY_LEASE_MONITOR_ONLY: monitorOnly ? '1' : '0',
      AGY_LEASE_TASK: taskName,
      AGY_LEASE_SCRIPT: __filename,
      AGY_LEASE_NODE: process.execPath
    }
  }).trim();
}

function getTaskDetail() {
  const raw = task('status-detail');
  try {
    const parsed = JSON.parse(raw);
    const state = String(parsed.state || 'Not installed');
    const mode = detectTaskMode(state, parsed.args);
    return { state, mode, monitorOnly: mode === 'monitor-only' };
  } catch {
    return { state: raw || 'Unknown', mode: 'unknown', monitorOnly: false };
  }
}

async function status() {
  const { root, catalogCache } = getPaths();
  const build = installedBuild(root);
  const gate = await loadGate(root, build);
  const dir = gate.leaseRoot();
  const session = gate.readSession(dir);
  const beat = session && gate.readRecord(path.join(dir, `lease-${session.epoch}.json`));
  const age = Date.now() - beat?.time;
  const diag = readJson(path.join(root, 'run', 'diagnostics.json'));
  const catalog = lastCatalog(diag, build, session?.epoch, beat?.hostPid, catalogCache, false);
  const detail = getTaskDetail();
  console.log(JSON.stringify({
    task: detail.state,
    mode: detail.mode,
    monitorOnly: detail.monitorOnly,
    leaseValid: Boolean(
      beat && beat.epoch === session.epoch && Number.isSafeInteger(beat.time) &&
      age >= -gate.clockSkewMs && age < gate.ttlMs && processExists(beat.pid)
    ),
    leaseAgeSeconds: Number.isFinite(age) ? Math.round(age / 100) / 10 : null,
    workerPid: beat?.pid,
    languageServicePid: beat?.hostPid,
    languageServiceAlive: processExists(beat?.hostPid),
    catalogContainsGPT: catalog?.added,
    catalogCheckedAt: catalog?.time
  }, null, 2));
}

function doctor(asJson = false) {
  const checks = [];
  const add = (name, ok, detail) => checks.push({ name, ok: Boolean(ok), detail: redactMessage(detail) });

  let paths = null;
  try {
    paths = getPaths();
    add('env_overrides', true, 'ok');
  } catch (error) {
    add('env_overrides', false, error.message);
  }

  const nodeMajor = Number(process.versions.node.split('.')[0]);
  add('node_version', nodeMajor >= 20, `Node ${process.versions.node}`);

  let build = null;
  if (paths) {
    const ownedPath = path.join(paths.root, 'owned.json');
    try {
      build = installedBuild(paths.root);
      add('install_receipt', true, 'valid build hash');
    } catch {
      add('install_receipt', false, fs.existsSync(ownedPath) ? 'invalid owned.json build field' : 'missing owned.json');
    }

    if (build) {
      try {
        resolveGatePath(paths.root, build);
        add('lease_gate', true, 'gate.mjs verified inside state dir');
      } catch (error) {
        add('lease_gate', false, error.message);
      }
    } else {
      add('lease_gate', false, 'skipped (receipt missing)');
    }

    try {
      const disabled = readJson(paths.configFile)?.plugins?.['native-probe-router']?.enabled === false;
      add('plugin_enabled', !disabled, disabled ? 'disabled in config.json' : 'enabled');
    } catch (error) {
      add('plugin_enabled', false, error.message);
    }

    if (process.platform === 'win32') {
      try {
        const detail = getTaskDetail();
        add('scheduled_task', true, `${detail.state} (mode=${detail.mode})`);
      } catch (error) {
        add('scheduled_task', false, error.message);
      }
    } else {
      add('scheduled_task', true, 'skipped (non-Windows)');
    }
  }

  const ok = checks.every(item => item.ok);
  if (asJson) {
    console.log(JSON.stringify({ tool: 'antigravity-gpt-kit', version: VERSION, mode: 'doctor', ok, checks }, null, 2));
  } else {
    console.log(`antigravity-gpt.cjs ${VERSION} doctor`);
    for (const item of checks) {
      console.log(`[${item.ok ? 'OK' : 'FAIL'}] ${item.name}: ${item.detail}`);
    }
  }
  if (!ok) process.exitCode = 1;
}

function printHelp() {
  console.log(`antigravity-gpt.cjs v${VERSION}
Usage: node antigravity-gpt.cjs <command> [options]

Commands:
  status [--json]             Print JSON health status for task, mode, lease, and GPT catalog
  doctor [--json]             Read-only check of Node, state directory, gate.mjs, plugin, and task
  install [--monitor-only]    Register and start the sleep-resilient lease keeper (or passive monitor)
  start                       Enable and start an existing scheduled task owned by this exact script
  stop                        Disable and stop an existing scheduled task owned by this exact script
  --help                      Show this help message
  --version                   Print version`);
}

async function main() {
  const args = process.argv.slice(2);
  const action = (args[0] || 'status').toLowerCase();
  const extra = args.slice(1).map(item => item.toLowerCase());
  const allowedFlags = {
    status: new Set(['--json']),
    doctor: new Set(['--json']),
    install: new Set(['--monitor-only']),
    worker: new Set(['--monitor-only']),
    start: new Set([]),
    stop: new Set([]),
  };

  if (action === '--help' || action === '-h') printHelp();
  else if (action === '--version' || action === '-v') console.log(`antigravity-gpt-kit ${VERSION}`);
  else if (action in allowedFlags) {
    for (const flag of extra) {
      if (!allowedFlags[action].has(flag)) {
        throw Error(`Unsupported option '${flag}' for command '${action}'.`);
      }
    }
    const flags = new Set(extra);
    if (action === 'worker') await worker(flags.has('--monitor-only'));
    else if (action === 'status') await status();
    else if (action === 'doctor') doctor(flags.has('--json'));
    else task(action, { monitorOnly: flags.has('--monitor-only') });
  } else {
    throw Error('Usage: node antigravity-gpt.cjs [status|doctor|install [--monitor-only]|start|stop|--help|--version]');
  }
}

module.exports = {
  VERSION,
  getPaths,
  validateTaskName,
  redactMessage,
  readJson,
  isPathInside,
  resolveGatePath,
  buildExpectedWorkerArgs,
  isOwnedTaskAction,
  detectTaskMode,
  runWorkerTick,
  lastCatalog,
  processExists
};

if (require.main === module) {
  main().catch(error => {
    const safeMsg = redactMessage(error.stderr?.trim() || error.message);
    if (process.argv[2] === 'worker') log('Worker exited');
    console.error(safeMsg);
    process.exitCode = 1;
  });
}
