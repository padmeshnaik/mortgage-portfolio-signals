// Rehearse the hosted topology with a fresh network, temporary TLS and no host database.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdirSync, readFileSync, unlinkSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'

const tag = 'mps-check-' + randomBytes(8).toString('hex')
const pg = tag + '-pg'
const web = tag + '-api'
const major = process.argv[2] ?? '17'
assert.ok(process.argv.length <= 3 && ['17', '18'].includes(major), 'Expected PostgreSQL 17 or 18')
const postgres = major === '18'
  ? 'postgres:18.7-bookworm@sha256:d010eedf02d9fddccef1645e12d6ea4154b2b412606e130bc2149740613fcbc0'
  : readFileSync('compose.public.yaml', 'utf8')
      .match(/image: (postgres:17-bookworm@sha256:[a-f0-9]{64})/)[1]
const cert = resolve('.cache', tag + '.crt')
const env = {
  ...process.env,
  MPS_OWNER: 'demo_owner',
  RISKLENS_MODE: 'public',
  RISKLENS_DB_HOST: 'db-test',
  RISKLENS_DB_NAME: 'risklens',
  RISKLENS_DB_APP_USER: 'risklens_public',
  PGSSLROOTCERT: '/tmp/demo.crt',
}
const extra = ['MPS_OWNER_PASSWORD', 'RISKLENS_MIGRATOR_PASSWORD', 'RISKLENS_WRITER_PASSWORD']
for (const key of [...extra, 'POSTGRES_PASSWORD', 'RISKLENS_APP_PASSWORD']) {
  env[key] = randomBytes(32).toString('hex')
}

// Forward names only. The web service never receives initialization credentials.
const pass = (...keys) => keys.flatMap(key => ['-e', key])
const runtime = [
  '--network', tag, '-v', cert + ':/tmp/demo.crt:ro',
  ...pass('RISKLENS_MODE', 'RISKLENS_DB_HOST', 'RISKLENS_DB_NAME',
    'RISKLENS_DB_APP_USER', 'RISKLENS_APP_PASSWORD', 'PGSSLROOTCERT'),
]
const setup = ['-v', resolve('scripts/public') + ':/setup:ro']
let phase = 'build'

function docker(args, input) {
  const r = spawnSync('docker', args, {
    env, input, encoding: 'utf8', timeout: 600000, windowsHide: true,
  })
  if (r.status !== 0) {
    if (args.includes('/setup/initialize.py')) {
      console.error(r.stdout, r.stderr?.match(/Initialization stopped[^\n]*/)?.[0])
    }
    throw Error('Docker ' + args[0] + ' failed during ' + phase)
  }
  return r.stdout.trim()
}

function psql(sql) {
  return docker(['exec', '-i', pg, 'psql', '-XAtq', '-U', 'postgres',
    '-d', 'postgres', '-v', 'ON_ERROR_STOP=1'], sql)
}

// Use only the temporary cluster. The archive never leaves the container.
function checkRecovery() {
  phase = 'disposable recovery'
  const script = readFileSync('scripts/recovery.sh', 'utf8')
  const recovery = (action, name) => docker([
    'exec', '-i', pg, 'sh', '-s', '--', action, 'public_check', name,
  ], script)
  const digest = recovery('backup', 'risklens')
  assert.match(digest, /^[0-9a-f]{64}  \/tmp\/risklens-public_check\.dump$/)
  docker(['exec', '-i', pg, 'sha256sum', '-c', '-'], digest + '\n')
  psql('CREATE DATABASE recovery_test OWNER demo_owner;')
  recovery('restore', 'recovery_test')
  const snapshot = (name) => docker([
    'exec', '-i', pg, 'psql', '-XAtq', '-U', 'postgres', '-d', name, '-v', 'ON_ERROR_STOP=1',
  ], [
    "SELECT version_num FROM public.alembic_version;",
    "SELECT count(*) FROM public.web_sessions;",
    "SELECT count(*) FROM risklens_demo.runs;",
    "SELECT count(*) FROM risklens_demo.run_exports WHERE prebuilt AND version=3;",
    "SELECT has_table_privilege('risklens_public','risklens_demo.runs','SELECT')",
    "AND NOT has_table_privilege('risklens_public','public.web_sessions','SELECT');",
    "SELECT format('SELECT %L, count(*), encode(sha256(convert_to(string_agg(row_hash, '''' ORDER BY row_hash), ''UTF8'')), ''hex'')",
    "FROM (SELECT encode(sha256(convert_to(to_jsonb(t)::text, ''UTF8'')), ''hex'') row_hash FROM public.%I t) s', tablename, tablename)",
    "FROM pg_tables WHERE schemaname='public' ORDER BY tablename",
    "\\gexec",
  ].join('\n'))
  const original = snapshot('risklens')
  assert.ok(original.startsWith('0010_availability\n0\n3\n27\nt\n'))
  assert.ok(snapshot('recovery_test') === original, 'Restored table digests differ')
  console.log('Backup checksum, migration head, restored permissions and table digests verified')
}

