from pathlib import Path
import json,zipfile,hashlib,shutil
root=Path.cwd();out=root/'output/asset-parts-0.2.4';out.mkdir(exist_ok=True)
files={}
for folder in ('UnityCache','CharacterIconImage','Utage','com.unity.addressables'):
 for f in (root/'assets/phone-external/files'/folder).rglob('*'):
  if f.is_file():files[f.relative_to(root/'assets/phone-external/files').as_posix()]=f
for f in (root/'research/update-1.0.4/bundles').rglob('*'):
 if f.is_file():files['UnityCache/Shared/'+f.relative_to(root/'research/update-1.0.4/bundles').as_posix()]=f
bins=[[] for _ in range(15)];sizes=[0]*15
for name,f in sorted(files.items(),key=lambda r:r[1].stat().st_size,reverse=True):
 i=min(range(15),key=lambda i:sizes[i]);bins[i].append((name,f));sizes[i]+=f.stat().st_size
parts=[]
for i,entries in enumerate(bins,1):
 path=out/f'Bankai-Assets-{i:02d}-of-15.zip'
 with zipfile.ZipFile(path,'w',zipfile.ZIP_STORED) as z:
  for name,f in sorted(entries):z.write(f,name)
 with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
 parts.append(dict(index=i,file=path.name,bytes=path.stat().st_size,expanded=sizes[i-1],sha256=digest,files=len(entries)))
 print(i,path.stat().st_size,flush=True)
manifest=dict(version='0.2.4',release='https://github.com/CloudyCodez/Project-Bankai/releases/download/hub-v0.2.4/',parts=parts,expanded=sum(sizes))
(out/'asset-parts.json').write_text(json.dumps(manifest,indent=2))
print('Asset package complete',sum(sizes),flush=True)