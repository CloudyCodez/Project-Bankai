"""Persistent native story-map sessions and battle/scene completion."""
import json,secrets,time
import gameplay
from wire import SCHEMA,encode,decode
from progression import table,give,setup as setup_inventory
COMMANDS={4132,4134,4136,4432,4433,4434,4435,4436,4437,4438,4439,4440,4441,4448,4449,4450,4451,4452,4453,4454,4455,4456,4457}
FULL_HEALTH=1000000  # Recovered Enum.HpGaugeMax; HP values are fixed-point ratios.
AVATAR_ID=1001010   # Recovered Enum.CharacterIdAvater (native spelling).

def load_state(value):
    state=json.loads(value)
    if state.get('healthScale')!=FULL_HEALTH:
        # Prototype saves used a 10,000-point HP scale. Migrate once; never
        # reinterpret damage values from a save already using native units.
        state['avatarHealth']=min(FULL_HEALTH,max(0,state['avatarHealth']*100))
        for m in state['party']:m['health']=min(FULL_HEALTH,max(0,m['health']*100))
        state['healthScale']=FULL_HEALTH
    return state

def stage_record(state):
    return next(r for r in table('StoryMapStage') if r['story_id']==state['story'] and r['map_id']==state['map'] and r['stage_id']==state['stage'])

def map_count(db,uid,state):
    row=db.execute('SELECT count FROM story_map_clears WHERE uid=? AND story=? AND map=? AND difficulty=?',(uid,state['story'],state['map'],state['difficulty'])).fetchone()
    return row[0] if row else 0

def chapter_status(db,uid,story_id,difficulty):
    maps=[r for r in table('StoryMapDifficulty') if r['story_id']==story_id and r['difficulty']==difficulty]
    cleared=sum(map_count(db,uid,dict(story=story_id,map=r['map_id'],difficulty=difficulty))>0 for r in maps)
    stages=db.execute('SELECT count(*) FROM story_clears WHERE uid=? AND story=? AND difficulty=?',(uid,story_id,difficulty)).fetchone()[0]
    return dict(difficulty=difficulty,clearStatus=int(bool(maps) and cleared==len(maps)),mapStageClearTotalCount=stages)

def clear_stage(db,uid,state):
    if state['cleared']:return [],[]
    stage=stage_record(state)
    fresh=db.execute('INSERT OR IGNORE INTO story_clears VALUES(?,?,?,?,?)',(uid,state['story'],state['map'],state['difficulty'],state['stage'])).rowcount
    state['cleared']=1
    label={1:'normal',2:'hard',3:'veryhard'}[state['difficulty']]
    normal=[];first=[]
    for group,dest in ((stage['stage_reward_group_id_'+label],normal),(stage['first_clear_reward_group_id'] if fresh else -1,first)):
        dest.extend(dict(itemType=r['reward_item_type'],itemId=r['reward_item_id'],itemNum=r['item_num']) for r in table('StoryMapStageReward') if r['stage_reward_item_group_id']==group)
    if fresh and stage['archive_item_id']>0:
        first.append(dict(itemType=22,itemId=stage['archive_item_id'],itemNum=1))
    state['pending'].extend(normal);state['firstPending'].extend(first)
    return normal,first

def apply_stage_event(state,stage):
    label={1:'normal',2:'hard',3:'veryhard'}[state['difficulty']]
    event=next((r for r in table('StoryMapStageEvent') if r['event_id']==stage['event_id_'+label]),None)
    if not event:return
    if event['event_type']==1 and event['ability_id']>=0:
        buffs=state.setdefault('buffs',[])
        if event['ability_id'] not in buffs:buffs.append(event['ability_id'])
    elif event['event_type']==2:
        def heal(hp):return min(FULL_HEALTH,hp+event['value']) if hp>0 else 0
        state['avatarHealth']=heal(state['avatarHealth'])
        for m in state['party']:m['health']=heal(m['health'])