async function waitFor(probe) {
  for (let i = 0; i < 60; i++) {
    try {
      if (await probe()) return
    } catch {
      // The service may still be starting.
    }
    await sleep(1000)
  }
  throw Error('Not ready during ' + phase)
}

async function checkApi(base) {
  const get = path => fetch(base + path, { signal: AbortSignal.timeout(10000) })
  await waitFor(async () => (await get('/api/ready')).ok)
  async function runs() {
    const response = await get('/api/demo/runs')
    assert.equal(response.status, 200)
    return response.json()
  }
  const before = await runs()
  assert.equal(before.length, 3)
  const first = before[0]
  assert.equal(first.snapshot, '200912')
  assert.equal(first.k, 10)
  assert.equal(first.portfolios.length, 16)
  assert.equal(first.portfolios.reduce((n, p) => n + p.loans, 0), 840)
  const results = await (await get('/api/demo/runs/' + first.run_id + '/outcomes')).json()
  assert.equal(results.total_net_loss_cents, 31760350)
  assert.deepEqual(results.methods.map(m => m.capture_pct.toFixed(2)),
    ['60.86', '77.16', '70.25', '40.47'])
  for (const path of ['/api/experiments', '/api/backtests', '/api/runs/' + first.run_id + '/exports']) {
    assert.equal((await fetch(base + path, { method: 'POST' })).status, 403)
  }

  phase = 'database reconnect'
  const readers = " FROM pg_stat_activity WHERE usename='risklens_public'"
  assert.ok(psql("SELECT pg_terminate_backend(pid,5000)" + readers + " AND state='idle'").includes('t'))
  assert.equal((await get('/api/health')).status, 200)
  assert.equal(psql('SELECT count(*)' + readers), '0')
  assert.deepEqual(await runs(), before)
  console.log('No health probe SQL. Recovered stale TLS connections.')
}

async function browsers(base) {
  phase = 'compiled frontend'
  for (const project of ['desktop', 'narrow']) {
    // Both viewports share a single proxy peer. Respect the default 60/minute limit.
    if (project === 'narrow') await sleep(61000)
    const result = spawnSync(process.execPath, [
      'node_modules/playwright/cli.js', 'test', 'public.e2e.ts',
      '--config', 'playwright.public.config.ts', '--project', project,
    ], {
      cwd: 'frontend', env: { ...process.env, MPS_TEST_API: base },
      stdio: 'inherit', timeout: 600000,
    })
    assert.equal(result.status, 0)
  }
}

