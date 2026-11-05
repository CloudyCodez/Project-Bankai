"""Home initialization from the recovered native response contract."""
import time,json
from wire import encode,decode,SCHEMA
COMMANDS={4352,4357,4371,4372,4373,4375}
DEFAULT_TOPS=dict(characterTopCharacterId=1007024,battleTopCharacterId=1007024,homeCharacterId=1007024)
# Dark Ichigo's battle model exists, but selecting him as the Home model
# stalls this client before Home finishes loading. Keep the requested choice
# for future asset restoration; never send this known-broken Home selection.
UNSUPPORTED_HOME_GROUPS={100205}

def top_characters(db,uid):
    row=db.execute('SELECT value FROM settings WHERE uid=? AND key=?',(uid,'top_characters')).fetchone() if db is not None else None
    selected=dict(DEFAULT_TOPS)
    if row:selected.update(json.loads(row[0]))
    if selected['homeCharacterId']//10 in UNSUPPORTED_HOME_GROUPS:
        selected['homeCharacterId']=DEFAULT_TOPS['homeCharacterId']
    return {name:selected[name] for name in DEFAULT_TOPS}

def story_progress(db,uid):
    # Native IsExistInProgressMap tests StoryInfo.InProgressStoryId != -1.
    # Advertising a map without a session forces an invalid resume request.
    # HomeScene.ChangeSceneToStoryMode branches on ProgressStatus, not on
    # InProgressStoryId. Zero resumes the map; one opens map selection.
    # An ended session advertised as zero tries to load story -1/map 0.
    value=dict(inProgressStoryId=-1,inProgressMapId=0,inProgressDifficulty=0,inProgressStageId=0,progressStatus=1,highestReachedStoryId=10101,highestReachedMapId=1,highestClearedStoryId=0,highestClearedMapId=0)
    if db is None:return value
    import story
    story.ensure_initial_session(db,uid)
    tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'story_sessions' in tables:
        row=db.execute('SELECT state FROM story_sessions WHERE uid=?',(uid,)).fetchone()
        if row:
            state=json.loads(row[0])
            value.update(highestReachedStoryId=state['story'],highestReachedMapId=state['map'])
            if not state['ended']:
                value.update(inProgressStoryId=state['story'],inProgressMapId=state['map'],inProgressDifficulty=state['difficulty'],inProgressStageId=state['stage'],progressStatus=0)
    if 'story_map_clears' in tables:
        cleared=db.execute('SELECT story,map FROM story_map_clears WHERE uid=? AND count>0 ORDER BY story DESC,map DESC LIMIT 1',(uid,)).fetchone()
        if cleared:value.update(highestClearedStoryId=cleared[0],highestClearedMapId=cleared[1])
    # Replaying an earlier map must not roll back the chapter list's progress.
    candidates=[(value['highestReachedStoryId'],value['highestReachedMapId']),(value['highestClearedStoryId'],value['highestClearedMapId'])]
    visited=db.execute('SELECT story,map FROM story_map_visits WHERE uid=? ORDER BY story DESC,map DESC LIMIT 1',(uid,)).fetchone()
    if visited:candidates.append(tuple(visited))
    furthest=max(candidates)
    value.update(highestReachedStoryId=furthest[0],highestReachedMapId=furthest[1])
    return value

def handle(db,uid,body,command=4352):
    if command in (4357,4371,4372,4373,4375):
        request,end=decode(SCHEMA['commands'][str(command)]['request'],body,10)
        if end!=len(body):raise ValueError('Trailing profile request')
        if command==4371:
            if not request['playerName'].strip():raise ValueError('Empty player name')
            db.execute('UPDATE accounts SET name=? WHERE uid=?',(request['playerName'],uid))
        elif command==4375:
            db.execute('INSERT INTO settings VALUES(?,?,?) ON CONFLICT(uid,key) DO UPDATE SET value=excluded.value',(uid,'top_characters',json.dumps(request)))
        else:
            if command==4372:
                from progression import table
                ident=request['itemId']
                if ident not in {r['item_id'] for r in table('ItemTitle')}:raise ValueError('Unknown title')
                if ident!=940000000 and not db.execute('SELECT 1 FROM wallet WHERE uid=? AND item_type=94 AND item_id=? AND quantity>0',(uid,ident)).fetchone():raise ValueError('Title is not owned')
            if command==4357:
                import datetime
                datetime.date(2000,request['birthdayMm'],request['birthdayDd'])
            row=db.execute('SELECT value FROM settings WHERE uid=? AND key=?',(uid,'profile')).fetchone()
            profile=json.loads(row[0]) if row else {}
            if command==4372 and profile.get('itemId',940000000)!=request['itemId']:
                import missions
                missions.bump(db,uid,10016)
            profile.update(request)
            db.execute('INSERT INTO settings VALUES(?,?,?) ON CONFLICT(uid,key) DO UPDATE SET value=excluded.value',(uid,'profile',json.dumps(profile)))
        db.commit()
        return b''
    if len(body)!=10:raise ValueError('Invalid home request')
    import missions,economy
    if db is not None:
        missions.setup(db);economy.setup(db)
        economy.seed_starter_mail(db,uid)
        economy.refresh_login(db,uid)
        # Older builds persisted the title but omitted its mission event.
        # An owned non-default selection proves at least one successful change.
        profile_row=db.execute("SELECT value FROM settings WHERE uid=? AND key='profile'",(uid,)).fetchone()
        selected_title=json.loads(profile_row[0]).get('itemId',940000000) if profile_row else 940000000
        if selected_title!=940000000 and db.execute('SELECT 1 FROM wallet WHERE uid=? AND item_type=94 AND item_id=? AND quantity>0',(uid,selected_title)).fetchone() and not missions.query(db,'SELECT sum(value) FROM mission_counters WHERE uid=? AND counter=10016',(uid,)):
            missions.bump(db,uid,10016)
    current_story=story_progress(db,uid)
    active_task=missions.task(db,uid) if db is not None else None
    task_current,task_total=missions.progress(db,uid,active_task) if active_task else (0,1)
    tops=top_characters(db,uid)
    value={
      'userStatus':dict(playerLevel=missions.level(db,uid) if db is not None else 1,**tops),
      'staminaInfo':dict(currentStamina=100,healingInterval=300,nextHealingTime=int(time.time()*1000)+300000,healingCount=0),
      'notificationStatus':dict(presentCount=missions.query(db,'SELECT count(*) FROM mail WHERE uid=? AND claimed=0 AND (expires<0 OR expires>?)',(uid,int(time.time()*1000))) if db is not None else 0,missionCount=missions.ready_count(db,uid) if db is not None else 0,loginBonusCount=missions.query(db,'SELECT count(*) FROM login_bonus_boxes WHERE uid=? AND claimed=0',(uid,)) if db is not None else 0,vipPackageCount=0,webstoreReceivableItemCount=0),
      'currentMainStoryProgress':current_story,
      'isMyRoomDailyRewardReceivable':int(__import__('myroom').daily_available(db,uid)) if db is not None else 0,'informationLastUpdateDate':0,
      'currentTaskId':active_task['task_id'] if active_task else -1,'currentTaskProgStatus':2 if task_current>=task_total else 1,'premiumRewardOfTaskReceivable':False,
      'ghostBattleGradeId':0,'ghostBattlePromotionPrediction':0,
    }
    return b''.join(encode(f['type'],value[f['name']]) for f in SCHEMA['types']['ALMA.Api.GetHomeInfoResponse'][1:])
