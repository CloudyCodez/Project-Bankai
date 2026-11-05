import json,sqlite3,sys,tempfile,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'AndroidHub/app/src/main/python'))
import hub_profiles,gameplay

class HubProfileTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
 def tearDown(self):self.temp.cleanup()
 def edit(self,action,**args):return json.loads(hub_profiles.edit(self.root,action,json.dumps(args)))
 def test_legacy_saves_preserved_and_modes_isolated(self):
  runtime=self.root/'runtime';runtime.mkdir()
  for name in ('players.sqlite3','players-vanilla.sqlite3'):(runtime/name).write_bytes(name.encode())
  state=json.loads(hub_profiles.state(self.root));self.assertEqual(len(state['profiles']),2)
  self.assertEqual((runtime/'players.sqlite3').read_bytes(),b'players.sqlite3')
  added=self.edit('create',mode='vanilla',name='Story run')
  selected=added['active']['vanilla'];config=hub_profiles.configuration(self.root,selected)
  self.assertEqual(config['mode'],'vanilla');self.assertFalse(config['infiniteCurrency']);self.assertFalse(config['autoMaxBonds'])
  self.assertEqual(added['active']['custom'],'legacy-custom')
  self.assertTrue(config['saveFile'].startswith('profiles/'))
 def test_settings_are_profile_scoped_and_vanilla_cannot_enable_cheats(self):
  hub_profiles.state(self.root)
  self.edit('settings',id='legacy-custom',settings=dict(infiniteCurrency=False,autoMaxBonds=False))
  state=self.edit('create',mode='custom',name='Experiments');ident=state['active']['custom']
  self.assertTrue(hub_profiles.configuration(self.root,ident)['infiniteCurrency'])
  self.assertFalse(hub_profiles.configuration(self.root,'legacy-custom')['infiniteCurrency'])
  with self.assertRaises(ValueError):self.edit('settings',id='legacy-vanilla',settings=dict(infiniteCurrency=True))
  with self.assertRaises(ValueError):self.edit('settings',id=ident,settings=dict(autoLaunch='yes'))
 def test_delete_archives_save_and_preserves_other_profiles(self):
  state=self.edit('create',mode='custom',name='Temporary');ident=state['active']['custom']
  root,data=hub_profiles.load(self.root);profile=hub_profiles.checked(data,ident);path=hub_profiles.path_for(root,profile)
  with closing(sqlite3.connect(path)) as db:db.execute('CREATE TABLE test(value)');db.execute('INSERT INTO test VALUES(42)');db.commit()
  state=self.edit('delete',id=ident)
  self.assertFalse(path.exists());self.assertEqual(state['active']['custom'],'legacy-custom')
  archived=next((self.root/'runtime/deleted-profiles').glob('*.sqlite3'))
  with closing(sqlite3.connect(archived)) as db:self.assertEqual(db.execute('SELECT value FROM test').fetchone()[0],42)
  with self.assertRaises(ValueError):self.edit('delete',id='legacy-custom')
 def test_export_is_consistent_database_and_original_unchanged(self):
  root,data=hub_profiles.load(self.root);path=hub_profiles.path_for(root,data['profiles'][0])
  with closing(sqlite3.connect(path)) as db:db.execute('CREATE TABLE test(value)');db.execute('INSERT INTO test VALUES(12)');db.commit()
  export=hub_profiles.export(self.root,'legacy-custom')
  with closing(sqlite3.connect(export)) as db:self.assertEqual(db.execute('SELECT value FROM test').fetchone()[0],12)
  self.assertTrue(path.exists())
 def test_names_selection_and_path_validation(self):
  state=self.edit('create',mode='custom',name='One');ident=state['active']['custom']
  self.edit('rename',id=ident,name='Two')
  state=self.edit('select',id='legacy-custom');self.assertEqual(state['active']['custom'],'legacy-custom')
  with self.assertRaises(ValueError):self.edit('create',mode='custom',name='two')
  with self.assertRaises(ValueError):self.edit('create',mode='vanilla',name=' ')
  for filename in ('../players.sqlite3','E:/secret.db','profiles/../players.sqlite3'):
   with self.assertRaises(ValueError):hub_profiles.path_for(self.root,dict(file=filename))
 def test_custom_options_change_effective_rules(self):
  with patch('gameplay.CONFIG',self.root/'rules.json'):
   gameplay.CONFIG.write_text(json.dumps(dict(mode='custom',infiniteCurrency=False,renewableMaterials=True,grantUnreleased=False)))
   self.assertTrue(gameplay.custom());self.assertFalse(gameplay.currency());self.assertTrue(gameplay.materials());self.assertFalse(gameplay.option('grantUnreleased'))
   gameplay.CONFIG.write_text(json.dumps(dict(mode='vanilla',infiniteCurrency=True,renewableMaterials=True)))
   self.assertFalse(gameplay.currency());self.assertFalse(gameplay.materials())

if __name__=='__main__':unittest.main()
