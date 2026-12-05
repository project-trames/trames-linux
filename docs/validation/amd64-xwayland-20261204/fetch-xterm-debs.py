from pathlib import Path
import hashlib,io,json,lzma,subprocess,urllib.request
base=Path(__file__).resolve().parent
wanted={'xterm','libxaw7','libxmu6','libxt6t64','libutempter0','libxft2','libxinerama1','libxpm4','libice6','libsm6'}
records=[]
for block in lzma.open(base/'alsa-packages.xz','rt').read().split('\n\n'):
 d={}
 for line in block.splitlines():
  if ': ' in line and not line.startswith(' '):
   k,v=line.split(': ',1);d[k]=v
 if d.get('Package') in wanted: records.append(d)
assert {d['Package'] for d in records}==wanted
cache=base/'xterm-debs';cache.mkdir(exist_ok=True)
root=base/'xterm-sysroot';root.mkdir(exist_ok=True)
for d in records:
 url='https://deb.debian.org/debian/'+d['Filename'];p=cache/Path(d['Filename']).name
 if not p.exists():
  print('Downloading',url,flush=True);urllib.request.urlretrieve(url,p)
 raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==d['SHA256']
 assert raw[:8]==b'!<arch>\n';offset=8
 while offset<len(raw):
  header=raw[offset:offset+60];length=int(header[48:58]);name=header[:16].decode().strip().rstrip('/')
  data=raw[offset+60:offset+60+length];offset+=60+length+(length%2)
  if name.startswith('data.tar'):
   archive=cache/(d['Package']+'-'+name);archive.write_bytes(data)
   subprocess.run(['tar','-xf',str(archive),'-C',str(root)],check=True)
   archive.unlink();break
 else: raise ValueError('missing data archive')
 print('Verified/extracted',d['Package'],d['Version'],flush=True)
(base/'xterm-package-sources.json').write_text(json.dumps({'index_sha256':hashlib.sha256((base/'alsa-packages.xz').read_bytes()).hexdigest(),'packages':[{k:d.get(k) for k in ['Package','Version','Filename','SHA256','Size','Depends']} for d in records]},indent=2)+'\n')
