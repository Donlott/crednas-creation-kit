"""Append-only skill variants, private messages and transactional project/export checks."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace

from fw_editor import (Skill,SkillP0,SkillP1,DataError,messages,suite_project,
                       load_suite_project,export_suite,validate_new_skill_ids)
from fixture import skill_fixture
from test_item_creation import check_preservation
from test_buyable_mounts import message_fixture
from message_append import append_messages
from skill_messages import BANK_OUTPUT,build_outputs,custom_names
from item_index import reference_ids
from skill_index import SkillIndex


def fixture(cls=Skill):
    d=cls(skill_fixture(variants=True));r=d.records[0]
    for off,value in [(0x20,'MSID_SYNTHETIC_0'),(0x30,'MSID_HELP_0'),(0x38,['90']),
                      (0x68,10),(0x75,2),(0xfa,25),(0x100,[90]),
                      (0x88,[['SID_斧']]),(0x98,[['SID_個人スキル無効'],['SID_OTHER_BLOCKER']]),(0x152,10)]:
        d.set(r,d.by_offset[off],value)
    return cls(d.build())


def bank():
    return append_messages(message_fixture(),[
        ('MSID_SYNTHETIC_0','Test guardian','MIID_Materials'),
        ('MSID_HELP_0','Receive {0} percent damage.','MIID_H_Materials')])


def values(d,r):return {f.offset:d.value(r,f) for f in d.fields}


class SkillCreationTests(unittest.TestCase):
    def test_clone_current_values_preserves_original_indexes_arrays_and_float(self):
        d=fixture();r=d.records[0];d.set(r,d.by_offset[0x15c],0.75)
        expected=values(d,r);copy=d.create_skill('SID_Custom',r.pid)
        self.assertEqual(values(d,copy),expected)
        nested=d.value(copy,d.by_offset[0x98]);nested[0].append('SID_OUTSIDE')
        self.assertNotEqual(d.value(copy,d.by_offset[0x98]),nested)
        d.set(copy,d.by_offset[0x100],[80]);self.assertEqual(d.value(r,d.by_offset[0x100]),[90])
        result=Skill(d.build());self.assertEqual(result.by_pid[r.pid].index,r.index)
        self.assertEqual(values(result,result.by_pid[copy.pid]),values(d,copy))
        self.assertEqual(values(result,result.by_pid[r.pid]),values(d,r))

    def test_unchanged_original_bytes_labels_headers_and_nested_lists_preserved(self):
        for cls in (Skill,SkillP0,SkillP1):
            d=fixture(cls);original={r.pid:values(d,r) for r in d.records}
            d.create_skill('SID_Clone',d.records[0].pid);d.create_skill('SID_Blank')
            result=cls(d.build());check_preservation(self,d,result)
            self.assertEqual({sid:values(result,result.by_pid[sid]) for sid in original},original)

    def test_guardian_plus_and_sword_variant_do_not_change_source(self):
        d=fixture();source=d.records[0];original=values(d,source)
        row=d.create_variant('SID_GuardianPlus',source.pid,plus=True,equippable=True,damage_percent=80)
        v=lambda off:d.value(row,d.by_offset[off])
        self.assertEqual((v(0x68),v(0x6c),v(0x6f),v(0x28)),(1,2,130,'MID_Plus'))
        self.assertEqual(v(0x100),[80]);self.assertEqual(v(0x38),['80'])
        self.assertEqual(v(0x98),[['SID_OTHER_BLOCKER']]);self.assertEqual(v(0x2b8),'')
        self.assertEqual(v(0x370),'IconSkill_Others')
        blade=d.create_variant('SID_BladeMan',source.pid,weapon='Sword',hit=20,
                               name='Blade Man',description='Grants Hit+20 when using a sword.')
        self.assertEqual(d.value(blade,d.by_offset[0x88]),[['SID_剣']])
        self.assertEqual(d.value(blade,d.by_offset[0x152]),20)
        self.assertEqual(values(d,source),original)
        self.assertEqual(custom_names({'Skills':d})[d.text_keys(blade.pid)[0]],'Blade Man')

    def test_invalid_variants_rollback_and_old_project_clears_all_additions(self):
        d=fixture();old=d.project();d.create_variant('SID_Kept',d.records[0].pid,name='Keep')
        before=d.project()
        for kwargs in [dict(damage_percent=-1),dict(damage_percent=101),dict(damage_percent=True),
                       dict(hit=32768),dict(weapon='Invalid'),dict(name='Bad\0name'),dict(plus='yes')]:
            with self.subTest(kwargs=kwargs),self.assertRaises(DataError):d.create_variant('SID_Bad',d.records[0].pid,**kwargs)
            self.assertEqual(d.project(),before)
        for key in ('SID_','SID_Bad space','SID_Bad::0',d.records[0].pid,'PID_WRONG'):
            with self.assertRaises(DataError):d.create_skill(key)
            self.assertEqual(d.project(),before)
        d.load_project(old);self.assertFalse(d.modified);self.assertEqual(d.build(),d.raw)

    def test_json_roundtrip_private_names_descriptions_copy_independence_and_reset(self):
        d=fixture();row=d.create_variant('SID_Custom',d.records[0].pid,damage_percent=80,
                                      name='Guardian’s Duty+',description='Receive 80% of damage.\nEquippable.')
        other=d.create_skill('SID_Copy',row.pid)
        self.assertNotEqual(d.value(row,d.by_offset[0x20]),d.value(other,d.by_offset[0x20]))
        d.set_skill_text(other.pid,'Other','Different description')
        project=json.loads(json.dumps(d.project()));copy=Skill(d.raw);copy.load_project(project)
        self.assertEqual(copy.project(),project);self.assertEqual(copy.build(),d.build())
        before=deepcopy(project)
        for mode in ('filename','hash','fields','metadata','control','format'):
            bad=deepcopy(project)
            if mode=='filename':bad['source_file']='Skill_P0.bin'
            elif mode=='hash':bad['source_sha256']='bad'
            elif mode=='fields':del bad['new_skills'][0]['values']['32']
            elif mode=='metadata':bad['skill_texts'][row.pid]['unknown']='bad'
            elif mode=='control':bad['skill_texts'][row.pid]['name']='bad\nname'
            else:bad['format']='fw-skill-edits-v1'
            with self.subTest(mode=mode),self.assertRaises(DataError):copy.load_project(bad)
            self.assertEqual(copy.project(),before)
        d.reset_skill(row.pid);self.assertNotIn(row.pid,d.skill_texts)
        self.assertEqual(d.value(row,d.by_offset[0x20]),d.new_skills[row.pid][0x20])
        d.set_skill_text(other.pid,None,None);self.assertNotIn(other.pid,d.skill_texts)
        self.assertEqual(d.value(other,d.by_offset[0x20]),'MSID_SYNTHETIC_0')

    def test_reset_copy_of_private_variant_has_no_dangling_generated_message_ids(self):
        d=fixture();first=d.create_variant('SID_First',d.records[0].pid,name='First',description='First help')
        copy=d.create_skill('SID_Copy',first.pid)
        d.remove_skill(first.pid);d.reset_skill(copy.pid)
        self.assertEqual(d.value(copy,d.by_offset[0x20]),'MSID_SYNTHETIC_0')
        self.assertEqual(d.value(copy,d.by_offset[0x30]),'MSID_HELP_0')
        self.assertEqual(build_outputs({'Skills':d},{}),({},None))

    def test_cross_file_collisions_block_export_and_project_load_transactionally(self):
        a=fixture();b=fixture(SkillP0);a.create_skill('SID_New',a.records[0].pid)
        docs={'Skills':a,'Side':b};old=suite_project(docs)
        b.create_skill('SID_New',b.records[0].pid)
        with self.assertRaises(DataError):validate_new_skill_ids(docs)
        with tempfile.TemporaryDirectory() as temp:
            target=Path(temp)/'mod'
            with self.assertRaises(DataError):export_suite(docs,{},target)
            self.assertFalse(target.exists())
        bad=suite_project(docs);b.remove_skill('SID_New')
        with self.assertRaises(DataError):load_suite_project(docs,bad)
        self.assertEqual(suite_project(docs),old)

    def test_live_picker_references_deletion_and_primary_identity(self):
        d=fixture();new=d.create_skill('SID_New',d.records[0].pid)
        app=SimpleNamespace(catalog={},documents={'Skills':d})
        self.assertIn(new.pid,reference_ids(app,'SID_'))
        d.set(d.records[0],d.by_offset[0x1f0],[new.pid])
        self.assertTrue(SkillIndex().uses(new.pid,app.documents))
        with self.assertRaises(DataError):d.remove_skill(new.pid)
        d.set(d.records[0],d.by_offset[0x1f0],[])
        d.set(d.records[0],d.by_offset[0x88],[['!'+new.pid]])
        with self.assertRaises(DataError):d.remove_skill(new.pid)
        d.set(d.records[0],d.by_offset[0x88],[])
        d.set(d.records[0],d.by_offset[0x1f0],[]);d.remove_skill(new.pid)
        self.assertNotIn(new.pid,reference_ids(app,'SID_'))
        with self.assertRaises(DataError):d.remove_skill(d.records[0].pid)


class SkillMessageExportTests(unittest.TestCase):
    def setUp(self):
        self.doc=fixture();self.row=self.doc.create_variant('SID_New',self.doc.records[0].pid,
            name='Custom skill',description='Own description\nSecond line.')
        self.docs={'Skills':self.doc}

    def test_original_messages_unchanged_new_private_keys_and_original_file_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);english=root/'Msg/USen';english.mkdir(parents=True)
            source=english/'Skill.msbt';source.write_bytes(bank())
            source_table=root/'GameData/Skill.bin';source_table.parent.mkdir();source_table.write_bytes(self.doc.raw)
            outputs,found=build_outputs(self.docs,{'Skills':source_table})
            self.assertEqual(found,source.resolve())
            decoded=messages(outputs[BANK_OUTPUT]);before=messages(bank())
            self.assertEqual({k:decoded[k] for k in before},before)
            name,help_=self.doc.text_keys(self.row.pid)
            self.assertEqual(decoded[name],'Custom skill');self.assertEqual(decoded[help_],'Own description\nSecond line.')
            export_suite(self.docs,{'Skills':source_table},root/'mod',english)
            result=Skill((root/'mod/romfs/GameData/Skill.bin').read_bytes())
            self.assertEqual(result.value(result.by_pid[self.row.pid],result.by_offset[0x20]),name)
            self.assertEqual(source.read_bytes(),bank());self.assertEqual(source_table.read_bytes(),self.doc.raw)
            self.assertFalse(list(root.rglob('*.backup-*')))

    def test_missing_bank_detached_key_and_unowned_outputs_fail_before_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);out=root/'mod'
            with self.assertRaisesRegex(DataError,'original English'):export_suite(self.docs,{},out)
            self.assertFalse(out.exists())
            english=root/'USen';english.mkdir();(english/'Skill.msbt').write_bytes(bank())
            self.doc.set(self.row,self.doc.by_offset[0x20],'DIFFERENT')
            with self.assertRaisesRegex(DataError,'reference changed'):export_suite(self.docs,{},out,english)
            self.assertFalse(out.exists())
            self.doc.set_skill_text(self.row.pid,'Custom','Help')
            target=out/BANK_OUTPUT;target.parent.mkdir(parents=True);target.write_bytes(b'Not ours')
            with self.assertRaisesRegex(DataError,'not owned'):export_suite(self.docs,{},out,english)
            self.assertEqual(target.read_bytes(),b'Not ours');self.assertFalse((out/'romfs/GameData').exists())

    def test_export_ownership_update_cleanup_and_external_changes_protected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);english=root/'USen';english.mkdir();(english/'Skill.msbt').write_bytes(bank());out=root/'mod'
            export_suite(self.docs,{},out,english);target=out/BANK_OUTPUT
            self.doc.set_skill_text(self.row.pid,'Updated','New help')
            export_suite(self.docs,{},out,english)
            self.assertEqual(messages(target.read_bytes())[self.doc.text_keys(self.row.pid)[0]],'Updated')
            valid=target.read_bytes();target.write_bytes(b'Changed outside editor')
            with self.assertRaisesRegex(DataError,'edited outside'):export_suite(self.docs,{},out,english)
            self.assertEqual(target.read_bytes(),b'Changed outside editor')
            target.write_bytes(valid);self.doc.remove_skill(self.row.pid);export_suite(self.docs,{},out,english)
            self.assertFalse(target.exists());self.assertNotIn('generated_outputs',json.loads((out/'suite-edits.json').read_text()))


DATA=Path(os.environ.get('FW_GAME_DATA','/nonexistent/fw-game-data'))
MESSAGES=Path(os.environ.get('FW_MESSAGES','/nonexistent/fw-messages'))
@unittest.skipUnless((DATA/'Skill.bin').is_file() and (MESSAGES/'Skill.msbt.zst').is_file(),'Set FW_GAME_DATA and FW_MESSAGES for real skill-variant regression.')
class RealSkillVariantTests(unittest.TestCase):
    def test_real_examples_all_original_values_and_private_messages_survive(self):
        d=Skill((DATA/'Skill.bin').read_bytes());before={r.pid:values(d,r) for r in d.records}
        plus=d.create_variant('SID_CCK_GuardianDutyPlus','SID_守護騎士の務め',plus=True,equippable=True,damage_percent=80,
                              name='Guardian’s Duty+',description='Reduces damage taken to 80%.')
        blade=d.create_variant('SID_CCK_BladeMan','SID_斧包丁',equippable=True,weapon='Sword',hit=10,
                               name='Blade Man',description='Grants Hit+10 when using a sword.')
        result=Skill(d.build());self.assertEqual({sid:values(result,result.by_pid[sid]) for sid in before},before)
        check_preservation(self,d,result)
        self.assertEqual(result.value(result.by_pid[plus.pid],result.by_offset[0x100]),[80])
        self.assertEqual(result.value(result.by_pid[blade.pid],result.by_offset[0x88]),[['SID_剣']])
        outputs,_=build_outputs({'Skills':d},{},MESSAGES);old=messages((MESSAGES/'Skill.msbt.zst').read_bytes());new=messages(outputs[BANK_OUTPUT])
        self.assertEqual({k:new[k] for k in old},old);self.assertEqual(len(new),len(old)+4)
