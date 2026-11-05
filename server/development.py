"""Persistent character, avatar, Arts and bond development for local accounts."""
import json,secrets,time
import gameplay
from progression import table,give

COMMANDS={4119,4120,4121,4867,4868,4869,4872,4873,4886,4887,4888}
AVATAR_ID=1001010

def auto_max_bonds():
    if not gameplay.option('autoMaxBonds'):return False
    from progression import ROOT
    config=ROOT/'runtime/gameplay.json'
    return config.exists() and json.loads(config.read_bytes()).get('autoMaxBonds',False) is True

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS character_arts(uid INTEGER,character INTEGER,slot INTEGER,ability INTEGER,PRIMARY KEY(uid,character,slot))')
    db.execute('CREATE TABLE IF NOT EXISTS avatar_arts(uid INTEGER,arts INTEGER,ability INTEGER,PRIMARY KEY(uid,arts))')
    db.execute('CREATE TABLE IF NOT EXISTS arts_pending(uid INTEGER PRIMARY KEY,info TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS bonds(uid INTEGER,character_group INTEGER,points INTEGER DEFAULT 0,consumed INTEGER DEFAULT 0,completed INTEGER DEFAULT 0,PRIMARY KEY(uid,character_group))')
    db.execute('CREATE TABLE IF NOT EXISTS bond_sessions(uid INTEGER PRIMARY KEY,info TEXT NOT NULL)')

def owned(db,uid,cid):
    if cid==AVATAR_ID:
        db.execute('INSERT OR IGNORE INTO characters VALUES(?,?,1,0,0,?)',(uid,cid,int(time.time()*1000)))
    row=db.execute('SELECT character_id,level,exp,grade,registered FROM characters WHERE uid=? AND character_id=?',(uid,cid)).fetchone()
    if row is None:raise ValueError('Character is not owned')
    return row

def zero_consume(kind,item):
    # Local testing supplies are renewable, with the native eight-byte count.
    return dict(resultCode=0,itemIns=dict(insId=0,itemType=kind,itemId=item,itemNum=[0]*8,itemVar=0,realVar=0))

def soul_rank(db,uid,cid):
    master=next((r for r in table('ItemSoul') if r['character_id']==cid),None)
    if master is None:return 0  # Unreleased units may have no native Soul item.
    qty=db.execute('SELECT quantity FROM wallet WHERE uid=? AND item_type=40 AND item_id=?',(uid,master['item_id'])).fetchone()
    rarity=next(r['character_rarity'] for r in table('CharacterProperty') if r['character_id']==cid)
    return max((r['soul_rank'] for r in table('SoulRank') if r['rarity']==rarity and r['need_soul_num']<=(qty[0] if qty else 0)),default=0)

def character_stats(db,uid,row):
    cid,level,exp,grade,registered=row
    spec=next(r for r in table('CharacterSpec') if r['character_id']==cid)
    rarity=next(r['character_rarity'] for r in table('CharacterProperty') if r['character_id']==cid)
    rank=soul_rank(db,uid,cid)
    gm=next((r for r in table('CharacterGrade') if r['character_rarity']==rarity and r['character_grade_id']==grade),None)
    sr=next(r for r in table('SoulRank') if r['rarity']==rarity and r['soul_rank']==rank)
    base=spec['initial_sp']+spec['sp_per_level']*(level-1)
    # Native Btl parameter helper at VA 0x47ebb20 adds grade and soul-rank
    # percentages before multiplying the level-scaled base SP.
    sp=base*(100+(gm['sp_rise_percent'] if gm else 0)+sr['sp_rise_percent'])//100
    arts={r[0]:r[1] for r in db.execute('SELECT slot,ability FROM character_arts WHERE uid=? AND character=?',(uid,cid))}
    return dict(characterId=cid,level=level,charaExp=exp,grade=grade,soulRank=rank,sp=sp,arts1AbilityId=arts.get(1,0),arts2AbilityId=arts.get(2,0),arts3AbilityId=arts.get(3,0),registeredDate=registered)

