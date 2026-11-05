"""Persistent mission progression and rewards from recovered task/player tables."""
import json,time,re
from progression import table,give
from wire import SCHEMA,encode,decode

COMMANDS=set(range(5440,5455))

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS mission_claims(uid INTEGER,kind TEXT,ident INTEGER,period INTEGER,PRIMARY KEY(uid,kind,ident,period))')
    db.execute('CREATE TABLE IF NOT EXISTS mission_counters(uid INTEGER,counter INTEGER,day INTEGER,value INTEGER,PRIMARY KEY(uid,counter,day))')
    db.execute('CREATE TABLE IF NOT EXISTS mission_points(uid INTEGER,group_id INTEGER,period INTEGER,points INTEGER,PRIMARY KEY(uid,group_id,period))')
    db.execute('CREATE TABLE IF NOT EXISTS mission_receipts(uid INTEGER,command INTEGER,nonce INTEGER,request BLOB,response BLOB,PRIMARY KEY(uid,command,nonce))')

def exists(db,name):return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())
def query(db,sql,args=(),default=0):
    try:
        row=db.execute(sql,args).fetchone();return row[0] if row and row[0] is not None else default
    except __import__('sqlite3').OperationalError as error:
        if 'no such table:' in str(error):return default
        raise
def claimed(db,uid,kind,ident,period=0):return bool(db.execute('SELECT 1 FROM mission_claims WHERE uid=? AND kind=? AND ident=? AND period=?',(uid,kind,ident,period)).fetchone())
def mark(db,uid,kind,ident,period=0):return db.execute('INSERT OR IGNORE INTO mission_claims VALUES(?,?,?,?)',(uid,kind,ident,period)).rowcount
def bump(db,uid,counter,amount=1):
    setup(db)
    db.execute('INSERT INTO mission_counters VALUES(?,?,?,?) ON CONFLICT(uid,counter,day) DO UPDATE SET value=value+excluded.value',(uid,counter,int(time.time()//86400),amount))

def period(group):
    day=int(time.time()//86400)
    return day if group['cycle_type']==2 else (day+3)//7 if group['cycle_type']==3 else 0

def task(db,uid):
    return next((r for r in sorted(table('MissionTaskMaster'),key=lambda r:(r['task_group_id'],r['progression_no'])) if not claimed(db,uid,'task',r['task_id'])),None)

def level(db,uid):
    return max([1]+[r['challenge_player_level'] for r in table('MissionTaskMaster') if claimed(db,uid,'task',r['task_id'])])

def current_value(db,uid,ref,master):
    tid=master['text_id'];params=[master.get('text_param'+str(i),'0') for i in range(1,5)]
    def number(i,default=0):
        try:return int(params[i])
        except ValueError:return default
    def suffix(i):
        value=re.search(r'(\d+)$',params[i]);return int(value.group(1)) if value else 0
    if tid in (50105,80103):
        chapter=number(0);map_id=number(1);difficulty=number(2,1)
        if difficulty<=0 or difficulty>3:difficulty=int(re.search(r'(\d+)$',params[2]).group(1)) if re.search(r'(\d+)$',params[2]) else 1
        return int(query(db,'SELECT count FROM story_map_clears WHERE uid=? AND story=? AND map=? AND difficulty=?',(uid,10100+chapter,map_id,difficulty))>0)
    if tid in (50805,80805):return query(db,'SELECT level FROM characters WHERE uid=? AND character_id=1001010',(uid,))
    if tid in (50806,80806):return query(db,'SELECT count(*) FROM characters WHERE uid=? AND character_id!=1001010 AND level>=?',(uid,number(1)))
    if tid in (50807,80807):return query(db,'SELECT count(*) FROM characters WHERE uid=? AND character_id!=1001010 AND grade>=?',(uid,suffix(1)))
    if tid==50808:return int(query(db,'SELECT grade FROM characters WHERE uid=? AND character_id=1001010',(uid,),default=-1)>=suffix(0))
    if tid==81601:return level(db,uid)
    if tid==701:return query(db,'SELECT count(*) FROM daily_shop_draws WHERE uid=?',(uid,))
    if tid==80304:
        ids={r['character_id'] for r in table('CharacterProperty') if r['character_rarity']==number(0)}
        return sum(cid in ids for (cid,) in db.execute('SELECT character_id FROM characters WHERE uid=?',(uid,)))
    if tid in (51101,81101):
        threshold=next((r['required_bond_point5'] for r in table('BondLevel') if r['bond_level']==number(0)),None)
        return query(db,'SELECT count(*) FROM bonds WHERE uid=? AND consumed>=?',(uid,threshold)) if threshold is not None else 0
    if tid in (1403,2102):
        # Recovered bond battles occur at levels 5, 10, 15 and 20.
        tier={'KIZUNA_00019':5,'KIZUNA_00020':10,'KIZUNA_00021':15,'KIZUNA_00022':20}.get(params[1])
        return query(db,'SELECT count(*) FROM bonds WHERE uid=? AND completed>=?',(uid,tier)) if tier else 0
    if tid in (51402,81402):
        item=re.search(r'(\d+)$',params[0]);item=int(item.group(1)) if item else 0
        state=query(db,'SELECT state FROM myroom WHERE uid=?',(uid,),default='{}')
        return int(item in json.loads(state).get('furnitureInfo',{}).values())
    if tid==51702:return query(db,"SELECT count(*) FROM mission_claims WHERE uid=? AND kind='player' AND ident BETWEEN 10000000 AND 19999999",(uid,))
    if tid in (80801,80804):
        name_id=params[1] if tid==80801 else params[0]
        ids=[int(n) for n in re.findall(r'\d+',name_id)]
        if not ids:return 0
        cid=ids[-1]
        if tid==80801:
            eligible={r['character_id'] for r in table('CharacterProperty') if r['character_group_id']==cid and r['character_rarity']==number(0)}
            return max([0]+[lv for owned,lv in db.execute('SELECT character_id,level FROM characters WHERE uid=?',(uid,)) if owned in eligible])
        from development import bond_state
        group=cid//10 if cid>1000000 else cid
        if any(r['character_group_id']==group for r in table('BondGroup')):return bond_state(db,uid,group)['bondLevel']
    # Unknown reference mappings are kept incomplete, never auto-completed.
    return 0

def progress(db,uid,m,group=None):
    values=[]
    for i in (1,2):
        target=m['curval'+str(i)+'_target'];ref=m['curval_ref_id'+str(i)]
        if ref and target:values.append((current_value(db,uid,ref,m),target))
        target=m['counter'+str(i)+'_target'];counter=m['counter_id'+str(i)]
        if counter and target:
            start=0
            if group and group['cycle_type']==2:start=int(time.time()//86400)
            elif group and group['cycle_type']==3:start=((int(time.time()//86400)+3)//7)*7-3
            count=query(db,'SELECT sum(value) FROM mission_counters WHERE uid=? AND counter=? AND day>=?',(uid,counter,start))
            if counter==10001:count=max(count,query(db,'SELECT count(*) FROM login_days WHERE uid=? AND day>=?',(uid,start)))
            values.append((count,target))
    return sum(min(v,t) for v,t in values),sum(t for v,t in values) or 1

def player(db,uid,m,g):
    p=period(g);done=claimed(db,uid,'player',m['pm_id'],p);cur,total=progress(db,uid,m,g)
    leading=[m['leading_pm_id'+str(i)] for i in (1,2) if m['leading_pm_id'+str(i)]>0]
    ready=cur>=total and all(claimed(db,uid,'player',n,p) for n in leading)
    return dict(pmInsId=m['pm_id'],pmId=m['pm_id'],progStatus=3 if done else 2 if ready else 1,progCurrentStep=cur,progTotalStep=total)

def pack(db,uid,name,ident):
    return [give(db,uid,r['item_type'],r['item_id'],r['item_num']) for r in table(name) if r['reward_pack_id']==ident]

def group_completed(db,uid,g):
    ident=g['pm_group_id'];p=period(g)
    members=[m for m in table('MissionPlayerMaster') if m['pm_group_id']==ident]
    rewards=[r for r in table('MissionPlayerPointRewardMaster') if r['pm_group_id']==ident]
    return bool(members) and all(claimed(db,uid,'player',m['pm_id'],p) for m in members) and all(claimed(db,uid,'point',r['pm_pt_reward_id'],p) for r in rewards)

def ready_count(db,uid):
    now=int(time.time()*1000)
    groups={g['pm_group_id']:g for g in table('MissionPlayerGroupMaster') if g['start_date']<=now<g['end_date']}
    return sum(player(db,uid,m,groups[m['pm_group_id']])['progStatus']==2 for m in table('MissionPlayerMaster') if m['pm_group_id'] in groups)

def group_info(db,uid,g):
    ident=g['pm_group_id'];p=period(g);points=query(db,'SELECT points FROM mission_points WHERE uid=? AND group_id=? AND period=?',(uid,ident,p))
    rewards=[r for r in table('MissionPlayerPointRewardMaster') if r['pm_group_id']==ident]
    pending=[r for r in rewards if r['target_pt']<=points and not claimed(db,uid,'point',r['pm_pt_reward_id'],p)]
    last=max([0]+[r['pm_pt_reward_id'] for r in rewards if claimed(db,uid,'point',r['pm_pt_reward_id'],p)])
    count=sum(player(db,uid,m,g)['progStatus']==2 for m in table('MissionPlayerMaster') if m['pm_group_id']==ident)
    loop_claimed=query(db,"SELECT count(*) FROM mission_claims WHERE uid=? AND kind='loop' AND period=? AND ident/100000=?",(uid,p,ident))
    return dict(pmGroupInsId=ident,pmGroupId=ident,progStatus=1,premiumRewardStatus=1 if g['shop_item_id']>0 else 0,pointRewardUnreceived=bool(pending),loopRewardUnreceived=bool(g['loop_reward_pt']>0 and points//g['loop_reward_pt']>loop_claimed),gainedPt=points,lastGainedPmPtRewardId=last,endDate=g['end_date'],reachingMissionCount=count)

def handle(db,uid,c,body):
    setup(db);contract=SCHEMA['commands'][str(c)];req,end=decode(contract['request'],body,10)
    if end!=len(body):raise ValueError('Trailing mission request')
    nonce=req.get('nonce')
    if nonce is not None:
        old=db.execute('SELECT request,response FROM mission_receipts WHERE uid=? AND command=? AND nonce=?',(uid,c,nonce)).fetchone()
        if old:
            if old[0]!=body[10:]:raise ValueError('Mission nonce reused')
            return old[1]
    with db:
        groups={r['pm_group_id']:r for r in table('MissionPlayerGroupMaster')}
        if c==5441:
            value={'taskGroupList':[dict(taskGroupId=g['task_group_id'],completedTaskCount=sum(claimed(db,uid,'task',m['task_id']) for m in table('MissionTaskMaster') if m['task_group_id']==g['task_group_id']),premiumRewardStatus=0 if g['shop_item_id']<0 else 1) for g in table('MissionTaskGroupMaster')]}
        elif c==5442:
            m=task(db,uid);cur,total=progress(db,uid,m) if m else (0,0)
            value=dict(taskId=m['task_id'] if m else -1,progStatus=2 if cur>=total else 1,progCurrentStep=cur,progTotalStep=total)
        elif c==5443:
            m=task(db,uid)
            if not m or m['task_id']!=req['taskId']:raise ValueError('Task is not current')
            cur,total=progress(db,uid,m)
            if cur<total:raise ValueError('Task requirements not met')
            rewards=pack(db,uid,'MissionTaskRewardPackElementMaster',m['reward_pack_id_normal'])
            mark(db,uid,'task',m['task_id']);nxt=task(db,uid)
            plv=next((r for r in table('MissionTaskPlvMaster') if r['player_level']==m['challenge_player_level']),None)
            value=dict(nextTaskId=nxt['task_id'] if nxt else -1,groupCompleted=not nxt or nxt['task_group_id']!=m['task_group_id'],normalRewardList=rewards,premiumRewardList=[],newPlayerLevel=level(db,uid),plvupRewardList=pack(db,uid,'MissionTaskPlvRewardPackElementMaster',plv['reward_pack_id']) if plv else [])
        elif c==5444:value={'pmGroupList':[group_info(db,uid,g) for g in groups.values()]}
        elif c==5445:
            g=groups.get(req['pmGroupInsId'])
            if not g:raise ValueError('Unknown mission group')
            value=dict(pmGroup=group_info(db,uid,g),pmList=[player(db,uid,m,g) for m in table('MissionPlayerMaster') if m['pm_group_id']==g['pm_group_id']])
        elif c in (5446,5447):
            master=next((m for m in table('MissionPlayerMaster') if m['pm_id']==req.get('pmInsId')),None)
            g=groups.get(master['pm_group_id'] if master else req.get('pmGroupInsId'))
            if not g:raise ValueError('Unknown mission/group')
            candidates=[master] if c==5446 else [m for m in table('MissionPlayerMaster') if m['pm_group_id']==g['pm_group_id']]
            # Evaluate eligibility before granting anything. A bulk claim must
            # expose the next tier, not silently consume a newly unlocked tier.
            candidates=[m for m in candidates if player(db,uid,m,g)['progStatus']==2]
            rewards=[];completed=[];points=0
            for m in candidates:
                info=player(db,uid,m,g)
                if info['progStatus']!=2:continue
                if mark(db,uid,'player',m['pm_id'],period(g)):
                    rewards+=pack(db,uid,'MissionPlayerRewardPackElementMaster',m['reward_pack_id']);points+=m['gain_pt']
                    completed.append(player(db,uid,m,g))
            db.execute('INSERT INTO mission_points VALUES(?,?,?,?) ON CONFLICT(uid,group_id,period) DO UPDATE SET points=points+excluded.points',(uid,g['pm_group_id'],period(g),points))
            completed_ids={m['pmId'] for m in completed}
            unlocked=[player(db,uid,m,g) for m in table('MissionPlayerMaster') if m['pm_group_id']==g['pm_group_id'] and m['pm_id'] not in completed_ids and any(m['leading_pm_id'+str(i)] in completed_ids for i in (1,2))]
            value=dict(currentPoint=group_info(db,uid,g)['gainedPt'],subPmList=unlocked,rewardList=rewards,groupCompleted=group_completed(db,uid,g))
            if c==5447:value['completedPmList']=completed
        elif c in (5448,5449,5450):
            g=groups.get(req['pmGroupInsId'])
            if not g:raise ValueError('Unknown mission group')
            info=group_info(db,uid,g);eligible=[r for r in table('MissionPlayerPointRewardMaster') if r['pm_group_id']==g['pm_group_id'] and r['target_pt']<=info['gainedPt'] and not claimed(db,uid,'point',r['pm_pt_reward_id'],period(g))]
            if c==5448:eligible=eligible[:1]
            if c==5449:eligible=[]
            rewards=[];ids=[]
            for r in eligible:
                if mark(db,uid,'point',r['pm_pt_reward_id'],period(g)):
                    rewards+=pack(db,uid,'MissionPlayerRewardPackElementMaster',r['reward_pack_id_normal']);ids.append(r['pm_pt_reward_id'])
            loops=[];loopcount=0
            if c in (5449,5450) and g['loop_reward_pt']>0:
                for n in range(1,info['gainedPt']//g['loop_reward_pt']+1):
                    if mark(db,uid,'loop',g['pm_group_id']*100000+n,period(g)):
                        loops+=pack(db,uid,'MissionPlayerRewardPackElementMaster',g['loop_reward_pack_id']);loopcount+=1
            if c==5448:value=dict(pmPtRewardId=ids[0] if ids else -1,normalRewardList=rewards,premiumRewardList=[],groupCompleted=group_completed(db,uid,g))
            elif c==5449:value=dict(loopCount=loopcount,loopRewardList=loops,groupCompleted=group_completed(db,uid,g))
            else:value=dict(pmPtRewardIdList=ids,normalRewardList=rewards,premiumRewardList=[],loopCount=loopcount,loopRewardList=loops,groupCompleted=group_completed(db,uid,g))
        elif c==5452:
            counter=int(req['valueType']) if req['valueType'].isdigit() else None
            if counter is None or counter not in {r['counter_id'] for r in table('MissionCounterMaster')}:raise ValueError('Unknown mission counter mapping')
            if not 0<req['incValue']<=10000:raise ValueError('Invalid counter increment')
            bump(db,uid,counter,req['incValue']);value={}
        elif c==5440:
            m=task(db,uid);cur,total=progress(db,uid,m) if m else (0,1)
            value=dict(taskId=m['task_id'] if m and cur>=total else -1,pmIdList=[m['pm_id'] for m in table('MissionPlayerMaster') if player(db,uid,m,groups[m['pm_group_id']])['progStatus']==2])
        elif c in (5453,5454):value={'premiumRewardList':[]}
        elif c==5451:
            from economy import consume
            g=groups.get(req['pmGroupInsId']);quantity=req['unitQuantity']
            if not g or g['conversion_source_num']<=0 or not 0<quantity<=9999:raise ValueError('Mission point purchase is not configured')
            spent=consume(db,uid,g['conversion_source_type'],g['conversion_source_id'],g['conversion_source_num']*quantity)
            db.execute('INSERT INTO mission_points VALUES(?,?,?,?) ON CONFLICT(uid,group_id,period) DO UPDATE SET points=points+excluded.points',(uid,g['pm_group_id'],period(g),g['conversion_dest_pt']*quantity))
            value=dict(currentPoint=group_info(db,uid,g)['gainedPt'],consumedItem=spent)
        else:raise ValueError('Unknown mission request')
        raw=b''.join(encode(f['type'],value[f['name']]) for f in SCHEMA['types'][contract['response']][1:])
        if nonce is not None:db.execute('INSERT INTO mission_receipts VALUES(?,?,?,?,?)',(uid,c,nonce,body[10:],raw))
        return raw
