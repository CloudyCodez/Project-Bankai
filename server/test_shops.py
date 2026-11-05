import unittest,sqlite3,struct,json
from unittest.mock import patch
import shops,gameplay
from progression import table
from wire import SCHEMA,encode,decode
class ShopTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.db.execute('CREATE TABLE wallet(uid INTEGER,item_type INTEGER,item_id INTEGER,quantity INTEGER,PRIMARY KEY(uid,item_type,item_id))');self.mode=patch('gameplay.custom',return_value=True);self.mode.start()
 def tearDown(self):self.mode.stop();self.db.close()
 def request(self,c,**req):
  raw=shops.handle(self.db,1,c,struct.pack('<Hq',c,1)+encode(SCHEMA['commands'][str(c)]['request'],req));out={};offset=0
  for f in SCHEMA['types'][SCHEMA['commands'][str(c)]['response']][1:]:out[f['name']],offset=decode(f['type'],raw,offset)
  self.assertEqual(offset,len(raw));return out
 def buy(self,nonce=1,transaction='one'):
  return self.request(5383,purchaseData='',signature='',receipt=[],transactionId=transaction,originalTransactionId='',currencyCode='USD',price='0',platformCode=2,romType=1,receiptType=0,restore=0,nonce=nonce)
 def test_catalog_purchase_bonus_history_and_idempotency(self):
  catalog=self.request(5381,page=1,platformCode=2,romType=1);self.assertTrue(catalog['shopItemList']);self.assertGreaterEqual(catalog['totalPage'],1)
  self.request(5382,currencyCode='USD',shopItemId=10001,platformCode=2,romType=1)
  first=self.buy();wallet=self.db.execute('SELECT * FROM wallet').fetchall();self.assertEqual(first,self.buy());self.assertEqual(first,self.buy(2));self.assertEqual(wallet,self.db.execute('SELECT * FROM wallet').fetchall());self.assertTrue(first['bonusItemList']);self.assertEqual(len(self.request(5385,page=1)['purchaseHistory']['purchaseLogList']),1)
 def test_limits_vanilla_and_bad_requests_do_not_grant(self):
  self.request(5382,currencyCode='USD',shopItemId=7,platformCode=2,romType=1);self.buy()
  with self.assertRaises(ValueError):self.request(5382,currencyCode='USD',shopItemId=7,platformCode=2,romType=1)
  with patch('gameplay.custom',return_value=False):
   with self.assertRaises(ValueError):self.request(5382,currencyCode='USD',shopItemId=1,platformCode=2,romType=1)
  with self.assertRaises(ValueError):self.request(5381,page=0,platformCode=2,romType=1)
 def test_vip_reward_claim_once(self):
  self.request(5382,currencyCode='USD',shopItemId=40000,platformCode=2,romType=1);self.buy()
  self.assertIn(40000,self.request(5387)['vipIdList']);self.assertEqual(self.request(5388,vipId=40000)['vipStatus'],1)
  first=self.request(5389,vipId=40000,nonce=10);self.assertTrue(first['vipRewardItemList']);self.assertEqual(first,self.request(5389,vipId=40000,nonce=10))
  with self.assertRaises(ValueError):self.request(5389,vipId=40000,nonce=11)

 def test_all_catalog_pages_fit_native_packet_limit(self):
  for command in (5381,5386):
   first=self.request(command,**dict(page=1,**(dict(platformCode=2,romType=1) if command==5381 else {})))
   for page in range(1,first['totalPage']+1):
    req=dict(page=page,**(dict(platformCode=2,romType=1) if command==5381 else {}))
    raw=shops.handle(self.db,1,command,struct.pack('<Hq',command,1)+encode(SCHEMA['commands'][str(command)]['request'],req))
    self.assertLess(len(raw)+40,5000)
