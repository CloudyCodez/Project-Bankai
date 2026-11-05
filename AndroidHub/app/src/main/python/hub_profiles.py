"""Mode-scoped save profiles. Never move or replace the legacy saves."""
import json,re,uuid,sqlite3,time,zipfile
from contextlib import closing
from pathlib import Path

DEFAULTS={'infiniteCurrency':True,'renewableMaterials':True,'autoMaxBonds':True,'grantUnreleased':True,'autoLaunch':False,'keepAwake':True}

def root_at(directory):
    root=Path(directory);(root/'runtime/profiles').mkdir(parents=True,exist_ok=True);return root

def save(root,state):
    path=root/'runtime/hub-profiles.json';temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(state,indent=2),encoding='utf8');temp.replace(path)

def load(directory):
    root=root_at(directory);path=root/'runtime/hub-profiles.json'
    if path.exists():return root,json.loads(path.read_text(encoding='utf8'))
    profiles=[dict(id='legacy-custom',mode='custom',name='My Custom save',file='players.sqlite3',settings=dict(DEFAULTS)),dict(id='legacy-vanilla',mode='vanilla',name='My Vanilla save',file='players-vanilla.sqlite3',settings=dict(autoLaunch=False,keepAwake=True))]
    state=dict(profiles=profiles,active={'custom':'legacy-custom','vanilla':'legacy-vanilla'})
    save(root,state);return root,state

def checked(state,ident):
    return next(p for p in state['profiles'] if p['id']==ident)

def path_for(root,profile):
    value=profile['file']
    if value not in ('players.sqlite3','players-vanilla.sqlite3') and not re.fullmatch(r'profiles/[a-f0-9]{32}\.sqlite3',value):raise ValueError('Invalid profile save path')
    result=(root/'runtime'/value).resolve()
    if not result.is_relative_to((root/'runtime').resolve()):raise ValueError('Profile outside save folder')
    return result

def state(directory):
    root,data=load(directory)
    return json.dumps(data)

def edit(directory,action,payload):
    root,data=load(directory);arg=json.loads(payload)
    if action=='create':
        mode=arg['mode'];name=arg['name'].strip()
        if mode not in ('custom','vanilla') or not 1<=len(name)<=32:raise ValueError('Use a profile name from 1 to 32 characters')
        if any(p['mode']==mode and p['name'].casefold()==name.casefold() for p in data['profiles']):raise ValueError('A profile with that name already exists in this mode')
        ident=uuid.uuid4().hex
        profile=dict(id=ident,mode=mode,name=name,file='profiles/'+ident+'.sqlite3',settings=dict(DEFAULTS) if mode=='custom' else dict(autoLaunch=False,keepAwake=True))
        data['profiles'].append(profile);data['active'][mode]=ident
    else:
        profile=checked(data,arg['id']);mode=profile['mode']
        if action=='select':data['active'][mode]=profile['id']
        elif action=='rename':
            name=arg['name'].strip()
            if not 1<=len(name)<=32:raise ValueError('Use a profile name from 1 to 32 characters')
            profile['name']=name
        elif action=='settings':
            allowed=DEFAULTS if mode=='custom' else {'autoLaunch':False,'keepAwake':True}
            for key,value in arg['settings'].items():
                if key not in allowed or type(value) is not bool:raise ValueError('Unsupported profile option')
                profile['settings'][key]=value
        elif action=='delete':
            peers=[p for p in data['profiles'] if p['mode']==mode and p['id']!=profile['id']]
            if not peers:raise ValueError('Keep at least one profile in each mode')
            # Archive before removal, including database sidecars. No recursive delete.
            source=path_for(root,profile)
            if source.exists():
                folder=root/'runtime/deleted-profiles';folder.mkdir(exist_ok=True)
                target=folder/(profile['id']+'-'+str(time.time_ns())+'.sqlite3')
                with closing(sqlite3.connect(source)) as conn,closing(sqlite3.connect(target)) as out:conn.backup(out)
                source.unlink()
                for suffix in ('-wal','-shm'):Path(str(source)+suffix).unlink(missing_ok=True)
            data['profiles'].remove(profile)
            if data['active'][mode]==profile['id']:data['active'][mode]=peers[0]['id']
        else:raise ValueError('Unknown profile action')
    save(root,data);return json.dumps(data)

def configuration(directory,ident):
    root,data=load(directory);p=checked(data,ident);path_for(root,p)
    settings=p['settings'];custom=p['mode']=='custom'
    return dict(mode=p['mode'],profileId=p['id'],profileName=p['name'],saveFile=p['file'],skipTutorial=True,**{k:bool(settings.get(k,True)) if custom else False for k in ('infiniteCurrency','renewableMaterials','autoMaxBonds','grantUnreleased')})

def export(directory,ident):
    root,data=load(directory);p=checked(data,ident);source=path_for(root,p)
    if not source.exists():raise ValueError('Launch this profile once before exporting its save')
    folder=root/'runtime/exports';folder.mkdir(exist_ok=True)
    dest=folder/(p['id']+'-'+str(time.time_ns())+'.sqlite3')
    with closing(sqlite3.connect(source)) as conn,closing(sqlite3.connect(dest)) as out:conn.backup(out)
    return str(dest)

def logs(directory):
    root,_=load(directory);folder=root/'runtime/exports';folder.mkdir(exist_ok=True)
    dest=folder/('bankai-logs-'+str(time.time_ns())+'.zip')
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as out:
        for name in ('server.jsonl','phone-error.txt','gameplay.json'):
            path=root/'runtime'/name
            if path.exists():out.write(path,name)
    return str(dest)