def weighted(rows):
    rows=[r for r in rows if r['weight']>0]
    if not rows:raise ValueError('Empty recovered lottery pool')
    roll=secrets.randbelow(sum(r['weight'] for r in rows))
    for row in rows:
        roll-=row['weight']
        if roll<0:return row

def bond_state(db,uid,group):
    if not any(r['character_group_id']==group for r in table('BondGroup')):raise ValueError('Character group has no recovered bond system')
    db.execute('INSERT OR IGNORE INTO bonds(uid,character_group) VALUES(?,?)',(uid,group))
    if auto_max_bonds():
        maximum=max(table('BondLevel'),key=lambda r:r['bond_level'])
        db.execute('UPDATE bonds SET consumed=max(consumed,?),completed=max(completed,?) WHERE uid=? AND character_group=?',(maximum['required_bond_point5'],maximum['bond_level'],uid,group))
    points,consumed,completed=db.execute('SELECT points,consumed,completed FROM bonds WHERE uid=? AND character_group=?',(uid,group)).fetchone()
    level=max((r['bond_level'] for r in table('BondLevel') if consumed>=r['required_bond_point5']),default=0)
    next_level=next((r for r in table('BondLevel') if r['bond_level']==level+1),None)
    gauge=sum(consumed>=next_level['required_bond_point'+str(n)] for n in range(1,5)) if next_level else 0
    return dict(characterGroupId=group,bondPoint=points,consumeBondPoint=consumed,bondLevel=level,bondGaugeStatus=gauge,completedBondBattleLevel=completed)

def gain_bonds(db,uid,cids,mode=1):
    groups={r['character_group_id'] for r in table('BondGroup')}
    properties={r['character_id']:r for r in table('CharacterProperty')}
    selected={properties[c]['character_group_id'] for c in cids if c in properties and properties[c]['character_group_id'] in groups}
    amount=next((r['bond_point_gain'] for r in table('BondPointGain') if r['battle_mode_id']==mode),0)
    result=[]
    for group in sorted(selected):
        bond_state(db,uid,group)
        db.execute('UPDATE bonds SET points=points+? WHERE uid=? AND character_group=?',(amount,uid,group))
        result.append(dict(characterGroupId=group,bondPoint=amount))
    return result

