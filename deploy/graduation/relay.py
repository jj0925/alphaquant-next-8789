"""SSH stdio only. No public endpoint. Claim one pending E review at a time."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def cloud():
    root = Path('/var/lib/aqgrad/e-outbox')
    root.mkdir(mode=0o700, exist_ok=True)
    for _ in range(240):
        for item in root.glob('*.request'):
            claimed = item.with_suffix('.claimed')
            try:
                item.rename(claimed)
            except FileNotFoundError:
                continue
            try:
                obj = json.loads(claimed.read_bytes())
                if obj['deadline'] < time.time() + 30:
                    continue
                print(json.dumps(obj), flush=True)
                line = sys.stdin.buffer.readline(4 * 1024 * 1024)
                if not line or obj['deadline'] <= time.time():
                    return
                response = json.loads(line)
                if response['id'] != obj['id']:
                    raise ValueError('Mismatched review id')
                tmp = item.with_suffix('.tmp')
                tmp.write_bytes(line)
                tmp.replace(item.with_suffix('.response'))
                return
            finally:
                claimed.unlink(missing_ok=True)
        time.sleep(2)


def worker():
    sys.path.insert(0, str(Path(sys.argv[2]).resolve() / 'scripts'))
    from r3_transport import CodexTransport
    policy = Path(sys.argv[2]) / 'config/evaluation/extension-v1'
    fixed = json.loads((policy/'rubric.json').read_bytes())['review_model']
    prefix = (policy/'prompt.md').read_text(encoding='utf8')
    command = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
               '-o', 'UserKnownHostsFile="' + sys.argv[3] + '"', '-o', 'ServerAliveInterval=15',
               '-o', 'ServerAliveCountMax=3', '-o', 'ConnectTimeout=8', '-i', sys.argv[4],
               sys.argv[5], 'sudo -Hu aqgrad /usr/bin/python3 /opt/aq-graduation/relay.py cloud']
    while True:
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            line = proc.stdout.readline(8 * 1024 * 1024)
            if line:
                obj = json.loads(line)
                if (obj['model'] != fixed or not obj['prompt'].startswith(prefix)
                        or hashlib.sha256(obj['prompt'].encode()).hexdigest() != obj['digest']):
                    raise ValueError('Unrecognized E policy')
                remaining = int(obj['deadline'] - time.time()) - 10
                if remaining > 15:
                    transport = CodexTransport(model=fixed['id'], effort=fixed['effort'])
                    result = transport(obj['prompt'], timeout=min(remaining, 300))
                    reply = {k: result[k] for k in ('status','thread','messages','usage','exit_code')}
                    reply.update(id=obj['id'], cli=transport.version)
                    proc.stdin.write(json.dumps(reply).encode() + b'\n')
                    proc.stdin.flush()
            proc.stdin.close()
        time.sleep(10 if proc.returncode else 1)

if __name__ == '__main__':
    if sys.argv[1] == 'cloud':
        cloud()
    elif sys.argv[1] == 'worker':
        worker()
