"""Verify documentation/source provenance only. No upstream imports or research execution."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'evidence' / '2026-11-14'


def git(*args, input_text=None):
    return subprocess.run(['git', '-C', str(ROOT), *args], input=input_text,
                          text=True, capture_output=True, timeout=10, check=False)


def main():
    checks = []
    output_path = EVIDENCE / 'workspace-verification.json'
    if not output_path.exists():
        output_path.write_text('{}', encoding='utf-8')

    def record(name, ok, detail=None):
        checks.append({'check': name, 'passed': bool(ok), 'detail': detail})

    json_files = list(ROOT.glob('config/*.json')) + list(EVIDENCE.glob('*.json'))
    for path in json_files:
        json.loads(path.read_text(encoding='utf-8-sig'))
    record('json_parse', True, len(json_files))

    manifest = json.loads((EVIDENCE / 'source-manifest.json').read_text())
    source_errors = []
    for item in manifest:
        path = ROOT / '.upstream' / item['local_folder'] / item['path']
        data = path.read_bytes()
        if len(data) != item['bytes'] or hashlib.sha256(data).hexdigest() != item['sha256']:
            source_errors.append(item['path'])
    record('pinned_source_bytes_and_sha256', not source_errors,
           {'files': len(manifest), 'bytes': sum(item['bytes'] for item in manifest), 'errors': source_errors})

    references = json.loads((EVIDENCE / 'source-references.json').read_text())
    reference_errors = []
    audit = (ROOT / 'docs' / 'SOURCE_AUDIT.md').read_text(encoding='utf-8')
    for item in references:
        path = ROOT / '.upstream' / item['local_folder'] / item['path']
        lines = path.read_text(encoding='utf-8-sig').splitlines()
        if not 1 <= item['line'] <= len(lines) or f"[{item['id']}]: {item['url']}" not in audit:
            reference_errors.append(item['id'])
    record('source_reference_locations', not reference_errors, {'count': len(references), 'errors': reference_errors})

    broken = []
    markdown_files = [ROOT / 'README.md', ROOT / 'AGENTS.md', ROOT / 'research' / 'README.md', *ROOT.glob('docs/*.md')]
    for path in markdown_files:
        for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
            if target.startswith(('https://', 'http://', '#')):
                continue
            if not (path.parent / target.split('#', 1)[0]).exists():
                broken.append({'file': path.name, 'target': target})
    record('markdown_local_links', not broken, broken)

    top = git('rev-parse', '--show-toplevel')
    record('independent_git_root', top.returncode == 0 and Path(top.stdout.strip()).resolve() == ROOT.resolve())
    record('no_git_remote', git('remote').stdout.strip() == '')

    ignored = ['.env', '.env.private', '.venv/check', '.upstream/check', 'data/check', 'datasets/check',
               'models/check', 'runs/check', 'private/check', 'research/private.json', 'secrets.key']
    def ignored_paths(paths):
        # NUL-delimited bytes avoid Windows text-mode CRLF becoming part of filenames.
        result = subprocess.run(['git', '-C', str(ROOT), 'check-ignore', '--no-index', '-z', '--stdin'],
                                input=('\0'.join(paths) + '\0').encode(), capture_output=True, timeout=10)
        if result.returncode not in (0, 1):
            raise RuntimeError(result.stderr.decode(errors='replace'))
        return set(filter(None, result.stdout.decode().split('\0')))

    record('private_and_large_paths_ignored', ignored_paths(ignored) == set(ignored))
    record('templates_trackable', not ignored_paths(['.env.example', 'config/requirements-upstream.in.example']))

    installed = {}
    for package in ['rdagent', 'pyqlib', 'numpy', 'pandas']:
        try:
            installed[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            installed[package] = None
    record('no_research_dependencies_installed_in_new_venv', not any(installed.values()), installed)

    staged = git('ls-files', '--cached').stdout.splitlines()
    unsafe = [name for name in staged if name.startswith(('.venv/', '.upstream/', 'data/', 'private/', 'runs/'))
              or Path(name).suffix in {'.key', '.pem', '.pkl', '.h5', '.parquet', '.zip'}]
    record('no_private_or_large_staged_payloads', not unsafe, {'tracked_or_staged_files': len(staged), 'errors': unsafe})

    record('source_pins_not_launch_authorization',
           json.loads((ROOT / 'config' / 'upstream-lock.json').read_text())['launch_authorized'] is False)
    report = {'scope': 'delivery integrity only; no research or integration executed',
              'all_passed': all(check['passed'] for check in checks), 'checks': checks}
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report['all_passed'] else 1)


if __name__ == '__main__':
    main()
