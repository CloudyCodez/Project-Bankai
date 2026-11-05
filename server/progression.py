"""Persistent local summon inventory, using recovered native tables and contracts."""
import gzip,json,secrets,time
from pathlib import Path
from functools import lru_cache
from wire import SCHEMA,encode,decode
import gameplay

ROOT=Path(__file__).resolve().parents[1]
COMMANDS={4112,4113,4114,4118,4119,4120,4121,4128,4129,4146,4688,4689,4693,4694,4695,4865,4866,4867,4868,4869,4870,4871,4872,4873,4883,4884,4885,4886,4887,4888,4889,5390}

@lru_cache(None)
def table(name):
    catalog=json.loads((ROOT/'research/master-table-catalog.json').read_bytes())
    guid=next(t['guid'] for t in catalog if t['name']=='MasterData'+name)
    return json.loads(gzip.decompress((ROOT/'assets/recovered-master'/f'{guid}.gz').read_bytes()))['data']

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS characters(uid INTEGER,character_id INTEGER,level INTEGER,exp INTEGER,grade INTEGER,registered INTEGER,PRIMARY KEY(uid,character_id))')
    db.execute('CREATE TABLE IF NOT EXISTS summon_receipts(uid INTEGER,command INTEGER,nonce INTEGER,request BLOB,response BLOB,PRIMARY KEY(uid,command,nonce))')
    db.execute('CREATE TABLE IF NOT EXISTS summon_counts(uid INTEGER,pack INTEGER,count INTEGER,PRIMARY KEY(uid,pack))')
    db.execute('CREATE TABLE IF NOT EXISTS update_character_grants(uid INTEGER,character INTEGER,PRIMARY KEY(uid,character))')
    db.execute('CREATE TABLE IF NOT EXISTS daily_shop_draws(uid INTEGER,pack INTEGER,day INTEGER,PRIMARY KEY(uid,pack,day))')
    db.execute('CREATE TABLE IF NOT EXISTS retry_summons(uid INTEGER PRIMARY KEY,items TEXT,confirmed INTEGER)')
    db.execute('CREATE TABLE IF NOT EXISTS swords(uid INTEGER PRIMARY KEY,info TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS avatar_tactics(uid INTEGER,slot INTEGER,info TEXT NOT NULL,PRIMARY KEY(uid,slot))')
    db.execute('CREATE TABLE IF NOT EXISTS avatar_tactics_selection(uid INTEGER PRIMARY KEY,slot INTEGER NOT NULL)')
    import development
    development.setup(db)
    db.commit()

def tactics(db,uid):
    """The native avatar link requires a loadout matching AvatarInfo.slotId."""
    row=db.execute('SELECT slot FROM avatar_tactics_selection WHERE uid=?',(uid,)).fetchone()
    slot=row[0] if row else 1
    rows=[json.loads(r[0]) for r in db.execute('SELECT info FROM avatar_tactics WHERE uid=? ORDER BY slot',(uid,))]
    if not any(r['slotId']==slot for r in rows):
        info=dict(slotId=slot,slotName='Loadout '+str(slot),battleStyle=0,normalArts1Id=921001011,normalArts2Id=921001012,specialArtsId=921001013,skillArtsId=921001014,ability1Id=930000001,ability2Id=930000002,ability3Id=0,ability4Id=0,archeType=0)
        db.execute('INSERT INTO avatar_tactics VALUES(?,?,?)',(uid,slot,json.dumps(info)))
        rows.append(info)
    return slot,rows

def character(db,uid,row):
    from development import character_stats
    return character_stats(db,uid,row)

def give(db,uid,kind,item,count):
    if kind==40:
        soul=next(r for r in table('ItemSoul') if r['item_id']==item)
        db.execute('INSERT OR IGNORE INTO characters VALUES(?,?,1,0,0,?)',(uid,soul['character_id'],int(time.time()*1000)))
    db.execute('INSERT INTO wallet VALUES(?,?,?,?) ON CONFLICT(uid,item_type,item_id) DO UPDATE SET quantity=quantity+excluded.quantity',(uid,kind,item,count))
    quantity=db.execute('SELECT quantity FROM wallet WHERE uid=? AND item_type=? AND item_id=?',(uid,kind,item)).fetchone()[0]
    # Reward.item describes the grant; ItemIns describes the resulting wallet.
    # Native inventory/duplicate-rank updates consume this absolute snapshot.
    ins=dict(insId=0,itemType=kind,itemId=item,itemNum=list(quantity.to_bytes(8,'big')),itemVar=0,realVar=quantity)
    return dict(resultCode=0,item=dict(itemType=kind,itemId=item,itemCount=count),itemInsList=[ins])

