import 'dotenv/config';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT_DIR = path.resolve(__dirname, '..');

function isPlaceholder(value) {
  if (!value) return true;
  const trimmed = value.trim();
  return (
    trimmed.length === 0 ||
    trimmed.startsWith('MY_') ||
    trimmed === 'your-key' ||
    trimmed === 'YOUR_API_KEY'
  );
}

function detectPythonWithFastAPI() {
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
    if (cmd.includes(path.sep) && !fs.existsSync(cmd)) {
      continue;
    }
    const ver = spawnSync(cmd, ['--version'], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
      shell: false,
    });
    if (ver.status !== 0) continue;
    const pkgProbe = spawnSync(cmd, ['-c', 'import fastapi, uvicorn, pydantic, sqlite3'], {
      stdio: 'ignore',
      shell: false,
    });
    const version = `${ver.stdout || ''}${ver.stderr || ''}`.trim();
    if (pkgProbe.status === 0) {
      return { ok: true, fastapiReady: true, command: cmd, version };
    }
  }

  for (const cmd of ['python3', 'python']) {
    const ver = spawnSync(cmd, ['--version'], {
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
      shell: false,
    });
    if (ver.status === 0) {
      return {
        ok: true,
        fastapiReady: false,
        command: cmd,
        version: `${ver.stdout || ''}${ver.stderr || ''}`.trim(),
      };
    }
  }

  return { ok: false, fastapiReady: false, command: null, version: null };
}

export function runStartupPreflight({ print = true } = {}) {
  const envPath = path.join(ROOT_DIR, '.env');
  const hasEnvFile = fs.existsSync(envPath);
  const pythonInfo = detectPythonWithFastAPI();

  const geminiConfigured = !isPlaceholder(process.env.GEMINI_API_KEY);
  const twelveDataConfigured = !isPlaceholder(process.env.TWELVE_DATA_API_KEY);
  const alphaVantageConfigured = !isPlaceholder(process.env.ALPHA_VANTAGE_API_KEY);
  const port = process.env.PORT?.trim() || '3000';
  const corsOrigins = process.env.CORS_ORIGINS?.trim() || 'http://localhost:3000 (default)';
  const appUrl = process.env.APP_URL?.trim() || `http://localhost:${port} (default)`;

  const missingRequired = [];
  if (!geminiConfigured) {
    missingRequired.push('GEMINI_API_KEY (required for live natural-language AI prompts)');
  }

  const missingOptional = [];
  if (!twelveDataConfigured) {
    missingOptional.push('TWELVE_DATA_API_KEY (optional — enables Twelve Data provider)');
  }
  if (!alphaVantageConfigured) {
    missingOptional.push('ALPHA_VANTAGE_API_KEY (optional — reference status only)');
  }

  const runtimeBlockers = [];
  if (!pythonInfo.ok) {
    runtimeBlockers.push('Python 3.11+ executable not found on PATH.');
  } else if (!pythonInfo.fastapiReady) {
    runtimeBlockers.push(
      'FastAPI / Uvicorn dependencies missing in Python environment. Run: .venv/bin/pip install -r backend/requirements.txt',
    );
  }

  if (print) {
    const lines = [
      '',
      '==================================================================',
      ' MoR Copilot — Startup Preflight Check (FastAPI Live Runtime)',
      '==================================================================',
      ` Backend    : FastAPI + Uvicorn + Pydantic v2 + SQLite`,
      ` Python     : ${pythonInfo.ok ? `${pythonInfo.version} (${pythonInfo.command}) ${pythonInfo.fastapiReady ? '[OK]' : '[MISSING FASTAPI]'}` : 'NOT FOUND [ISSUE]'}`,
      ` .env file  : ${hasEnvFile ? 'Found (.env)' : 'Not found (using process env / defaults)'}`,
      ` Port       : ${port} | APP_URL: ${appUrl}`,
      ` CORS       : ${corsOrigins}`,
      '------------------------------------------------------------------',
      ` GEMINI_API_KEY        : ${geminiConfigured ? 'Configured [OK]' : 'Missing [DEMO MODE]'}`,
      ` TWELVE_DATA_API_KEY   : ${twelveDataConfigured ? 'Configured [OK]' : 'Not set [optional]'}`,
      ` ALPHA_VANTAGE_API_KEY : ${alphaVantageConfigured ? 'Configured [OK]' : 'Not set [optional]'}`,
      '------------------------------------------------------------------',
    ];

    if (geminiConfigured) {
      lines.push(' Mode       : FULL AI + IN-PROCESS PYTHON BSM ENGINE');
    } else {
      lines.push(' Mode       : NO-KEY DEMO MODE (API keys missing — no secret exposed)');
      lines.push(' Working    : Manual Strategy Lab, Market Overview (Yahoo delayed /');
      lines.push('              Mock fallback), Simulated Options Chain, Saved Strategies,');
      lines.push('              Pre-flight Guardrails, Execution Traces, 22-case Evals.');
      lines.push(' Needs key  : Live natural-language AI prompts require GEMINI_API_KEY');
      lines.push('              in .env (see .env.example).');
    }

    if (runtimeBlockers.length > 0) {
      lines.push('------------------------------------------------------------------');
      lines.push(' Runtime Warnings:');
      for (const b of runtimeBlockers) {
        lines.push(`  - ${b}`);
      }
    }

    lines.push('==================================================================');
    lines.push('');
    console.log(lines.join('\n'));
  }

  return {
    ok: runtimeBlockers.length === 0,
    pythonInfo,
    hasEnvFile,
    geminiConfigured,
    twelveDataConfigured,
    alphaVantageConfigured,
    missingRequired,
    missingOptional,
    runtimeBlockers,
  };
}

const isDirectExecution =
  process.argv[1] && path.resolve(process.argv[1]) === path.resolve(__filename);

if (isDirectExecution) {
  const result = runStartupPreflight({ print: true });
  process.exit(result.ok ? 0 : 1);
}
