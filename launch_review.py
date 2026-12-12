"""Portable presentation wrapper for the 8789 review snapshot."""
import argparse, hashlib, io, json, os, secrets, shutil, sys, tempfile, zipfile
from pathlib import Path
from urllib.parse import urlsplit

code = Path(__file__).resolve().parent
review = code / 'review'
sys.path.insert(0, str(code / 'scripts'))
import serve_scholar_formal as app
from research_evolution import research_evolution

def read(path):
    return json.loads(path.read_bytes())

def check(value, expected):
    if hashlib.sha256(value).hexdigest() != expected:
        raise ValueError('SHA-256 mismatch')

def restore(root, key):
    manifest = read(review / 'manifest.json')
    blocks = []
    for name, digest in manifest['chunks'].items():
        block = (review / name).read_bytes()
        check(block, digest)
        if key:
            blocks.append(block)
    if key:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        data = b''.join(blocks)
        raw = AESGCM(key.read_bytes()).decrypt(data[:12], data[12:], b'8789')
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if sorted(archive.namelist()) != sorted(manifest['files']):
                raise ValueError('Archive inventory mismatch')
            for name, (size, digest) in manifest['files'].items():
                target = (root / name).resolve()
                if not target.is_relative_to(root) or archive.getinfo(name).file_size != size:
                    raise ValueError(name)
                content = archive.read(name)
                check(content, digest)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
    shutil.copytree(review / 'seed', root, dirs_exist_ok=True)
    registry = read(review / 'verification-inputs.json')
    registry['kaggle'].update(allow_submit=False, ledger=str(root/'ledger'))
    (root/'data/verification-inputs.json').write_text(json.dumps(registry), encoding='utf8')
    catalog = app.SolutionCatalog()
    demos = app.Demonstrations(catalog, {'home-aloan-mother':root/'mother'} if key else {},
                               root/'official-score.json', root/'development' if key else None)
    store = app.FormalScholar(root/'data', catalog, demos)
    with store.connect() as db:
        batches = read(review/'exchange.json')
        manifest = read(review/'manifest.json')
        for row in batches['submissions']['rows']:
            check(row['body'].encode(), row['digest'])
            if row['id'][:6] not in ('bdc8a7','e0000b'):
                for item in json.loads(row['body'])['artifacts']:
                    digest = item['sha256']
                    if manifest['files']['data/blobs/'+digest] != [item['bytes'],digest]:
                        raise ValueError('Attachment mismatch')
        for table, batch in batches.items():
            if table not in ('grants','uploads','submissions','audit','hidden_connections',
                             'grant_research_modes','submission_research_modes','e_reconsiderations'):
                raise ValueError(table)
            columns = [c[1] for c in db.execute('pragma table_info('+table+')')]
            db.executemany('INSERT INTO '+table+' VALUES ('+','.join('?' for c in columns)+')',
                           [[row[c] for c in columns] for row in batch['rows']])
        if db.execute('pragma integrity_check').fetchone()[0] != 'ok' or db.execute('pragma foreign_key_check').fetchall():
            raise ValueError('Database integrity')
    return store

def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--key', type=Path)
    cli.add_argument('--check', action='store_true')
    cli.add_argument('--port', type=int, default=8789)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory(prefix='aq-review-') as tmp:
        root = Path(tmp).resolve()
        store = restore(root, args.key)
        (root/'accounts').mkdir()
        login = app.FormalHumanLogin(root/'accounts', True)
        password = secrets.token_urlsafe(24)
        login.create_account('reviewer', password, bootstrap_code=(root/'accounts/human-admin.txt').read_text().strip())
        user = login.identity(login.login('reviewer', password)['session'])
        if args.check:
            for obj in (store.human_records(user),store.human_progress_v2(user),research_evolution(store,user)):
                print({k:len(v) for k,v in obj.items() if isinstance(v,list)})
                json.dumps(obj, allow_nan=False)
            return
        print('Local reviewer /',password,flush=True)
        serve(root,args.port)

def serve(root,port):
    mode='studio'
    vault=root
    class Loop(getattr(app,'FormalHTTPServer',app.ThreadingHTTPServer)):
     request_queue_size=64
     def __init__(self,addr,handler):
      super().__init__(('127.0.0.1',port),handler)
    app.ThreadingHTTPServer=app.FormalHTTPServer=Loop
    class Presentation(app.FormalReader):
     def send_json(self,body,*args,**kwargs):
      if urlsplit(self.path).path=='/api/h/session' and isinstance(body,dict):
       body={**body,'presentation':True,'preview':mode}
      return super().send_json(body,*args,**kwargs)
     def deny(self):
      return self.send_json({'error':'獨立展示副本僅供閱讀。'},403)
     def do_POST(self):
      if urlsplit(self.path).path not in ('/api/h/session','/api/h/logout'):return self.deny()
      super().do_POST()
     def do_GET(self):
      if urlsplit(self.path).path.startswith('/api/s/'):return self.deny()
      super().do_GET()
     do_PUT=deny
    app.FormalReader=Presentation
    app.COOKIE='aq_presentation_'+mode
    sys.argv=['serve_scholar_formal.py','--port','0','--accounts',str(root/'accounts'),'--data',str(root/'data'),'--official-receipt',str(root/'official-score.json'),'--mother-root',str(vault/'mother'),'--demonstration-development',str(root/'development')]
    app.main()

if __name__ == '__main__':
    main()

