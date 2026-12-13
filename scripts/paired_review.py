"""Optional SSH worker when the dedicated Azure CLI has not been signed in."""
from pathlib import Path
import hashlib
import json
import os
import secrets
import subprocess
import time


def run_review(transport, prompt, timeout):
    queue = os.environ.get('AQ_E_OUTBOX')
    if not queue or subprocess.run([transport.exe, 'login', 'status'], capture_output=True, timeout=15).returncode == 0:
        return transport(prompt, timeout=timeout)
    root = Path(queue)
    root.mkdir(mode=0o700, exist_ok=True)
    ident = secrets.token_hex(24)
    request = root / (ident + '.request')
    response = request.with_suffix('.response')
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    payload = dict(id=ident, digest=digest, prompt=prompt, deadline=time.time()+timeout,
                   model=dict(id=transport.model, effort=transport.effort))
    tmp = request.with_suffix('.sending')
    try:
        tmp.write_text(json.dumps(payload), encoding='utf8')
        tmp.replace(request)
        while time.time() < payload['deadline']:
            if response.exists():
                result = json.loads(response.read_bytes())
                if result['id'] != ident:
                    raise ValueError('E response id mismatch')
                transport.config.update(execution='paired-ssh-worker', cli=result['cli'])
                return result
            time.sleep(1)
        raise TimeoutError('E worker unavailable or timeout')
    finally:
        for p in (tmp, request, response):
            p.unlink(missing_ok=True)
