"""Local mail, login rewards, packs and medal exchanges."""
import json,time,datetime
from progression import table,give,setup as inventory_setup
from wire import SCHEMA,encode,decode

COMMANDS={4104,4116,4117,4137,4144,4148,4152,4153,4353,4354,4355,4360,4361,4368,5376,5377,5378}
TESTER_MESSAGE_ID=910001
TESTER_MESSAGE='Thank you for testing Project: Bankai!'

def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS mail(id INTEGER PRIMARY KEY AUTOINCREMENT,uid INTEGER,kind INTEGER,item INTEGER,quantity INTEGER,claimed INTEGER DEFAULT 0,expires INTEGER DEFAULT -1)')
    db.execute('CREATE TABLE IF NOT EXISTS login_bonus_days(uid INTEGER,bonus INTEGER,day INTEGER,count INTEGER,PRIMARY KEY(uid,bonus,day))')
    db.execute('CREATE TABLE IF NOT EXISTS login_bonus_boxes(id INTEGER PRIMARY KEY AUTOINCREMENT,uid INTEGER,bonus INTEGER,count INTEGER,reward INTEGER,kind INTEGER,item INTEGER,quantity INTEGER,claimed INTEGER DEFAULT 0,UNIQUE(uid,bonus,count,reward))')
    db.execute('CREATE TABLE IF NOT EXISTS economy_receipts(uid INTEGER,command INTEGER,nonce INTEGER,request BLOB,response BLOB,PRIMARY KEY(uid,command,nonce))')
    db.execute('CREATE TABLE IF NOT EXISTS medal_trades(uid INTEGER,offer INTEGER,period INTEGER,count INTEGER,PRIMARY KEY(uid,offer,period))')
    db.execute('CREATE TABLE IF NOT EXISTS starter_mail(uid INTEGER PRIMARY KEY,orb_mail INTEGER,ticket_mail INTEGER)')

def seed_starter_mail(db,uid):
    import gameplay
    if gameplay.custom() or db.execute('SELECT 1 FROM starter_mail WHERE uid=?',(uid,)).fetchone():return
    with db:
        orb=db.execute('INSERT INTO mail(uid,kind,item,quantity) VALUES(?,10,100000001,30000)',(uid,)).lastrowid
        ticket=db.execute('INSERT INTO mail(uid,kind,item,quantity) VALUES(?,15,150000004,100)',(uid,)).lastrowid
        db.execute('INSERT INTO starter_mail VALUES(?,?,?)',(uid,orb,ticket))

def balance(db,uid,kind,item):
    row=db.execute('SELECT quantity FROM wallet WHERE uid=? AND item_type=? AND item_id=?',(uid,kind,item)).fetchone()
    return row[0] if row else 0

def snapshot(kind,item,quantity):
    return dict(insId=0,itemType=kind,itemId=item,itemNum=list(quantity.to_bytes(8,'big')),itemVar=0,realVar=quantity)

def consume(db,uid,kind,item,count):
    if count<0:raise ValueError('Negative cost')
    current=balance(db,uid,kind,item)
    if current<count:raise ValueError('Insufficient local inventory')
    db.execute('UPDATE wallet SET quantity=quantity-? WHERE uid=? AND item_type=? AND item_id=?',(count,uid,kind,item))
    return dict(resultCode=0,itemIns=snapshot(kind,item,current-count))