def setup(db):
    setup_inventory(db)
    db.execute('CREATE TABLE IF NOT EXISTS story_sessions(uid INTEGER PRIMARY KEY, session_key TEXT, state TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS story_clears(uid INTEGER,story INTEGER,map INTEGER,difficulty INTEGER,stage INTEGER,PRIMARY KEY(uid,story,map,difficulty,stage))')
    db.execute('CREATE TABLE IF NOT EXISTS story_map_clears(uid INTEGER,story INTEGER,map INTEGER,difficulty INTEGER,count INTEGER,PRIMARY KEY(uid,story,map,difficulty))')
    db.execute('CREATE TABLE IF NOT EXISTS story_map_visits(uid INTEGER,story INTEGER,map INTEGER,PRIMARY KEY(uid,story,map))')
    db.execute('CREATE TABLE IF NOT EXISTS story_parties(uid INTEGER,party INTEGER,info TEXT,PRIMARY KEY(uid,party))')
    db.execute('CREATE TABLE IF NOT EXISTS story_complete_claims(uid INTEGER,story INTEGER,map INTEGER,difficulty INTEGER,PRIMARY KEY(uid,story,map,difficulty))')
    db.execute('CREATE TABLE IF NOT EXISTS story_demo_choices(uid INTEGER,demo INTEGER,difficulty INTEGER,result TEXT,PRIMARY KEY(uid,demo,difficulty))')
    db.execute('CREATE TABLE IF NOT EXISTS story_initial_grants(uid INTEGER,character INTEGER,PRIMARY KEY(uid,character))')
    db.commit()

def ensure_initial_session(db,uid):
    """Home's quick-start resumes the introductory map before any StartMap call."""
    setup(db)
    row=db.execute('SELECT session_key,state FROM story_sessions WHERE uid=?',(uid,)).fetchone()
    if row:return row[0],load_state(row[1])
    key=secrets.token_hex(12)
    state=dict(story=10101,map=1,difficulty=1,stage=1,reached=[0,1],battle=[],battleStatus=0,cleared=0,avatarHealth=FULL_HEALTH,healthScale=FULL_HEALTH,party=[],selection=[],pending=[],firstPending=[],ended=False)
    with db:
        db.execute('INSERT INTO story_sessions VALUES(?,?,?)',(uid,key,json.dumps(state)))
        db.execute('INSERT OR IGNORE INTO story_map_visits VALUES(?,?,?)',(uid,10101,1))
    return key,state

