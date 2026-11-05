import unittest,sqlite3,struct
from unittest.mock import patch
import reconnaissance as recon
import missions
from progression import setup,table
from wire import SCHEMA,encode,decode

class ReconTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:')
  self.db.execute('CREATE TABLE wallet(uid INTEGER,item_type INTEGER,item_id INTEGER,quantity INTEGER,PRIMARY KEY(uid,item_type,item_id))')
  setup(self.db)
  for cid in (1002024,1003024,1005044):self.db.execute('INSERT INTO characters VALUES(1,?,1,0,0,0)',(cid,))
  self.db.commit();self.call(4149);self.call(4150)
 def tearDown(self):self.db.close()
 def call(self,c,uid=1,**v):
  raw=recon.handle(self.db,uid,c,struct.pack('<Hq',c,1)+encode(SCHEMA['commands'][str(c)]['request'],v));out={};off=0
  for f in SCHEMA['types'][SCHEMA['commands'][str(c)]['response']][1:]:out[f['name']],off=decode(f['type'],raw,off)
  self.assertEqual(off,len(raw));return out
 def dispatch(self,nonce=1,place=100,chars=(1002024,1003024)):
  return self.call(6481,questPlaceId=place,nonce=nonce,**{'sallyCharacter'+str(i+1)+'Id':chars[i] if i<len(chars) else -1 for i in range(6)})
 def test_complete_dispatch_accelerate_claim_and_replay(self):
  with patch('reconnaissance.time.time',return_value=1793400000):
   before=self.call(4149)['items'][0]['itemNum']
   first=self.dispatch()
   self.assertEqual(first['questEndDate'],1793400000000+7*3600000)
   self.assertEqual(first,self.dispatch())
   self.assertEqual(missions.query(self.db,'SELECT sum(value) FROM mission_counters WHERE uid=1 AND counter=10011'),1)
   self.assertEqual(first['consumedItem']['itemIns']['realVar'],before-1)
   self.assertEqual(self.call(6480)['questPlaceInfos'][0]['questStatus'],1)
   with self.assertRaises(ValueError):self.call(6482,questPlaceIds=[100],nonce=2)
   fast=self.call(6483,questPlaceId=100,nonce=3)
   self.assertEqual(fast,self.call(6483,questPlaceId=100,nonce=3))
   self.assertEqual(self.call(6480)['questPlaceInfos'][0]['questStatus'],2)
   self.assertEqual(self.call(6483,questPlaceId=100,nonce=4)['consumedItem'],fast['consumedItem'])
   self.assertEqual(self.db.execute('SELECT speedups FROM recon_sessions').fetchone()[0],1)
   claim=self.call(6482,questPlaceIds=[100,100],nonce=5)
   self.assertEqual(len(claim['questResultList']),1);self.assertTrue(claim['questResultList'][0]['normalRewards'])
   wallet=self.db.execute('SELECT * FROM wallet').fetchall()
   self.assertEqual(claim,self.call(6482,questPlaceIds=[100,100],nonce=5))
   self.assertEqual(self.call(6482,questPlaceIds=[100],nonce=6)['questResultList'],[])
   self.assertEqual(wallet,self.db.execute('SELECT * FROM wallet').fetchall())
   self.assertEqual(self.call(6480)['questPlaceInfos'][0]['questStatus'],0)
 def test_invalid_parties_and_locked_locations_do_not_spend(self):
  before=self.db.execute('SELECT * FROM wallet').fetchall()
  for chars in [(),(1002024,1002024),(1002024,1003024,1005044),(999,)]:
   with self.assertRaises(ValueError):self.dispatch(chars=chars)
  with self.assertRaises(ValueError):self.dispatch(place=103)
  self.assertEqual(before,self.db.execute('SELECT * FROM wallet').fetchall())
  self.dispatch()
  with self.assertRaises(ValueError):self.dispatch(nonce=2)
  with self.assertRaises(ValueError):self.dispatch(nonce=1,chars=(1005044,))
 def test_natural_timer_and_account_isolation(self):
  with patch('reconnaissance.time.time',return_value=1793400000):self.dispatch()
  self.assertEqual(self.call(6480,uid=2)['questPlaceInfos'][0]['questStatus'],0)
  with patch('reconnaissance.time.time',return_value=1793400000+7*3600):
   self.assertEqual(self.call(6480)['questPlaceInfos'][0]['questStatus'],2)
   self.assertTrue(self.call(6482,questPlaceIds=[100],nonce=2)['questResultList'])
 def test_insufficient_currency_has_no_dispatch_or_mission(self):
  self.db.execute('UPDATE wallet SET quantity=0 WHERE item_type=14');self.db.commit()
  with self.assertRaises(ValueError):self.dispatch()
  self.assertEqual(self.db.execute('SELECT count(*) FROM recon_sessions').fetchone()[0],0)
  self.assertEqual(missions.query(self.db,'SELECT sum(value) FROM mission_counters WHERE uid=1 AND counter=10011'),0)

if __name__=='__main__':unittest.main()
