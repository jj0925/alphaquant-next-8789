"""Bounded read-only probes. No service start, dependency installation, or model call."""
import concurrent.futures
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def probe(name, args, timeout=8):
    started = time.monotonic()
    try:
        result = subprocess.run(args, capture_output=True, timeout=timeout, shell=False)
        return {'name': name, 'command': args, 'exit_code': result.returncode,
                'stdout': result.stdout.decode('utf-16' if b'\x00' in result.stdout[:100] else 'utf-8', errors='replace').strip(),
                'stderr': result.stderr.decode('utf-8', errors='replace').strip(),
                'seconds': round(time.monotonic() - started, 2)}
    except (subprocess.TimeoutExpired, OSError) as error:
        return {'name': name, 'command': args, 'status': type(error).__name__,
                'seconds': round(time.monotonic() - started, 2)}


def main():
    names = ['git', 'docker', 'wsl', 'conda', 'luna', 'codex', 'node']
    executables = {name: shutil.which(name) for name in names}
    probes = [('git', [executables['git'], '--version'])]
    for name, flags in [('docker', ['version', '--format', '{{json .}}']),
                        ('wsl', ['--status']), ('wsl', ['--list', '--verbose']),
                        ('node', ['--version'])]:
        if executables[name]:
            probes.append((name + ' ' + ' '.join(flags), [executables[name], *flags]))
    # Luna/Codex are detected only; do not launch either CLI.
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        results = list(executor.map(lambda spec: probe(*spec), probes))
    packages = {}
    for name in ['rdagent', 'pyqlib', 'pip', 'setuptools']:
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    report = {'platform': platform.platform(), 'python': sys.version, 'executable': sys.executable,
              'cpu_logical_count': os.cpu_count(), 'disk_free_gib': round(shutil.disk_usage(ROOT).free / 2**30, 2),
              'executables': executables, 'new_venv_packages': packages, 'probes': results,
              'luna_or_codex_launched': False, 'upstream_imported': False}
    destination = ROOT / 'evidence' / '2026-11-14' / 'environment.json'
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
