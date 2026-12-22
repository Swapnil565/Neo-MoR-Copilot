import 'dotenv/config';
import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runStartupPreflight } from './preflight.mjs';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');

function resolvePythonExecutable() {
  const candidates =
    process.platform === 'win32'
      ? [
          path.join(ROOT_DIR, '.venv', 'Scripts', 'python.exe'),
          path.join(ROOT_DIR, 'backend', '.venv', 'Scripts', 'python.exe'),
          'python',
          'python3',
        ]
      : [
          path.join(ROOT_DIR, '.venv', 'bin', 'python'),
          path.join(ROOT_DIR, 'backend', '.venv', 'bin', 'python'),
          'python3',
          'python',
        ];

  for (const candidate of candidates) {
    if (candidate.includes(path.sep) && !fs.existsSync(candidate)) {
      continue;
    }
    const probe = spawnSync(candidate, ['-c', 'import fastapi, uvicorn'], {
      stdio: 'ignore',
      shell: false,
    });
    if (probe.status === 0) {
      return candidate;
    }
  }
  return null;
}

runStartupPreflight({ print: true });

const distIndex = path.join(ROOT_DIR, 'dist', 'index.html');
if (!fs.existsSync(distIndex)) {
  console.log('dist/index.html missing — building Vite frontend bundle first...');
  const viteBin = path.join(ROOT_DIR, 'node_modules', 'vite', 'bin', 'vite.js');
  const buildRes = spawnSync(process.execPath, [viteBin, 'build'], {
    cwd: ROOT_DIR,
    stdio: 'inherit',
    shell: false,
  });
  if (buildRes.status !== 0) {
    process.exit(buildRes.status ?? 1);
  }
}

const pyExe = resolvePythonExecutable();
if (!pyExe) {
  console.error(
    'Unable to locate Python 3.11+ with fastapi & uvicorn installed. Run: python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt',
  );
  process.exit(1);
}

const port = process.env.PORT?.trim() || '3000';
const backendDir = path.join(ROOT_DIR, 'backend');

console.log(`Starting FastAPI + Uvicorn live backend on http://0.0.0.0:${port} using ${pyExe}...`);

const child = spawn(
  pyExe,
  [
    '-m',
    'uvicorn',
    'app.main:app',
    '--app-dir',
    backendDir,
    '--host',
    '0.0.0.0',
    '--port',
    port,
  ],
  {
    cwd: ROOT_DIR,
    env: {
      ...process.env,
      PYTHONPATH: backendDir,
      PYTHONDONTWRITEBYTECODE: '1',
    },
    stdio: 'inherit',
    shell: false,
  },
);

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => {
    if (!child.killed) {
      child.kill(signal);
    }
  });
}

child.on('exit', (code, signal) => {
  if (signal) {
    process.exit(0);
  }
  process.exit(code ?? 0);
});