def handle(db,uid,command,req):
    if command in (4119,4121):
        name='ItemSoulMulti' if command==4119 else 'ItemArtsAbility'
        return {'items':gameplay.inventory(db,uid,name,41 if command==4119 else 32)}
    if command==4120:
        cid=req['characterId'];owned(db,uid,cid)
        prop=next(r for r in table('CharacterProperty') if r['character_id']==cid)
        soul=next((r for r in table('ItemSoul') if r['character_id']==cid),None)
        if soul is None:raise ValueError('This unreleased character has no recovered Soul item')
        amount=0;consumes=[];seen=set()
        for item in req['items']:
            m=next((r for r in table('ItemSoulMulti') if r['item_id']==item['itemId']),None)
            if not m or item['itemId'] in seen or not 0<item['itemNum']<=m['num_limit']:raise ValueError('Invalid multi-soul quantity')
            if m['target_rarity']!=prop['character_rarity'] or m['target_attribute'] not in (50,prop['character_attribute_id']):raise ValueError('Incompatible multi-soul')
            amount+=item['itemNum'];seen.add(item['itemId'])
            if gameplay.materials():
                from economy import snapshot
                consumes.append(dict(resultCode=0,itemIns=snapshot(41,item['itemId'],m['num_limit'])))
            else:
                from economy import consume
                consumes.append(consume(db,uid,41,item['itemId'],item['itemNum']))
        if amount<=0:raise ValueError('No multi-souls selected')
        return dict(composedItem=give(db,uid,40,soul['item_id'],amount),consumedItemList=consumes)
    if command==4867:
        cid=req['characterId'];owned(db,uid,cid)
        slot=req['artsType'];arts=req['artsId']
        if cid==AVATAR_ID:
            master=next((r for r in table('ItemCustomizeArts') if r['item_id']==arts),None)
            if not master:raise ValueError('Unknown avatar art')
        else:
            spec=next(r for r in table('CharacterSpec') if r['character_id']==cid)
            field={1:'normal_arts1_spec_id',2:'normal_arts2_spec_id',3:'special_arts_spec_id'}.get(slot)
            if field is None or spec[field]<0:raise ValueError('Character Arts slot is unavailable')
            if arts!=spec[field]:raise ValueError('Art does not belong to character')
        source=next((r for r in table('ArtsAbility') if r['arts_ability_id']==req['artsAbilityId']),None)
        if not source:raise ValueError('Unknown Arts reroll material')
        consumed=zero_consume(source['cost_item_type'],source['cost_item_id'])
        if not gameplay.materials():
            from economy import consume
            rarity=next(r['character_rarity'] for r in table('CharacterProperty') if r['character_id']==cid)
            consumed=consume(db,uid,source['cost_item_type'],source['cost_item_id'],source['cost_num_rarity'+str(rarity)])
        rolled=weighted([r for r in table('ArtsAbilityTable') if r['arts_ability_table_id']==source['arts_ability_table_id']])['ability_id']
        pending=dict(lotteryStatus=1,characterId=cid,artsType=slot,artsId=arts,artsAbilityId=req['artsAbilityId'],lotteryResult=rolled)
        db.execute('INSERT INTO arts_pending VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET info=excluded.info',(uid,json.dumps(pending)))
        return dict(lotteryResult=rolled,consumedItem=consumed)
    if command in (4868,4869):
        row=db.execute('SELECT info FROM arts_pending WHERE uid=?',(uid,)).fetchone()
        info=json.loads(row[0]) if row else dict(lotteryStatus=0,characterId=0,artsType=0,artsId=0,artsAbilityId=0,lotteryResult=0)
        if command==4869:return info
        if not info['lotteryStatus']:return {}
        # Confirm accepts the rolled ability or retains the currently equipped one.
        if info['characterId']==AVATAR_ID:
            old=db.execute('SELECT ability FROM avatar_arts WHERE uid=? AND arts=?',(uid,info['artsId'])).fetchone()
        else:old=db.execute('SELECT ability FROM character_arts WHERE uid=? AND character=? AND slot=?',(uid,info['characterId'],info['artsType'])).fetchone()
        if req['artsAbilityId'] not in (info['lotteryResult'],old[0] if old else 0):raise ValueError('Unrecognized Arts lottery selection')
        if info['characterId']==AVATAR_ID:
            db.execute('INSERT INTO avatar_arts VALUES(?,?,?) ON CONFLICT(uid,arts) DO UPDATE SET ability=excluded.ability',(uid,info['artsId'],req['artsAbilityId']))
        else:db.execute('INSERT INTO character_arts VALUES(?,?,?,?) ON CONFLICT(uid,character,slot) DO UPDATE SET ability=excluded.ability',(uid,info['characterId'],info['artsType'],req['artsAbilityId']))
        db.execute('DELETE FROM arts_pending WHERE uid=?',(uid,));return {}
    if command==4873:
        page=req['page']
        if page<1:raise ValueError('Invalid bond inventory page')
        owned_ids={r[0] for r in db.execute('SELECT character_id FROM characters WHERE uid=?',(uid,))}
        groups={r['character_group_id'] for r in table('CharacterProperty') if r['character_id'] in owned_ids}&{r['character_group_id'] for r in table('BondGroup')}
        if auto_max_bonds():groups={r['character_group_id'] for r in table('BondGroup')}
        rows=[bond_state(db,uid,g) for g in sorted(groups)]
        return dict(page=page,pageSize=175,lastPage=max(1,(len(rows)+174)//175),bondInfos=rows[(page-1)*175:page*175])
    if command==4872:
        group=req['characterGroupId'];state=bond_state(db,uid,group)
        levels=table('BondLevel');target=next((r for r in levels if r['bond_level']==state['bondLevel']+1),None)
        consumed=state['consumeBondPoint'];rewards=[]
        blocked=any(r['bond_level']==state['bondLevel'] and r['bond_battle_flag'] and state['completedBondBattleLevel']<r['bond_level'] for r in levels)
        if target and not blocked:
            threshold=next(target['required_bond_point'+str(n)] for n in range(1,6) if target['required_bond_point'+str(n)]>consumed)
            used=min(state['bondPoint'],threshold-consumed)
            db.execute('UPDATE bonds SET consumed=consumed+?,points=points-? WHERE uid=? AND character_group=?',(used,used,uid,group))
            if consumed+used>=target['required_bond_point5']:
                rewards.append(dict(bondLevel=target['bond_level'],rewardResult=give(db,uid,target['reward_item_type'],target['reward_item_id'],target['reward_item_num'])))
        state=bond_state(db,uid,group)
        flag=int(any(r['bond_level']==state['bondLevel'] and r['bond_battle_flag'] and state['completedBondBattleLevel']<r['bond_level'] for r in levels))
        return {k:state[k] for k in ('bondPoint','consumeBondPoint','bondLevel','bondGaugeStatus')}|dict(levelUpRewards=rewards,bondBattleFlag=flag)
    if command==4886:
        group=req['characterGroupId'];level=req['bondBattleLevel'];state=bond_state(db,uid,group)
        if not any(r['character_group_id']==group and r['bond_level']==level for r in table('BondBattle')) or state['bondLevel']<level:raise ValueError('Bond battle is not unlocked')
        for field in ('battleCharacter1Id','battleCharacter2Id'):
            if req[field]>0:owned(db,uid,req[field])
        info={k:req[k] for k in ('characterGroupId','bondBattleLevel','battleCharacter1Id','battleCharacter2Id')}
        info.update(sessionInfo=dict(sessionKey=secrets.token_hex(12)),battleStatus=1)
        db.execute('INSERT INTO bond_sessions VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET info=excluded.info',(uid,json.dumps(info)))
        return {'sessionInfo':info['sessionInfo']}
    if command in (4887,4888):
        row=db.execute('SELECT info FROM bond_sessions WHERE uid=?',(uid,)).fetchone()
        if not row and command==4888:
            return dict(sessionInfo=dict(sessionKey=''),bondBattleLevel=0,characterGroupId=0,battleCharacter1Id=0,battleCharacter2Id=0,battleStatus=0)
        if not row:raise ValueError('No bond battle session')
        info=json.loads(row[0])
        if command==4888:return {k:v for k,v in info.items() if k!='endResponse'}
        if req['sessionInfo']!=info['sessionInfo']:raise ValueError('Wrong bond battle session')
        if 'endResponse' in info:return info['endResponse']
        group=info['characterGroupId'];level=info['bondBattleLevel'];state=bond_state(db,uid,group);rewards=[]
        if req['result'] in (1,4) and state['completedBondBattleLevel']<level:
            master=next(r for r in table('BondBattle') if r['character_group_id']==group and r['bond_level']==level)
            rewards=[give(db,uid,r['item_type'],r['item_id'],r['item_num']) for r in table('BondBattleReward') if r['reward_group_id']==master['reward_group_id']]
            db.execute('UPDATE bonds SET completed=? WHERE uid=? AND character_group=?',(level,uid,group))
        value=dict(clearRewards=rewards,bondPointGainInfoList=[],newDay=0)
        info.update(battleStatus=0,endResponse=value);db.execute('UPDATE bond_sessions SET info=? WHERE uid=?',(json.dumps(info),uid))
        return value
    raise ValueError('Unknown development command')
