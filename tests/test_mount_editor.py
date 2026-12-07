"""Shared mount/class ownership and lossless exports; no game data bundled."""
import os,json,unittest
from pathlib import Path
from types import SimpleNamespace
from test_mount_catalog import fixture
from mount_editor import MountTable
from fw_editor import Job,DataError

class MountViewTests(unittest.TestCase):
 def setUp(self):
  binary,_,_=fixture();self.owner=SimpleNamespace(raw=binary.raw,changes={('existing',99):7});self.view=MountTable(self.owner);self.row=self.view.records[1]
 def test_shares_changes_and_preserves_existing_edits(self):
  self.assertEqual(self.owner.changes,{('existing',99):7})
  self.view.set_pairs(self.row,[('SID_A','SID_APlus')])
  self.assertEqual(self.owner.changes[(self.row.pid,0x70)],['SID_A'])
  self.assertEqual(self.owner.changes[(self.row.pid,0x80)],['SID_APlus'])
 def test_empty_pools_are_preserved(self):
  self.view.set_pairs(self.row,[])
  self.assertEqual(self.view.value(self.row,self.view.by_offset[0x70]),[])
 def test_invalid_pairs_do_not_mutate_either_list(self):
  before=dict(self.owner.changes)
  with self.assertRaises(DataError):self.view.set_pairs(self.row,[('SID_A','bad')])
  self.assertEqual(self.owner.changes,before)

@unittest.skipUnless(os.environ.get('FW_GAME_DATA'),'Private game tables not supplied')
class RealMountEditorTests(unittest.TestCase):
 def test_project_export_and_class_creation(self):
  raw=(Path(os.environ['FW_GAME_DATA'])/'Job.bin').read_bytes();doc=Job(raw);mount=doc.mounts;row=mount.by_pid['RID_馬']
  mount.set_pairs(row,[('SID_共なる疾走','SID_共なる疾走＋')])
  doc.create_class('JID_CCK_MountEditor_Test',doc.records[0].pid)
  project=json.loads(json.dumps(doc.project()));restored=Job(raw);restored.load_project(project)
  built=Job(restored.build())
  self.assertIn('JID_CCK_MountEditor_Test',built.by_pid)
  self.assertEqual(built.mounts.value(built.mounts.by_pid[row.pid],built.mounts.by_offset[0x70]),['SID_共なる疾走'])
 def test_buyable_catalog_reads_pending_mount_edits(self):
  from fw_editor import Skill
  from mount_catalog import catalog
  base=Path(os.environ['FW_GAME_DATA']);doc=Job((base/'Job.bin').read_bytes());skills=Skill((base/'Skill.bin').read_bytes())
  names={skills.value(r,skills.by_offset[0x20]):r.pid for r in skills.records}
  names.update({doc.mounts.value(r,doc.mounts.by_offset[0x28]):r.pid for r in doc.mounts.records})
  row=doc.mounts.by_pid['RID_馬'];doc.mounts.set_pairs(row,[('SID_共なる疾走','SID_共なる疾走＋')])
  offers=[o for o in catalog(doc,skills,names) if o.rid==row.pid]
  self.assertEqual(len(offers),1)
  self.assertEqual((offers[0].skill,offers[0].upgrade),('SID_共なる疾走','SID_共なる疾走＋'))
