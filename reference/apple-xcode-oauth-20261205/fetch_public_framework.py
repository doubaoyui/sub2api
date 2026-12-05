"""Download bounded public decompilation artifacts for static inspection only."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit
import urllib.request

REPO = 'EthanArbuckle/iPhone18-3_26.1_23B85_Restore'
REF = '90aa0cfe59d9682b4265e1354c8b19ec3c7823ab'
allowed = {'ModelManagerServices','GenerativeModelsFoundation','ModelCatalog','GenerativeAssistantSettings','IntelligencePlatformCompute','GenerativePartnerServiceUI','Anvil'}
root = Path(__file__).resolve().parent/'public-evidence'
root.mkdir(exist_ok=True)
files=[]
for name in sys.argv[1:]:
    if name not in allowed:raise SystemExit('Unexpected framework')
    path=f'repos/{REPO}/contents/System/Library/PrivateFrameworks/{name}.framework/{name}?ref={REF}'
    result=subprocess.run(['gh','api',path],capture_output=True,text=True,encoding='utf-8',check=True)
    items=json.loads(result.stdout)
    files.extend(x for x in items if x['type']=='file' and x['name'].endswith('.mm'))
if sum(x['size'] for x in files)>32*1024*1024:raise SystemExit('Aggregate size cap exceeded')

def fetch(item):
    url=item['download_url']
    if urlsplit(url).hostname!='raw.githubusercontent.com':raise ValueError('Unexpected source')
    target=root/item['name']
    cached=target.exists() and target.stat().st_size==item['size']
    if cached:content=target.read_bytes()
    else:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({'https':'http://127.0.0.1:7897'}))
        with opener.open(url,timeout=30) as response:content=response.read(12*1024*1024+1)
        if len(content)!=item['size'] or len(content)>12*1024*1024:raise ValueError('Artifact size mismatch')
        target.write_bytes(content)
    return {'file':item['name'],'source':url,'bytes':len(content),'sha256':hashlib.sha256(content).hexdigest(),'cached':cached}

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
    results=list(executor.map(fetch,files))
manifest=root/('manifest-'+'-'.join(sys.argv[1:])+'.json')
manifest.write_text(json.dumps({'platform':'iOS 26.1 decompiled binaries, not Xcode source','files':results},indent=2)+'\n',encoding='utf-8')
print(json.dumps({'files':len(results),'downloaded':sum(not x['cached'] for x in results),'total_bytes':sum(x['bytes'] for x in results),'manifest':str(manifest)}))