def handle(db,uid,command,body):
    setup(db)
    contract=SCHEMA['commands'][str(command)]
    req,end=decode(contract['request'],body,10)
    if end!=len(body):raise ValueError('Trailing story request bytes')
    nonce=req.get('nonce')
    if nonce is not None:
        old=db.execute('SELECT request,response FROM summon_receipts WHERE uid=? AND command=? AND nonce=?',(uid,command,nonce)).fetchone()
        if old:
            if old[0]!=body[10:]:raise ValueError('Story nonce reused with different request')
            return old[1]
    row=db.execute('SELECT session_key,state FROM story_sessions WHERE uid=?',(uid,)).fetchone()
    key=row[0] if row else None
    state=load_state(row[1]) if row else None
    if 'sessionInfo' in req and (not key or req['sessionInfo']['sessionKey']!=key):raise ValueError('Unrecognized local story session')
    with db:
        value={}
        if command==4132:
            page=max(1,req['page']);size=175
            items=[r[0] for r in db.execute('SELECT item_id FROM wallet WHERE uid=? AND item_type=22 AND quantity>0 ORDER BY item_id',(uid,))]
            value=dict(page=page,pageSize=size,lastPage=max(1,(len(items)+size-1)//size),items=items[(page-1)*size:page*size])
        elif command==4134:
            value={'items':gameplay.inventory(db,uid,'ItemMap',20)}
        elif command==4136:
            parties=[json.loads(r[0]) for r in db.execute('SELECT info FROM story_parties WHERE uid=? ORDER BY party',(uid,))]
            if not parties:parties=[dict(partyId=1,partyCharacters=[])]
            value={'partyInfoList':[dict(partyName='Party '+str(p['partyId']),**p) for p in parties]}
        elif command==4437:
            value=dict(stoneTotalCount=sum(gameplay.stones(db,uid)),recoveryTime=int(time.time()*1000),recoveryCountToday=0,recoverItem=dict(itemType=req['useRecoverItem']['itemType'],itemId=req['useRecoverItem']['itemId'],itemNum=99999 if gameplay.materials() else 0),stamina=100)
        elif command==4455:
            if req['itemNum']<=0:raise ValueError('Invalid revival item quantity')
            master=next((r for r in table('ItemMap') if r['item_id']==req['itemId']),None)
            if master is None:raise ValueError('Unknown revival item')
            if not gameplay.materials():raise ValueError('Direct story-item purchase costs are not recovered; use earned items')
            value=dict(purchasedItem=give(db,uid,20,req['itemId'],req['itemNum']),stoneTotalCount=sum(gameplay.stones(db,uid)))
        elif command in (4453,4454):
            master=next((r for r in table('ItemMap') if r['item_id']==req['itemId']),None)
            if master is None:raise ValueError('Unknown recovered story item')
            consumed=dict(resultCode=0,itemIns=dict(insId=0,itemType=20,itemId=req['itemId'],itemNum=[0]*8,itemVar=0,realVar=0))
            if not gameplay.materials():
                from economy import consume
                consumed=consume(db,uid,20,req['itemId'],1)
            value=dict(consumedItem=consumed)
            if command==4453:
                cid=req['characterId']
                def recover(hp):return min(FULL_HEALTH,hp+max(0,master['recovery_value'])) if hp>0 or master['buff_type']==1 else 0
                if cid==AVATAR_ID:state['avatarHealth']=recover(state['avatarHealth']);health=state['avatarHealth']
                else:
                    member=next((m for m in state['party'] if m['characterId']==cid),None)
                    if member is None:raise ValueError('Character is not in the story party')
                    member['health']=recover(member['health']);health=member['health']
                value['recoveredHealth']=health
            else:
                state.setdefault('enhancements',[])
                if master['ability_id']>=0 and master['ability_id'] not in state['enhancements']:state['enhancements'].append(master['ability_id'])
        elif command==4432:
            party=req['partyInfo'];db.execute('INSERT INTO story_parties VALUES(?,?,?) ON CONFLICT(uid,party) DO UPDATE SET info=excluded.info',(uid,party['partyId'],json.dumps(party)))
        elif command==4457:
            rewards=[]
            for cid in (req['character1Id'],req['character2Id']):
                soul=next((r for r in table('ItemSoul') if r['character_id']==cid),None)
                if soul is None:raise ValueError('Invalid initial story character')
                if db.execute('INSERT OR IGNORE INTO story_initial_grants VALUES(?,?)',(uid,cid)).rowcount:rewards.append(give(db,uid,40,soul['item_id'],1))
            value={'result':rewards}
        elif command==4433:
            parts=sorted({(r['story_id']%10000)//100 for r in table('StoryMap')})
            value={'storyPartInfoList':[dict(partId=n,clearStatus=int(all(chapter_status(db,uid,s,1)['clearStatus'] for s in {r['story_id'] for r in table('StoryMap') if (r['story_id']%10000)//100==n}))) for n in parts]}
        elif command==4434:
            ids=sorted({r['story_id'] for r in table('StoryMap') if (r['story_id']%10000)//100==req['storyPartId']})
            # Native GetStoryId = 10000 + part*100 + chapter. Chapter IDs
            # are 1..10 here, not the 101..110 suffix of the full story ID.
            value={'storyChapterInfoList':[dict(chapterId=n%100,mapClearStatusList=[chapter_status(db,uid,n,d) for d in (1,2,3)]) for n in ids]}
        elif command==4435:
            maps=[r for r in table('StoryMapDifficulty') if r['story_id']==req['storyId']]
            value={'storyMapInfoList':[dict(mapId=r['map_id'],difficulty=r['difficulty'],clearStatus=int(map_count(db,uid,dict(story=req['storyId'],map=r['map_id'],difficulty=r['difficulty']))>0),mapClearCount=map_count(db,uid,dict(story=req['storyId'],map=r['map_id'],difficulty=r['difficulty'])),mapStageClearCount=db.execute('SELECT count(*) FROM story_clears WHERE uid=? AND story=? AND map=? AND difficulty=?',(uid,req['storyId'],r['map_id'],r['difficulty'])).fetchone()[0]) for r in maps]}
        elif command==4436:
            value={'clearedStageInfoList':[dict(difficulty=d,clearedStageIds=[x[0] for x in db.execute('SELECT stage FROM story_clears WHERE uid=? AND story=? AND map=? AND difficulty=? ORDER BY stage',(uid,req['storyId'],req['mapId'],d))]) for d in (1,2,3)]}
        elif command==4438:
            if not any(r['story_id']==req['storyId'] and r['map_id']==req['mapId'] and r['difficulty']==req['difficulty'] for r in table('StoryMapDifficulty')):raise ValueError('Unknown recovered story map')
            db.execute('INSERT OR IGNORE INTO story_map_visits VALUES(?,?,?)',(uid,req['storyId'],req['mapId']))
            key=secrets.token_hex(12)
            party=db.execute('SELECT info FROM story_parties WHERE uid=? AND party=?',(uid,req['partyId'])).fetchone()
            members=json.loads(party[0])['partyCharacters'] if party else []
            state=dict(story=req['storyId'],map=req['mapId'],difficulty=req['difficulty'],stage=0,reached=[0],battle=[],battleStatus=0,cleared=0,avatarHealth=FULL_HEALTH,healthScale=FULL_HEALTH,party=[dict(position=m['position'],characterId=m['characterId'],health=FULL_HEALTH) for m in members],selection=[],pending=[],firstPending=[],ended=False)
            value={'sessionInfo':dict(sessionKey=key)}
        elif command==4451:
            if not state:key,state=ensure_initial_session(db,uid)
            npc=state.get('npcHealth',[FULL_HEALTH]*3)
            value=dict(sessionInfo=dict(sessionKey=key),avatarHealth=state['avatarHealth'],partyCharacters=state['party'],battleCharacters=state['battle'],npcEnemyCharacter1Health=npc[0],npcEnemyCharacter2Health=npc[1],npcEnemyCharacter3Health=npc[2],buffDebuffIds=state.get('buffs',[]),activeEnchancementIds=state.get('enhancements',[]),reachedStageIds=state['reached'],demoSelectionResults=state['selection'],battleStatus=state['battleStatus'],currentStageClearStatus=state['cleared'],mapClearCount=map_count(db,uid,state))
        elif command==4440:
            stage=req['nextStageId']
            if not any(r['story_id']==state['story'] and r['map_id']==state['map'] and r['stage_id']==stage for r in table('StoryMapStage')):raise ValueError('Unknown recovered map stage')
            if state['stage']!=stage:
                state['stage']=stage
                if stage not in state['reached']:state['reached'].append(stage)
                state['cleared']=0;state['battleStatus']=0;state['battle']=[];state['npcHealth']=[FULL_HEALTH]*3
                record=stage_record(state);apply_stage_event(state,record)
                label={1:'normal',2:'hard',3:'veryhard'}[state['difficulty']]
                normal,first=clear_stage(db,uid,state) if record['battle_id_'+label]<0 and record['demo_type']==0 else ([],[])
            else:normal,first=[],[]
            value=dict(remainingStamina=100,staminaFullDatetime=int(time.time()*1000),buffDebuffIds=state.get('buffs',[]),avatarHealth=state['avatarHealth'],partyCharacterHealthList=[dict(characterId=m['characterId'],health=m['health']) for m in state['party']],tempRewards=normal,firstClearTempRewards=first)
        elif command==4441:
            state['battle']=req['battleCharacters'];state['battleStatus']=1
        elif command in (4448,4456):
            if command==4448:
                state['battleStatus']=0
                state['npcHealth']=[max(0,min(FULL_HEALTH,req[f'npcEnemyCharacter{i}Health'])) for i in (1,2,3)]
                avatar=next((h for h in req['nonNpcBattlePartyHealth'] if h['characterId']==AVATAR_ID),None)
                if avatar:state['avatarHealth']=max(0,min(FULL_HEALTH,avatar['health']))
                for m in state['party']:
                    hp=next((h['health'] for h in req['nonNpcBattlePartyHealth'] if h['characterId']==m['characterId']),m['health']);m['health']=max(0,min(FULL_HEALTH,hp))
            win=(command==4456 or req['result'] in (1,4)) and not state['cleared']
            normal=[];first=[]
            bond_gains=[]
            if win:
                normal,first=clear_stage(db,uid,state)
                if command==4448:
                    from development import gain_bonds
                    bond_gains=gain_bonds(db,uid,[r['characterId'] for r in state['battle']]+[r['characterId'] for r in state['party']],1)
            value=dict(tempRewards=normal,firstClearTempRewards=first)
            if command==4448:value.update(bondPointGainInfoList=bond_gains,newDay=0)
        elif command==4452:
            value=dict(tempRewards=state['pending'],firstClearTempRewards=state['firstPending'])
        elif command==4449:
            value={'results':[json.loads(r[0]) for r in db.execute('SELECT result FROM story_demo_choices WHERE uid=? AND difficulty=? ORDER BY demo',(uid,req['difficulty'])) if json.loads(r[0])['demoId'] in req['demoIds']]}
        elif command==4450:
            state['selection']=[r for r in state['selection'] if r['demoId']!=req['result']['demoId']]+[req['result']]
            db.execute('INSERT INTO story_demo_choices VALUES(?,?,?,?) ON CONFLICT(uid,demo,difficulty) DO UPDATE SET result=excluded.result',(uid,req['result']['demoId'],state['difficulty'],json.dumps(req['result'])))
        elif command==4439:
            if state['ended']:
                # A reconnect can retry completion with a fresh client nonce.
                # Replay its presentation without granting anything again.
                value=state.get('endResponse',dict(mapStageClearRewards=[],mapStageFirstClearRewards=[],mapClearRewards=[],mapFirstClearRewards=[],mapCompletelyClearRewards=[]))
                result=b''.join(encode(f['type'],value[f['name']]) for f in SCHEMA['types'][contract['response']][1:])
                if nonce is not None:db.execute('INSERT INTO summon_receipts VALUES(?,?,?,?,?)',(uid,command,nonce,body[10:],result))
                return result
            value=dict(mapStageClearRewards=[give(db,uid,r['itemType'],r['itemId'],r['itemNum']) for r in state['pending']],mapStageFirstClearRewards=[give(db,uid,r['itemType'],r['itemId'],r['itemNum']) for r in state['firstPending']],mapClearRewards=[],mapFirstClearRewards=[],mapCompletelyClearRewards=[])
            stages=[r for r in table('StoryMapStage') if r['story_id']==state['story'] and r['map_id']==state['map']]
            cleared={r[0] for r in db.execute('SELECT stage FROM story_clears WHERE uid=? AND story=? AND map=? AND difficulty=?',(uid,state['story'],state['map'],state['difficulty']))}
            # Result must be a win and this run must actually finish a map-exit
            # node. Quitting a map keeps earned stage rewards but no clear bonus.
            if req['result'] in (1,4) and state['cleared'] and any(r['stage_id']==state['stage'] and r['is_map_clear'] for r in stages):
                master=next(r for r in table('StoryMapDifficulty') if r['story_id']==state['story'] and r['map_id']==state['map'] and r['difficulty']==state['difficulty'])
                ident=(uid,state['story'],state['map'],state['difficulty'])
                previous=db.execute('SELECT count FROM story_map_clears WHERE uid=? AND story=? AND map=? AND difficulty=?',ident).fetchone()
                db.execute('INSERT INTO story_map_clears VALUES(?,?,?,?,1) ON CONFLICT(uid,story,map,difficulty) DO UPDATE SET count=count+1',ident)
                groups=[('mapClearRewards',master['clear_reward_item_group_id'])]
                if not previous:groups.append(('mapFirstClearRewards',master['first_clear_reward_item_group_id']))
                if {r['stage_id'] for r in stages}.issubset(cleared) and db.execute('INSERT OR IGNORE INTO story_complete_claims VALUES(?,?,?,?)',ident).rowcount:
                    groups.append(('mapCompletelyClearRewards',master['all_clear_reward_item_group_id']))
                for field,group in groups:
                    value[field]=[give(db,uid,r['reward_item_type'],r['reward_item_id'],r['item_num']) for r in table('StoryMapReward') if r['map_reward_item_group_id']==group]
            state['pending']=[];state['firstPending']=[];state['ended']=True;state['endResponse']=value
        if state is not None:
            db.execute('INSERT INTO story_sessions VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET session_key=excluded.session_key,state=excluded.state',(uid,key,json.dumps(state)))
        result=b''.join(encode(f['type'],value[f['name']]) for f in SCHEMA['types'][contract['response']][1:])
        if nonce is not None:db.execute('INSERT INTO summon_receipts VALUES(?,?,?,?,?)',(uid,command,nonce,body[10:],result))
        return result
