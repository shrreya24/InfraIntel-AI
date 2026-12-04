import { spawn, spawnSync } from 'node:child_process';
import { constants, copyFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { loadEnvFile } from 'node:process';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../', import.meta.url));
const windows = process.platform === 'win32';
const venv = join(root, '.venv');
const python = windows ? join(venv, 'Scripts', 'python.exe') : join(venv, 'bin', 'python');
const backend = join(root, 'backend');
const frontend = join(root, 'frontend');
const envFile = join(root, '.env');
const npmCli = process.env.npm_execpath;
const [action, ...args] = process.argv.slice(2);

function run(program, args, cwd = root, env = process.env) {
  const result = spawnSync(program, args, { cwd, env, stdio: 'inherit' });
  if (result.error) throw result.error;
  if (result.status !== 0) {
    throw new Error(program + ' failed (' + (result.status ?? result.signal) + ').');
  }
}

function isPython311(program, args = []) {
  const result = spawnSync(program, [...args, '--version'], { encoding: 'utf8' });
  return result.status === 0 && /^Python 3\.11\.\d+/.test(result.stdout);
}

function findPython311() {
  const local = join(root, '.tools', 'python311', windows ? 'python.exe' : 'bin/python3.11');
  const candidates = [[local], ['python3.11'], ['python3'], ['python']];
  if (windows) candidates.splice(1, 0, ['py', '-3.11']);

  const override = process.env.PYTHON311;
  const match = (override ? [[override]] : candidates)
    .find(([program, ...args]) => isPython311(program, args));
  if (!match) throw new Error('Install CPython 3.11 or set PYTHON311 to its executable path.');
  return match;
}

function tesseractCommand() {
  const override = process.env.TESSERACT_CMD;
  if (override) return override;

  const command = spawnSync('tesseract', ['--version'], { stdio: 'ignore' });
  if (command.status === 0) return 'tesseract';

  if (windows && process.env.ProgramFiles) {
    const installed = join(process.env.ProgramFiles, 'Tesseract-OCR', 'tesseract.exe');
    if (existsSync(installed)) return installed;
  }
  throw new Error('Install Tesseract OCR or set TESSERACT_CMD to its executable path.');
}

function setup() {
  run('git', ['--version']);
  if (existsSync(python)) {
    if (!isPython311(python)) {
      throw new Error('Move the existing .venv aside and rerun setup with Python 3.11.');
    }
  } else {
    const [program, ...args] = findPython311();
    run(program, [...args, '-m', 'venv', venv]);
  }
  run(python, ['--version']);
  run(python, ['-m', 'pip', '--version']);

  try {
    copyFileSync(join(root, '.env.example'), envFile, constants.COPYFILE_EXCL);
  } catch (error) {
    if (error.code !== 'EEXIST') throw error;
  }

  run(tesseractCommand(), ['--version']);

  const requirements = join(backend, 'requirements.txt');
  if (existsSync(requirements)) {
    const hasTorch = spawnSync(python, ['-c', 'import importlib.util; raise SystemExit(importlib.util.find_spec("torch") is None)']).status === 0;
    if (!hasTorch && process.platform !== 'darwin') {
      run(python, ['-m', 'pip', 'install', '--index-url', 'https://download.pytorch.org/whl/cpu', 'torch>=2.8,<3'], backend);
    }
    run(python, ['-m', 'pip', 'install', '-r', requirements], backend);
    run(python, ['-c', 'from app.embeddings import get_model; get_model()'], backend);
  }
  if (existsSync(join(frontend, 'package.json'))) {
    const command = existsSync(join(frontend, 'package-lock.json')) ? 'ci' : 'install';
    run(process.execPath, [npmCli, command], frontend);
  }
  console.log('Setup complete.');
}

function start(reload) {
  if (!existsSync(python)) throw new Error('Run npm run setup first.');
  const vite = join(frontend, 'node_modules', 'vite', 'bin', 'vite.js');
  if (!existsSync(vite)) throw new Error('Run npm run setup to install Vite.');

  const apiArgs = ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000'];
  if (reload) apiArgs.push('--reload');
  const apiEnv = { ...process.env, TESSERACT_CMD: tesseractCommand() };
  const frontendEnv = { ...process.env };
  delete frontendEnv.DATABASE_URL;
  delete frontendEnv.GEMINI_API_KEY;
  delete frontendEnv.GOOGLE_API_KEY;
  run(python, ['-m', 'alembic', 'upgrade', 'head'], backend);
  run(python, ['-m', 'app.seed'], backend);
  if (!reload) run(process.execPath, [vite, 'build'], frontend, frontendEnv);

  const services = [
    spawn(python, apiArgs, { cwd: backend, env: apiEnv, stdio: 'inherit' }),
    spawn(python, ['-m', 'app.worker'], { cwd: backend, env: apiEnv, stdio: 'inherit' }),
    spawn(process.execPath, reload ? [vite] : [vite, 'preview'], { cwd: frontend, env: frontendEnv, stdio: 'inherit' }),
  ];
  let stopping = false;
  function stop(code) {
    if (stopping) return;
    stopping = true;
    process.exitCode = code;
    for (const service of services) {
      if (!service.pid || service.exitCode !== null || service.signalCode !== null) continue;
      if (windows) {
        spawnSync('taskkill.exe', ['/PID', String(service.pid), '/T', '/F'], { stdio: 'ignore' });
      } else {
        service.kill('SIGTERM');
      }
    }
  }
  for (const service of services) {
    service.on('error', (error) => {
      console.error(error.message);
      stop(1);
    });
    service.on('exit', (code) => stop(code ?? 1));
  }
  process.once('SIGINT', () => stop(130));
  process.once('SIGTERM', () => stop(143));
}

try {
  if (existsSync(envFile)) loadEnvFile(envFile);
  switch (action) {
    case 'setup':
      setup();
      break;
    case 'start':
    case 'dev':
      start(action === 'dev');
      break;
    case 'test':
      if (!existsSync(python)) throw new Error('Run npm run setup first.');
      run(python, ['-m', 'pytest', ...args], backend);
      if (args.length === 0) run(process.execPath, [npmCli, 'test'], frontend);
      break;
    default:
      throw new Error('Choose setup, start, dev, or test.');
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