const cleanup = []
try {
  docker(['build', '--target', 'runtime', '-t', tag, 'backend'])
  cleanup.push(() => docker(['image', 'rm', tag]))
  docker(['network', 'create', tag])
  cleanup.push(() => docker(['network', 'rm', tag]))

  phase = 'ephemeral Postgres ' + major + ' with TLS'
  const init = [
    'openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=db-test ' +
      '-addext subjectAltName=DNS:db-test -keyout /tls/server.key -out /tls/server.crt 2>/dev/null',
    'chown postgres /tls/server.key',
    'chmod 600 /tls/server.key',
    'exec docker-entrypoint.sh postgres -c ssl=on ' +
      '-c ssl_cert_file=/tls/server.crt -c ssl_key_file=/tls/server.key',
  ]
  docker(['run', '-d', '--name', pg, '--network', tag, '--network-alias', 'db-test',
    '--tmpfs', major === '18' ? '/var/lib/postgresql' : '/var/lib/postgresql/data',
    '--tmpfs', '/tls', ...pass('POSTGRES_PASSWORD'),
    postgres, 'bash', '-ec', init.join(' && ')])
  cleanup.push(() => docker(['rm', '-f', pg]))
  await waitFor(() => docker(['exec', pg, 'pg_isready', '-h', '127.0.0.1', '-U', 'postgres']))
  mkdirSync('.cache', { recursive: true })
  writeFileSync(cert, docker(['exec', pg, 'cat', '/tls/server.crt']) + '\n', { flag: 'wx' })
  cleanup.push(() => unlinkSync(cert))
  const version = psql('SHOW server_version_num;')
  assert.equal(Math.floor(Number(version) / 10000), Number(major))
  console.log('Disposable PostgreSQL server version', version)
  // Emulate the provider's owner. Only this disposable cluster uses postgres.
  psql("CREATE ROLE demo_owner LOGIN CREATEROLE PASSWORD '" + env.MPS_OWNER_PASSWORD +
    "';\nCREATE DATABASE risklens OWNER demo_owner;")

  phase = 'non-superuser bootstrap'
  if (major === '18') {
    // Simulate Neon generating new passwords while all logins are disabled.
    const roles = (action) => docker(['run', '--rm', ...runtime, ...setup,
      ...pass('MPS_OWNER', 'MPS_OWNER_PASSWORD'), tag, 'python', '/setup/neon_roles.py', action])
    roles('prepare')
    assert.equal(psql("SELECT count(*) FROM pg_roles WHERE starts_with(rolname,'risklens_') AND NOT rolcanlogin"), '4')
    for (const [role, key] of [
      ['risklens_migrator', 'RISKLENS_MIGRATOR_PASSWORD'],
      ['risklens_writer', 'RISKLENS_WRITER_PASSWORD'],
      ['risklens_public', 'RISKLENS_APP_PASSWORD'],
    ]) {
      // These generated hex values exist only in this disposable cluster.
      psql("ALTER ROLE " + role + " PASSWORD '" + env[key] + "';")
    }
    roles('activate')
    console.log('Verified disabled role provisioning and activation')
  }
  for (let i = 0; i < 2; i++) {
    console.log(docker(['run', '--rm', ...runtime, ...setup, ...pass('MPS_OWNER', ...extra),
      tag, 'python', '/setup/initialize.py']))
  }
  phase = 'permission tests'
  console.log(docker(['run', '--rm', ...runtime, ...setup, tag, 'python', '/setup/test_reader.py']))
  checkRecovery()
  phase = 'runtime'
  docker(['run', '-d', '--name', web, ...runtime, '--memory=512m', '--memory-swap=512m',
    '--read-only', '--tmpfs', '/tmp:rw,size=32m', '-p', '127.0.0.1::8000', tag])
  cleanup.push(() => docker(['rm', '-f', web]))
  const addr = docker(['port', web, '8000/tcp'])
  assert.match(addr, /^127\.0\.0\.1:\d+$/)
  const base = 'http://' + addr
  await checkApi(base)
  await browsers(base)
  console.log('API cgroup peak bytes', docker(['exec', web, 'cat', '/sys/fs/cgroup/memory.peak']))
  assert.equal(docker(['inspect', '-f', '{{.State.OOMKilled}}', web]), 'false')
} finally {
  for (const release of cleanup.reverse()) {
    try {
      release()
    } catch {
      console.error('Check temporary resources for', tag)
      process.exitCode = 1
    }
  }
}