def summon_balance(pack):
    return 999999 if pack['consume_item_type']==10 else 9999

def handle(db,uid,command,body):
    setup(db)
    contract=SCHEMA['commands'][str(command)]
    request,end=decode(contract['request'],body,10)
    if end!=len(body):raise ValueError('Trailing progression request bytes')
    nonce=request.get('nonce')
    if nonce is not None:
        receipt=db.execute('SELECT request,response FROM summon_receipts WHERE uid=? AND command=? AND nonce=?',(uid,command,nonce)).fetchone()
        if receipt:
            if receipt[0]!=body[10:]:raise ValueError('Nonce reused with a different request')
            if command==4688 and gameplay.currency():
                # Repair receipts produced by the old one-byte zero without
                # rolling again or granting a second set of rewards.
                old={};offset=0
                fields=SCHEMA['types'][contract['response']][1:]
                for field in fields:old[field['name']],offset=decode(field['type'],receipt[1],offset)
                pack=next(r for r in table('GashaPack') if r['gasha_pack_id']==request['gashaId'])
                if int.from_bytes(bytes(old['consumeItem']['itemNum']),'big')!=summon_balance(pack):
                    old['consumeItem']['itemNum']=list(summon_balance(pack).to_bytes(8,'big'))
                    fixed=b''.join(encode(f['type'],old[f['name']]) for f in fields)
                    with db:db.execute('UPDATE summon_receipts SET response=? WHERE uid=? AND command=? AND nonce=?',(fixed,uid,command,nonce))
                    return fixed
            return receipt[1]
    with db:
        import development
        if command in development.COMMANDS:
            value=development.handle(db,uid,command,request)
        elif command in (4870,4871,4889):
            slot,rows=tactics(db,uid)
            if command==4870:
                info=request['tacticsInfo']
                if not 1<=info['slotId']<=255:raise ValueError('Invalid tactics slot')
                arts={r['item_id']:r for r in table('ItemCustomizeArts')}
                for field,kind in [('normalArts1Id',0),('normalArts2Id',0),('specialArtsId',1),('skillArtsId',2)]:
                    if info[field] not in arts or arts[info[field]]['arts_type']!=kind:raise ValueError('Invalid tactics art')
                abilities={0,-1}|{r['item_id'] for r in table('ItemCustomizeAbility')}
                if any(info['ability'+str(n)+'Id'] not in abilities for n in range(1,5)):raise ValueError('Invalid tactics ability')
                db.execute('INSERT INTO avatar_tactics VALUES(?,?,?) ON CONFLICT(uid,slot) DO UPDATE SET info=excluded.info',(uid,info['slotId'],json.dumps(info)))
                value={}
            elif command==4889:
                if not any(r['slotId']==request['equipSlotId'] for r in rows):raise ValueError('Unknown tactics slot')
                db.execute('INSERT INTO avatar_tactics_selection VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET slot=excluded.slot',(uid,request['equipSlotId']))
                value={}
            else:value=dict(equipmentSlotId=slot,tacticsInfos=rows)
        elif command==4128:
            equipped=dict(db.execute('SELECT arts,ability FROM avatar_arts WHERE uid=?',(uid,)))
            value={'artsList':[dict(artsId=r['item_id'],artsAbilityId=equipped.get(r['item_id'],0),registeredDate=-1) for r in table('ItemCustomizeArts')]}
        elif command==4129:
            value={'abilityList':[dict(abilityId=r['item_id'],registeredDate=-1) for r in table('ItemCustomizeAbility')]}
        elif command in (4883,4884,4885):
            row=db.execute('SELECT info FROM swords WHERE uid=?',(uid,)).fetchone()
            if row:info=json.loads(row[0])
            else:
                record=json.loads((ROOT/'server/empty_lists.json').read_bytes())['4883']
                info,end=decode('ALMA.Api.SwordInfo',bytes.fromhex(record['suffix']))
            if command==4884:
                if not request['swordName'].strip() or any(ord(ch)<32 for name in ('swordName','release1','release2') for ch in request[name]):raise ValueError('Invalid custom sword name or release text')
                for key,val in request.items():info[key]=val
            elif command==4885:
                custom=request.get('customInfo',request.get('swordCustomInfo'))
                if custom is None:raise ValueError('Missing sword customization')
                masters=table('ItemCustomSword')
                for field,category in [('bladeId',100),('tsubaId',200),('hiltId',300),('scabbardStickerId',401),('accessoryId',500),('scabbardId',400),('effectId',600)]:
                    if not any(r['item_id']==custom[field] and r['category']==category and not r['disable_flag'] for r in masters):raise ValueError('Invalid sword part')
                info['swordCustomInfo']=custom
            db.execute('INSERT INTO swords VALUES(?,?) ON CONFLICT(uid) DO UPDATE SET info=excluded.info',(uid,json.dumps(info)))
            value={'swordInfo':info} if command==4883 else {}
        elif command==4118:
            # Exact 12 unreleased character groups requested for local testing.
            # Grant only four-star variants; exclude enemy/NPC groups.
            groups={100203,100205,100402,100702,100704,100901,101301,101401,101501,102003,102701,107601} if gameplay.option('grantUnreleased') else set()
            # Updated roster additions are supplied without a banner in either
            # play mode. Native SoulRank thresholds determine each rarity cap.
            for prop in table('CharacterProperty'):
                if prop['character_group_id'] not in {101503,102802}:continue
                cid=prop['character_id']
                if db.execute('SELECT 1 FROM update_character_grants WHERE uid=? AND character=?',(uid,cid)).fetchone():continue
                soul=next(r for r in table('ItemSoul') if r['character_id']==cid)
                maximum=max(r['need_soul_num'] for r in table('SoulRank') if r['rarity']==prop['character_rarity'])
                current=db.execute('SELECT quantity FROM wallet WHERE uid=? AND item_type=40 AND item_id=?',(uid,soul['item_id'])).fetchone()
                give(db,uid,40,soul['item_id'],max(0,maximum-(current[0] if current else 0)))
                db.execute('INSERT INTO update_character_grants VALUES(?,?)',(uid,cid))
            specs={r['character_id'] for r in table('CharacterSpec')}
            for r in table('CharacterProperty'):
                cid=r['character_id']
                if r['character_group_id'] in groups and r['character_rarity']==4 and cid in specs:
                    db.execute('INSERT OR IGNORE INTO characters VALUES(?,?,1,0,0,?)',(uid,cid,int(time.time()*1000)))
            page=request['page']
            if page<1:raise ValueError('Invalid character page')
            rows=db.execute('SELECT character_id,level,exp,grade,registered FROM characters WHERE uid=? ORDER BY character_id',(uid,)).fetchall()
            value=dict(page=page,pageSize=175,lastPage=max(1,(len(rows)+174)//175),items=[character(db,uid,r) for r in rows[(page-1)*175:page*175]])
        elif command==4114:
            page=request['page']
            if page<1:raise ValueError('Invalid soul inventory page')
            rows=db.execute('SELECT item_id,quantity FROM wallet WHERE uid=? AND item_type=40 ORDER BY item_id',(uid,)).fetchall()
            value=dict(page=page,pageSize=175,lastPage=max(1,(len(rows)+174)//175),items=[dict(itemId=r[0],itemNum=r[1]) for r in rows[(page-1)*175:page*175]])
        elif command in (4112,4113):
            source='ItemExp' if command==4112 else 'ItemCharacterGradePromotion'
            value={'items':gameplay.inventory(db,uid,source,30 if command==4112 else 31)}
        elif command==4146:
            value={'items':gameplay.inventory(db,uid,'ItemGashaTicket',15)}
        elif command==4689:
            packs=table('GashaPack');page=request['page']
            if page!=1:raise ValueError('Invalid summon page')
            counts=dict(db.execute('SELECT pack,count FROM summon_counts WHERE uid=?',(uid,)))
            daily_series={r['gasha_series_id'] for r in table('GashaSeries') if r['gasha_type_id']==4 and r['reset_mode']==1}
            for pack in packs:
                if pack['gasha_series_id'] in daily_series:
                    counts[pack['gasha_pack_id']]=db.execute('SELECT count(*) FROM daily_shop_draws WHERE uid=? AND pack=? AND day=?',(uid,pack['gasha_pack_id'],int(time.time()//86400))).fetchone()[0]
            value=dict(page=1,pageSize=175,lastPage=1,gashaInfoList=[dict(gashaPackId=r['gasha_pack_id'],gashaSeriesId=r['gasha_series_id'],currentDrawCount=counts.get(r['gasha_pack_id'],0),startDashFlag=0,stepNumber=r['step_number'],unlockStatus=0,beginDate=r['begin_date'],endDate=r['end_date']) for r in packs])
        elif command in (4688,5390):
            pack=next((r for r in table('GashaPack') if r['gasha_pack_id']==request['gashaId']),None)
            if pack is None:raise ValueError('Unknown recovered summon pack')
            series=next(r for r in table('GashaSeries') if r['gasha_series_id']==pack['gasha_series_id'])
            daily=series['gasha_type_id']==4 and series['reset_mode']==1
            if command==5390 and not daily:raise ValueError('Not a recovered daily shop lottery')
            if daily:
                if pack['consume_item_num']!=0:raise ValueError('Daily shop lottery is not free')
                if db.execute('SELECT 1 FROM daily_shop_draws WHERE uid=? AND pack=? AND day=?',(uid,pack['gasha_pack_id'],int(time.time()//86400))).fetchone():raise ValueError('Daily shop reward already received')
            vanilla_balance=None
            if not gameplay.currency():
                from economy import consume,balance as wallet_balance
                kind,item,cost=pack['consume_item_type'],pack['consume_item_id'],pack['consume_item_num']
                if kind==10:
                    paid,free=gameplay.stones(db,uid)
                    if paid+free<cost:raise ValueError('Insufficient summon currency')
                    use_free=min(free,cost)
                    consume(db,uid,10,100000001,use_free);consume(db,uid,10,100000000,cost-use_free)
                    vanilla_balance=paid+free-cost
                else:
                    consume(db,uid,kind,item,cost);vanilla_balance=wallet_balance(db,uid,kind,item)
            rewards=[]
            for draw in (r for r in table('GashaTable') if r['gasha_pack_id']==pack['gasha_pack_id']):
                pool=[r for r in table('GashaTableItem') if r['gasha_table_id']==draw['gasha_table_id'] and r['weight']>0]
                if not pool:raise ValueError('Missing recovered summon pool')
                from summon_rates import boosted_pool
                pool=boosted_pool(pool)
                total=sum(r['weight'] for r in pool)
                for _ in range(draw['lottery_num']):
                    roll=secrets.randbelow(total)
                    for item in pool:
                        roll-=item['weight']
                        if roll<0:break
                    rewards.append(give(db,uid,item['item_type'],item['item_id'],item['item_num']))
            if not rewards:raise ValueError('Summon pack has no recovered draw table')
            if daily:db.execute('INSERT INTO daily_shop_draws VALUES(?,?,?)',(uid,pack['gasha_pack_id'],int(time.time()//86400)))
            db.execute('INSERT INTO summon_counts VALUES(?,?,1) ON CONFLICT(uid,pack) DO UPDATE SET count=count+1',(uid,pack['gasha_pack_id']))
            # Testing mode: roll the native pool, preserve testing supplies.
            # ItemInsExtensions reverses this byte vector and decodes an
            # Int32 (4 bytes) or Int64 (otherwise). A one-byte zero throws.
            bonuses=[give(db,uid,r['item_type'],r['item_id'],r['item_num']) for r in table('GashaReward') if r['reward_pack_id']==pack['reward_pack_id']]
            balance=summon_balance(pack) if gameplay.currency() else vanilla_balance
            value=dict(gashaRewardList=rewards,bonusItemList=bonuses,consumeItem=dict(insId=0,itemType=pack['consume_item_type'],itemId=pack['consume_item_id'],itemNum=list(balance.to_bytes(8,'big')),itemVar=0,realVar=balance))
        elif command in (4693,4694,4695):
            row=db.execute('SELECT items,confirmed FROM retry_summons WHERE uid=?',(uid,)).fetchone()
            items=json.loads(row[0]) if row else []
            confirmed=row[1] if row else -1
            if command==4694:
                if confirmed>=0:raise ValueError('Retry summon already confirmed')
                pool=table('RetryGashaTable');items=[]
                for fixed,n in ((0,9),(1,1)):
                    from summon_rates import boosted_pool
                    choices=boosted_pool([r for r in pool if r['fixed_flag']==fixed and r['weight']>0])
                    for _ in range(n):
                        roll=secrets.randbelow(sum(r['weight'] for r in choices))
                        for choice in choices:
                            roll-=choice['weight']
                            if roll<0:break
                        items.append(choice['item_id'])
                db.execute('INSERT INTO retry_summons VALUES(?,?,-1) ON CONFLICT(uid) DO UPDATE SET items=excluded.items',(uid,json.dumps(items)))
            if command==4695:
                if not items or confirmed>=0:raise ValueError('No unconfirmed retry summon')
                value={'result':[give(db,uid,40,item,1) for item in items]}
                db.execute('UPDATE retry_summons SET confirmed=? WHERE uid=?',(int(time.time()*1000),uid))
            else:
                value={'gashaItemList':items}
                if command==4693:value['confirmedDate']=confirmed
        elif command in (4865,4866):
            cid=request['characterId'];row=development.owned(db,uid,cid)
            rarity=next(r['character_rarity'] for r in table('CharacterProperty') if r['character_id']==cid)
            grade=next(r for r in table('CharacterGrade') if r['character_rarity']==rarity and r['character_grade_id']==row[3])
            level,exp,gid=row[1],row[2],row[3];consumed=[]
            if command==4865:
                for item in request['items']:
                    if not 0<item['itemNum']<=99999:raise ValueError('Invalid enhancement quantity')
                    master=next(r for r in table('ItemExp') if r['item_id']==item['itemId'])
                    attribute=next(r['character_attribute_id'] for r in table('CharacterProperty') if r['character_id']==cid)
                    exp+=master['attribute_exp_value' if master['attribute_id']==attribute else 'exp_value']*item['itemNum']
                    if not gameplay.materials():
                        from economy import consume
                        consumed.append(consume(db,uid,30,item['itemId'],item['itemNum']))
                eligible=[r for r in table('CharacterLevel') if r['character_rarity']==rarity and r['level']<=grade['level_cap'] and r['exp_total']<=exp]
                level=max(level,max(r['level'] for r in eligible))
            else:
                if grade['next_grade_id']<0:raise ValueError('Character already at final grade')
                if not gameplay.materials():
                    from economy import consume
                    if level<grade['level_cap']:raise ValueError('Reach the level cap before grade promotion')
                    attr=next(r['character_attribute_id'] for r in table('CharacterProperty') if r['character_id']==cid)
                    costs=[r for r in table('CharacterItem') if r['character_item_id']==grade['next_grade_consume_character_item_id'] and r['attribute_id']==attr]
                    if not costs:raise ValueError('No recovered promotion cost for character')
                    consumed=[consume(db,uid,31,r['item_id'],r['item_num']) for r in costs]
                gid=grade['next_grade_id']
            db.execute('UPDATE characters SET level=?,exp=?,grade=? WHERE uid=? AND character_id=?',(level,exp,gid,uid,cid))
            info=character(db,uid,(cid,level,exp,gid,row[4]));value=dict(level=level,sp=info['sp'],consumedItemList=consumed)
            if command==4865:value['charaExp']=exp
            else:value['grade']=gid
        import missions
        # Counter IDs are matched to recovered MissionPlayer text semantics.
        counter={4688:10026,4865:10012,4868:10013,4870:10021,4885:10025}.get(command)
        if counter:missions.bump(db,uid,counter)
        fields=SCHEMA['types'][contract['response']][1:]
        result=b''.join(encode(f['type'],value[f['name']]) for f in fields)
        if nonce is not None:db.execute('INSERT INTO summon_receipts VALUES(?,?,?,?,?)',(uid,command,nonce,body[10:],result))
        return result
