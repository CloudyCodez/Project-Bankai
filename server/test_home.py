import json,sqlite3,struct,unittest
import home
from wire import SCHEMA,encode

class HomeSelectionTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.execute('CREATE TABLE settings(uid INTEGER,key TEXT,value TEXT,PRIMARY KEY(uid,key))')
    def tearDown(self):self.db.close()
    def select(self,uid,choice):
        return home.handle(self.db,uid,struct.pack('<Hq',4375,1)+encode(SCHEMA['commands']['4375']['request'],choice),4375)
    def test_existing_dark_ichigo_selection_recovers_without_losing_preferences(self):
        choice=dict(characterTopCharacterId=1020013,battleTopCharacterId=1024044,homeCharacterId=1002054)
        self.select(1,choice)
        effective=home.top_characters(self.db,1)
        self.assertEqual(effective,dict(choice,homeCharacterId=1007024))
        self.assertEqual(json.loads(self.db.execute("SELECT value FROM settings WHERE uid=1 AND key='top_characters'").fetchone()[0]),choice)
        self.assertEqual(home.top_characters(self.db,2),home.DEFAULT_TOPS)
    def test_reselection_cannot_restore_broken_login_and_battle_choice_survives(self):
        for rarity in (1,2,3,4):
            choice=dict(characterTopCharacterId=1002054,battleTopCharacterId=1002054,homeCharacterId=1002050+rarity)
            self.select(1,choice)
            self.assertEqual(home.top_characters(self.db,1),dict(choice,homeCharacterId=1007024))
    def test_other_selections_remain_unchanged(self):
        choice=dict(characterTopCharacterId=1002024,battleTopCharacterId=1024044,homeCharacterId=1002024)
        self.select(1,choice)
        self.assertEqual(home.top_characters(self.db,1),choice)

if __name__=='__main__':unittest.main()
