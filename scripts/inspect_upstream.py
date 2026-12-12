"""Download pinned public source text for inspection only; never import upstream."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'evidence' / '2026-11-14'


def fetch(url):
    with urlopen(Request(url, headers={'User-Agent': 'AlphaQuant-source-audit'}), timeout=35) as response:
        return response.read()


def main():
    discovered = json.loads((EVIDENCE / 'upstream-discovery.json').read_text(encoding='utf-8-sig'))
    jobs = []
    for item in discovered:
        repo, commit = item['repo'], item['commit']
        folder = repo.split('/')[-1]
        tree_bytes = fetch(f'https://api.github.com/repos/{repo}/git/trees/{commit}?recursive=1')
        tree = json.loads(tree_bytes)
        (EVIDENCE / (repo.split('/')[-1].lower() + '-tree.json')).write_bytes(tree_bytes)
        paths = [entry['path'] for entry in tree['tree'] if entry['type'] == 'blob']
        (EVIDENCE / (repo.split('/')[-1].lower() + '-paths.txt')).write_text('\n'.join(paths), encoding='utf-8')
        for path in paths:
            common = path in {'README.md', 'LICENSE', 'pyproject.toml', 'setup.py', 'setup.cfg', 'requirements.txt'}
            if repo.endswith('RD-Agent'):
                selected = (path.startswith(('rdagent/core/', 'rdagent/scenarios/qlib/', 'rdagent/app/qlib_rd_loop/',
                    'rdagent/components/workflow/', 'rdagent/oai/', 'rdagent/utils/env', 'rdagent/components/coder/',
                    'rdagent/utils/workflow/', 'rdagent/components/knowledge_management/', 'rdagent/components/proposal/'))
                    or path.startswith('docs/') and any(word in path.lower() for word in ('qlib', 'install', 'backend', 'quant', 'workflow', 'knowledge'))
                    or path.endswith('Dockerfile') or path in {'rdagent/app/cli.py', 'rdagent/utils/qlib.py',
                    'docs/installation_and_configuration.rst',
                    'rdagent/scenarios/data_science/proposal/exp_gen/trace_scheduler.py'})
            else:
                selected = path in {'qlib/__init__.py', 'qlib/workflow/cli.py', 'qlib/workflow/record_temp.py',
                    'qlib/workflow/task/manage.py', 'examples/benchmarks/LightGBM/workflow_config_lightgbm_Alpha158.yaml',
                    'examples/benchmarks/LightGBM/README.md', 'scripts/get_data.py', 'qlib/tests/data.py',
                    'docs/start/installation.rst', 'docs/start/getdata.rst', 'docs/component/workflow.rst'}
            if (common or selected) and Path(path).suffix in {'.py', '.yaml', '.yml', '.md', '.rst', '.txt', '.toml', '.cfg', ''}:
                jobs.append((repo, commit, path, folder))

    runtime = json.loads((ROOT / 'config' / 'upstream-lock.json').read_text())['qlib_rdagent_worker']['commit']
    jobs.extend(('microsoft/qlib', runtime, path, 'qlib-runtime') for path in [
        'README.md', 'setup.py', 'pyproject.toml', 'qlib/__init__.py', 'qlib/cli/run.py',
        'qlib/workflow/record_temp.py', 'qlib/model/trainer.py', 'qlib/contrib/data/loader.py'])

    def download(job):
        repo, commit, path, folder = job
        url = f'https://raw.githubusercontent.com/{repo}/{commit}/{path}'
        content = fetch(url)
        dest = ROOT / '.upstream' / folder / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
        return {'repo': repo, 'commit': commit, 'path': path, 'local_folder': folder, 'url': url,
                'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest()}

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        manifest = list(executor.map(download, jobs))
    (EVIDENCE / 'source-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps({'files': len(manifest), 'bytes': sum(m['bytes'] for m in manifest)}))


if __name__ == '__main__':
    main()
