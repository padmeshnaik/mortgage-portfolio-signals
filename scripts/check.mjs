// Shared by Windows CMD, PowerShell and Linux CI. No development Compose project or .env.
import { randomBytes } from 'node:crypto'
import { spawnSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { arch, cpus, platform, totalmem } from 'node:os'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))
const frontend = fileURLToPath(new URL('../frontend/', import.meta.url))
const id = randomBytes(8).toString('hex')
const env = { ...process.env, CHECK_ID: id }
for (const key of ['POSTGRES', 'APP', 'MIGRATOR', 'WRITER']) {
  env['CHECK_' + key] = randomBytes(32).toString('hex')
}
const mode = process.argv[2] ?? 'all'
if (
  !['all', 'backend', 'browser', 'benchmark', 'history'].includes(mode) ||
  process.argv.length > 3
) {
  console.error('Usage: node scripts/check.mjs [all|backend|browser|benchmark|history]')
  process.exit(2)
}
let stage = 10
function run(cmd, args, options = {}) {
  console.log('>', cmd, ...args)
  const result = spawnSync(cmd, args, {
    cwd: root,
    stdio: 'inherit',
    timeout: 900_000,
    ...options,
  })
  if (result.status !== 0) throw new Error(cmd + ' failed at stage ' + stage)
}
function npm(...args) {
  if (process.platform === 'win32') {
    // npm.cmd is a batch file. Arguments here are fixed script names and flags.
    run('cmd.exe', ['/d', '/c', 'npm.cmd', ...args], { cwd: frontend })
  } else {
    run('npm', args, { cwd: frontend })
  }
}

function stack(kind, task) {
  const project = 'risklens-check-' + id + '-' + kind
  const compose = (...args) =>
    run(
      'docker',
      ['compose', '--env-file', '.env.example', '-p', project, '-f', 'compose.test.yaml', ...args],
      { env },
    )
  const check = (...args) => compose('run', '--rm', '-T', 'checks', ...args)
  let failure
  try {
    stage = 10
    compose('build', 'checks')
    stage = 20
    compose('up', '-d', '--wait', '--wait-timeout', '90', 'db-test', 'redis')
    check('alembic', 'upgrade', 'head')
    check('alembic', 'check')
    check('python', '-m', 'risklens.cli', 'seed-demo', '--seed', '42')
    task(compose, check, project)
  } catch (error) {
    failure = error
  } finally {
    const previous = stage
    stage = 70
    try {
      compose('down', '--timeout', '10', '--rmi', 'local')
    } catch (error) {
      if (!failure) throw error
      console.error('Cleanup failed for disposable project', project)
    }
    stage = previous
  }
  if (failure) throw failure
}

try {
  run('docker', ['compose', 'version'])
  if (mode === 'all' || mode === 'backend' || mode === 'history') {
    stack('unit', (_, check, project) => {
      stage = 30
      if (mode !== 'history') {
        check('ruff', 'check', '.')
        check('ruff', 'format', '--check', '.')
        check('python', '-m', 'risklens.cli', '--help')
        check('pytest', '-q')
      }
      // Enforce the statement budget in CI without publishing local timings.
      check('pytest', process.env.CI ? '-q' : '-qs', 'tests/history_cost.py')
      const script = (name) =>
        readFileSync(new URL(name, import.meta.url), 'utf8').replaceAll('\r', '')
      const input = 'recovery() (\n' + script('recovery.sh') + '\n)\n' + script('test-recovery.sh')
      run(
        'docker',
        [
          'compose',
          '--env-file',
          '.env.example',
          '-p',
          project,
          '-f',
          'compose.test.yaml',
          'exec',
          '-T',
          'db-test',
          'sh',
          '-s',
        ],
        { env, input, stdio: ['pipe', 'inherit', 'inherit'] },
      )
    })
  }
  if (mode === 'all' || mode === 'browser') {
    stage = 40
    if (!existsSync(frontend + 'node_modules/playwright')) npm('ci', '--no-audit', '--no-fund')
    if (mode === 'all') {
      npm('run', 'lint')
      npm('run', 'test:ci')
      npm('run', 'build')
    }
    stack('live', (compose, check, project) => {
      stage = 50
      compose('up', '-d', '--wait', '--wait-timeout', '100', 'worker', 'dispatcher', 'api', 'test')
      check('pytest', '-q', 'tests/worker_smoke.py')
      stage = 60
      const service = spawnSync(
        'docker',
        [
          'ps',
          '-q',
          '--no-trunc',
          '--filter',
          'label=com.docker.compose.project=' + project,
          '--filter',
          'label=com.docker.compose.service=test',
        ],
        { encoding: 'utf8' },
      ).stdout?.trim()
      if (!/^[a-f0-9]{64}$/.test(service)) throw new Error('Missing private test container')
      process.env.RISKLENS_CHECK_CONTAINER = service
      npm('run', 'test:playwright')
    })
  }
  if (mode === 'benchmark') {
    stack('bench', (_, check) => {
      stage = 80
      console.log(
        JSON.stringify({
          os: platform(),
          arch: arch(),
          cpu: cpus()[0]?.model,
          logicalCPUs: cpus().length,
          ramGiB: Math.round(totalmem() / 2 ** 30),
        }),
      )
      check('python', 'tests/benchmark.py')
    })
  }
} catch (error) {
  console.error(error.message)
  process.exitCode = stage
}
