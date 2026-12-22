import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');

function resolvePython() {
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

  for (const cmd of candidates) {
    if (cmd.includes(path.sep) && !fs.existsSync(cmd)) continue;
    const probe = spawnSync(cmd, ['-m', 'pytest', '--version'], { stdio: 'ignore', shell: false });
    if (probe.status === 0) return cmd;
  }
  return null;
}

const pyExe = resolvePython();
if (!pyExe) {
  console.error('pytest not found. Install dependencies into .venv via: .venv/bin/pip install -r backend/requirements.txt');
  process.exit(1);
}

const args = process.argv.slice(2);
const res = spawnSync(pyExe, ['-m', 'pytest', ...(args.length ? args : ['backend/tests', '-v'])], {
  cwd: ROOT_DIR,
  env: {
    ...process.env,
    PYTHONPATH: path.join(ROOT_DIR, 'backend'),
    PYTHONDONTWRITEBYTECODE: '1',
  },
  stdio: 'inherit',
  shell: false,
});

process.exit(res.status ?? 1);