def page(rows,number,key):
    if number<1:raise ValueError('Page must start at one')
    return dict(page=number,pageSize=175,lastPage=max(1,(len(rows)+174)//175),**{key:rows[(number-1)*175:number*175]})

def refresh_login(db,uid):
    now=int(time.time()*1000);day=int(time.time()//86400)
    for bonus in table('LoginBonus'):
        bid=bonus['login_bonus_id']
        if not bonus['started_date']<=now<bonus['ended_date']:continue
        if db.execute('SELECT 1 FROM login_bonus_days WHERE uid=? AND bonus=? AND day=?',(uid,bid,day)).fetchone():continue
        count=db.execute('SELECT count(*) FROM login_bonus_days WHERE uid=? AND bonus=?',(uid,bid)).fetchone()[0]+1
        db.execute('INSERT INTO login_bonus_days VALUES(?,?,?,?)',(uid,bid,day,count))
        rewards=[r for r in table('LoginBonusReward') if r['reward_table_id']==bonus['reward_table_id']]
        maximum=max((r['login_count'] for r in rewards),default=0)
        # Type 2 is the continuing login calendar; other recovered campaigns
        # stop at their final reward instead of silently repeating it.
        reward_count=(count-1)%maximum+1 if bonus['login_bonus_type']==2 and maximum else count
        for r in rewards:
            if r['login_count']==reward_count:
                db.execute('INSERT OR IGNORE INTO login_bonus_boxes(uid,bonus,count,reward,kind,item,quantity) VALUES(?,?,?,?,?,?,?)',(uid,bid,count,r['reward_id'],r['item_type'],r['item_id'],r['item_num']))

def reset_period(master):
    # Native ShopItemPurchasableCountResetMode: none, daily, date, monthly.
    mode=master['reset_mode'];day=int(time.time()//86400)
    if mode==1:return day
    if mode==2:return int(time.time()*1000>=master['reset_date'])
    if mode==3:
        date=datetime.datetime.fromtimestamp(time.time(),datetime.timezone.utc)
        return date.year*12+date.month
    return 0

def handle(db,uid,command,body):
    inventory_setup(db);setup(db)
    contract=SCHEMA['commands'][str(command)];req,end=decode(contract['request'],body,10)
    if end!=len(body):raise ValueError('Trailing economy request')
    nonce=req.get('nonce')
    if nonce is not None:
        old=db.execute('SELECT request,response FROM economy_receipts WHERE uid=? AND command=? AND nonce=?',(uid,command,nonce)).fetchone()
        if old:
            if old[0]!=body[10:]:raise ValueError('Economy nonce reused')
            return old[1]
    with db:
        if command==4104:
            if req['customMessageId']!=TESTER_MESSAGE_ID:raise ValueError('Unknown local mail message')
            value={'message':TESTER_MESSAGE}
        elif command in (4353,4354):
            seed_starter_mail(db,uid)
            rows=db.execute('SELECT id,kind,item,quantity,expires FROM mail WHERE uid=? AND claimed=? AND (expires<0 OR expires>?) ORDER BY id DESC',(uid,int(command==4354),int(time.time()*1000))).fetchall()
            p=req['page'];paged=page(rows,p,'rows')
            value=dict(presentBoxList=[dict(presentBoxId=r[0],itemType=r[1],itemId=r[2],itemNum=r[3],titleDefType=0,titleId=0,descriptionDefType=0,descriptionId=0,limitDate=r[4]) for r in paged['rows']],pageSize=175,page=p,isNextPage=int(p<paged['lastPage']))
            starter=db.execute('SELECT orb_mail,ticket_mail FROM starter_mail WHERE uid=?',(uid,)).fetchone()
            if starter:
                for parcel in value['presentBoxList']:
                    if parcel['presentBoxId'] in starter:parcel.update(titleDefType=2,titleId=TESTER_MESSAGE_ID,descriptionDefType=2,descriptionId=TESTER_MESSAGE_ID)
            if command==4353:value['presentCount']=len(rows)
        elif command==4355:
            rewards=[]
            for ident in dict.fromkeys(req['presentBoxIds']):
                row=db.execute('SELECT kind,item,quantity FROM mail WHERE uid=? AND id=? AND claimed=0 AND (expires<0 OR expires>?)',(uid,ident,int(time.time()*1000))).fetchone()
                if row:
                    rewards.append(dict(presentBoxId=ident,**give(db,uid,*row)))
                    db.execute('UPDATE mail SET claimed=1 WHERE uid=? AND id=?',(uid,ident))
            value={'givenItemList':rewards}
        elif command in (4360,4361,4368):
            refresh_login(db,uid)
            if command==4360:
                rows=[dict(loginBonusBoxId=r[0],itemType=r[1],itemId=r[2],itemNum=r[3],loginBonusId=r[4],loginCount=r[5]) for r in db.execute('SELECT id,kind,item,quantity,bonus,count FROM login_bonus_boxes WHERE uid=? AND claimed=0 ORDER BY id',(uid,))]
                value=page(rows,req['page'],'loginBonusBoxList')
            elif command==4368:
                rows=[]
                for bonus in table('LoginBonus'):
                    count=db.execute('SELECT count(*) FROM login_bonus_days WHERE uid=? AND bonus=?',(uid,bonus['login_bonus_id'])).fetchone()[0]
                    maximum=max((r['login_count'] for r in table('LoginBonusReward') if r['reward_table_id']==bonus['reward_table_id']),default=1)
                    rows.append(dict(loginBonusId=bonus['login_bonus_id'],loginCount=(count-1)%maximum+1 if count and bonus['login_bonus_type']==2 else min(count,maximum),loopCount=(count-1)//maximum if count and bonus['login_bonus_type']==2 else 0))
                value={'loginBonusInfos':rows}
            else:
                rows=[]
                for ident in dict.fromkeys(req['loginBonusBoxIds']):
                    row=db.execute('SELECT kind,item,quantity FROM login_bonus_boxes WHERE uid=? AND id=? AND claimed=0',(uid,ident)).fetchone()
                    if row:
                        rows.append(dict(loginBonusBoxId=ident,rewardResult=give(db,uid,*row)))
                        db.execute('UPDATE login_bonus_boxes SET claimed=1 WHERE uid=? AND id=?',(uid,ident))
                if rows:
                    from missions import bump
                    bump(db,uid,10002,len(rows))
                value={'givenItemList':rows}
        elif command==4148:
            # The default title is always owned. Story-earned titles are
            # inventory rewards, not an empty list on each login.
            titles={940000000}|{r[0] for r in db.execute('SELECT item_id FROM wallet WHERE uid=? AND item_type=94 AND quantity>0',(uid,))}
            valid={r['item_id'] for r in table('ItemTitle')}
            value=page([dict(itemId=ident,registeredDate=-1) for ident in sorted(titles&valid)],req['page'],'items')
        elif command==4153:
            valid={r['item_id'] for r in table('ItemStamina')}
            value={'items':[dict(itemId=ident,itemNum=quantity) for ident,quantity in db.execute('SELECT item_id,quantity FROM wallet WHERE uid=? AND item_type=19 AND quantity>0 ORDER BY item_id',(uid,)) if ident in valid]}
        elif command in (4116,4137,4152):
            kind={4116:16,4137:17,4152:81}[command]
            value=page([dict(itemId=r[0],itemNum=r[1]) for r in db.execute('SELECT item_id,quantity FROM wallet WHERE uid=? AND item_type=? AND quantity>0 ORDER BY item_id',(uid,kind))],req['page'],'items')
        elif command in (4117,4144):
            is_select=command==4144;ident=req['selectPackId'] if is_select else req['itemPackId'];count=req['count']
            if not 0<count<=9999:raise ValueError('Invalid pack quantity')
            master=next((r for r in table('ItemSelectPack' if is_select else 'ItemPack') if r['item_id']==ident),None)
            if master is None:raise ValueError('No recovered definition for this pack')
            if is_select:
                selectors=req['selectorIds']
                if len(selectors)!=master['selection_quantity'] or len(set(selectors))!=len(selectors):raise ValueError('Invalid pack selection count')
                rows=[r for r in table('SelectPackTable') if r['select_pack_table_id']==master['select_pack_table_id'] and r['selector_id'] in selectors]
                if len(rows)!=len(selectors):raise ValueError('Unknown pack selection')
            else:
                raise ValueError('Recovered ordinary ItemPack tables are empty')
            spent=consume(db,uid,17 if is_select else 16,ident,count)
            value=dict(consumedItem=spent['itemIns'],items=[give(db,uid,r['item_type'],r['item_id'],r['item_num']*count) for r in rows])
        elif command in (5376,5377):
            rows=[];now=int(time.time()*1000)
            for r in table('MedalShopMaster'):
                if not r['start_date']<=now<r['end_date']:continue
                if command==5377 and r['medal_shop_item_id'] not in req['medalShopIdList']:continue
                period=reset_period(r)
                old=db.execute('SELECT count FROM medal_trades WHERE uid=? AND offer=? AND period=?',(uid,r['medal_shop_item_id'],period)).fetchone()
                rows.append(dict(medalShopItemId=r['medal_shop_item_id'],tradedCount=old[0] if old else 0,unlockStatus=0))
            value=page(rows,req['page'],'medalShopItemList')
        elif command==5378:
            m=next((r for r in table('MedalShopMaster') if r['medal_shop_item_id']==req['medalShopItemId']),None)
            count=req['tradeCount'];now=int(time.time()*1000)
            if not m or not 0<count<=9999 or not m['start_date']<=now<m['end_date']:raise ValueError('Invalid medal exchange')
            period=reset_period(m);old=db.execute('SELECT count FROM medal_trades WHERE uid=? AND offer=? AND period=?',(uid,m['medal_shop_item_id'],period)).fetchone();traded=old[0] if old else 0
            if m['tradable_count']>=0 and traded+count>m['tradable_count']:raise ValueError('Exchange purchase limit reached')
            spent=consume(db,uid,m['need_item_type'],m['need_item_id'],m['need_item_num']*count)
            reward=give(db,uid,m['item_type'],m['item_id'],m['item_num']*count)
            db.execute('INSERT INTO medal_trades VALUES(?,?,?,?) ON CONFLICT(uid,offer,period) DO UPDATE SET count=excluded.count',(uid,m['medal_shop_item_id'],period,traded+count))
            value=dict(consumeItems=[spent],tradeItem=reward,tradedCount=traded+count)
        else:raise ValueError('Unknown economy command')
        raw=b''.join(encode(f['type'],value[f['name']]) for f in SCHEMA['types'][contract['response']][1:])
        if nonce is not None:db.execute('INSERT INTO economy_receipts VALUES(?,?,?,?,?)',(uid,command,nonce,body[10:],raw))
        return raw
