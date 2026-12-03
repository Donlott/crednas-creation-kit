"""Lossless MSBT editing, protected controls and shared project/export integration."""
from copy import deepcopy
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from fw_editor import DataError,Person,Skill,suite_project,load_suite_project,export_suite,messages,decompress
from script_data import compress,load_with_scripts
from text_data import MessageBank,MessageDocument,discover,valid_source,edited_names,references
from message_append import append_messages
from fixture import person_fixture
from test_buyable_mounts import message_fixture
from test_skill_creation import fixture as skill_fixture,bank as skill_bank


def fixture(utf16=False,alias=False):
    encoding='utf-16le' if utf16 else 'utf8';unit=2 if utf16 else 1
    control=lambda code:code.to_bytes(unit,'little')
    start=control(14)+struct.pack('<HHH',7,3,6)+b'\0\xff\x99\x80\x12\0'
    end=control(15)+struct.pack('<HH',7,3)
    a='Hello '.encode(encoding)+start+'world'.encode(encoding)+end+'!\n日本語'.encode(encoding)+b'\0'*unit+b'\xab'*2
    b='Second message'.encode(encoding)+b'\0'*unit
    count=3 if alias else 2;first=4+count*4
    offsets=[first,first,first+len(a)] if alias else [first,first+len(a)]
    text=struct.pack('<I',count)+struct.pack(f'<{count}I',*offsets)+a+b
    names=[('MID_Test',0),('MID_Alias',0),('MID_Second',count-1)]
    lbl=bytearray(struct.pack('<III',1,len(names),12))
    for key,index in names:
        raw=key.encode();lbl+=bytes([len(raw)])+raw+struct.pack('<I',index)
    parts=[(b'LBL1',bytes(lbl)),(b'ATR1',b'Own opaque attributes\0\xff'),(b'TXT2',text),(b'XTRA',b'Unknown metadata must survive!')]
    result=bytearray(32);result[:10]=b'MsgStdBn\xff\xfe';result[12]=int(utf16);result[13]=3
    struct.pack_into('<H',result,14,len(parts))
    for key,value in parts:
        result+=key+struct.pack('<I',len(value))+b'\x11'*8+value;result+=b'\xab'*(-len(result)%16)
    struct.pack_into('<I',result,18,len(result));return bytes(result)


class MessageBankTests(unittest.TestCase):
    def test_utf8_utf16_controls_aliases_unknown_sections_and_all_unedited_bytes(self):
        for utf16 in (False,True):
            b=MessageBank(fixture(utf16));self.assertEqual(b.build({}),b.source)
            self.assertEqual(b.labels['MID_Test'],b.labels['MID_Alias'])
            self.assertEqual(b.texts[0],'Hello ⟦C0000⟧world⟦C0001⟧!\n日本語')
            self.assertEqual(b.plains[0],'Hello world!\n日本語');self.assertEqual(len(b.controls[0]),2)
            value=b.texts[0].replace('world','dear friends — テスト')
            result=MessageBank(b.build({0:value}))
            self.assertEqual(result.texts[0],value);self.assertEqual(result.chunks[1],b.chunks[1])
            self.assertEqual(result.controls[0],b.controls[0]);self.assertEqual(result.tails[0],b.tails[0])
            self.assertEqual({k:v for k,v in result.parts.items() if k!=b'TXT2'},{k:v for k,v in b.parts.items() if k!=b'TXT2'})
            self.assertEqual(result.labels,b.labels)

    def test_shared_offsets_can_be_edited_independently(self):
        b=MessageBank(fixture(alias=True));self.assertEqual(b.offsets[0],b.offsets[1])
        result=MessageBank(b.build({1:b.texts[1].replace('world','friends')}))
        self.assertEqual(result.chunks[0],b.chunks[0]);self.assertNotEqual(result.texts[1],b.texts[1])
        self.assertEqual(result.chunks[2],b.chunks[2]);self.assertEqual(result.count,b.count)

    def test_protected_controls_cannot_be_deleted_duplicated_or_reordered(self):
        b=MessageBank(fixture());text=b.texts[0]
        for value in [text.replace('⟦C0000⟧',''),text+'⟦C0000⟧',text.replace('C0000','C9999'),
                      text.replace('C0000','TEMP').replace('C0001','C0000').replace('TEMP','C0001'),text+'\0',text+'\x0e']:
            with self.subTest(value=value),self.assertRaises(DataError):b.build({0:value})
        with self.assertRaises(DataError):b.build({-1:'bad'})
        with self.assertRaises(DataError):b.build({99:'bad'})
        with self.assertRaises(DataError):b.build({True:'bad'})
        self.assertEqual(MessageBank(b.build({1:''})).texts[1],'')

    def test_compressed_sources_and_nonmonotonic_offsets(self):
        raw=compress(fixture());b=MessageBank(raw);self.assertEqual(b.build({}),raw)
        changed=b.build({1:'Changed'});self.assertFalse(changed.startswith(b'MsgStdBn'))
        self.assertEqual(MessageBank(changed).texts[1],'Changed')
        raw=bytearray(fixture());at=raw.index(b'TXT2')+16
        x,y=struct.unpack_from('<II',raw,at+4);struct.pack_into('<II',raw,at+4,y,x)
        b=MessageBank(bytes(raw));result=MessageBank(b.build({0:'New first'}))
        self.assertEqual(result.chunks[1],b.chunks[1])

    def test_malformed_headers_offsets_labels_and_controls_rejected(self):
        raw=fixture();bad_offset=bytearray(raw);at=raw.index(b'TXT2')+16;struct.pack_into('<I',bad_offset,at+4,2)
        bad_control=bytearray(raw);control=raw.index(b'\x0e\x07\0\x03\0');struct.pack_into('<H',bad_control,control+5,65535)
        bad_label=bytearray(raw);at=raw.index(b'LBL1')+16;struct.pack_into('<I',bad_label,at+8,65535)
        for value in [b'',raw[:-1],raw+b'x',raw[:8]+b'\xfe\xff'+raw[10:],bytes(bad_offset),bytes(bad_control),bytes(bad_label)]:
            with self.assertRaises(DataError):MessageBank(value)


class MessageProjectTests(unittest.TestCase):
    def doc(self,source_path=None):return MessageDocument(compress(fixture()),'Msg/USen/Test.msbt.zst',source_path)

    def test_project_roundtrip_and_transactional_validation(self):
        d=self.doc();d.set_text(1,'Changed\ntext');p=json.loads(json.dumps(d.project()));copy=self.doc();copy.load_project(p)
        self.assertEqual(copy.build(),d.build());before=copy.project()
        for case in ('sha','source','index','tokens','duplicate','type'):
            bad=deepcopy(p)
            if case=='sha':bad['source_sha256']='bad'
            elif case=='source':bad['source_file']='Msg/USen/Other.msbt.zst'
            elif case=='index':bad['changes'][0]['index']=-1
            elif case=='tokens':bad['changes']=[{'index':0,'text':'Deleted controls'}]
            elif case=='duplicate':bad['changes']*=2
            else:bad['changes'][0]['index']=True
            with self.assertRaises(DataError):copy.load_project(bad)
            self.assertEqual(copy.project(),before)
        copy.clear_edits();self.assertEqual(copy.build(),copy.raw)

    def test_discovery_game_root_language_folder_file_prefer_compressed_and_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'romfs/Msg/USen/Test.msbt.zst';source.parent.mkdir(parents=True)
            source.write_bytes(compress(fixture()));source.with_suffix('').write_bytes(fixture())
            japanese=root/'romfs/Msg/JPja/Test.msbt';japanese.parent.mkdir();japanese.write_bytes(fixture(True))
            for path in (root,root/'romfs/Msg',source.parent,source):
                results=discover(path);self.assertIn((source.resolve(),'Msg/USen/Test.msbt.zst'),results)
                self.assertNotIn((source.with_suffix('').resolve(),'Msg/USen/Test.msbt.zst'),results)
            self.assertIn((japanese.resolve(),'Msg/JPja/Test.msbt.zst'),discover(root))
        for filename in ['Msg/USen/../secret.msbt.zst','Msg/USen//a.msbt.zst','Msg\\USen\\x.msbt.zst','/Msg/USen/x.msbt.zst','Msg/USen/C:x.msbt.zst','Msg/bad/x.msbt.zst','Msg/USen/bad\0.msbt.zst','Msg/USen/bad\n.msbt.zst']:
            self.assertFalse(valid_source(filename))
            with self.assertRaises(DataError):MessageDocument(fixture(),filename)

    def test_lazy_project_sources_and_late_failure_preserve_membership_and_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);base=root/'GameData';base.mkdir();source=root/'Msg/USen/Test.msbt.zst';source.parent.mkdir(parents=True)
            d=self.doc(source);source.write_bytes(d.raw);d.set_text(1,'Changed');person=Person(person_fixture())
            docs={'Characters':person,'Text':d};project=suite_project(docs)
            loaded={'Characters':Person(person.raw)};sources={};load_with_scripts(loaded,sources,base,project)
            self.assertEqual(suite_project(loaded),project);before=suite_project(loaded)
            bad=deepcopy(project);bad['documents']['Person.bin']['source_sha256']='bad'
            with self.assertRaises(DataError):load_with_scripts(loaded,sources,base,bad)
            self.assertEqual(suite_project(loaded),before)
            alone={};load_with_scripts(alone,{},base,d.project());self.assertEqual(next(iter(alone.values())).changes,d.changes)
            bad=deepcopy(d.project());bad['source_file']='Msg/USen/../../secret.msbt.zst'
            with self.assertRaises(DataError):load_with_scripts({}, {},base,bad)
            bad=deepcopy(d.project());bad['source_path']=str(root/'different.msbt.zst')
            # Hide the discoverable canonical source so the remembered-path check is exercised.
            source.rename(source.with_suffix('.hidden'))
            with self.assertRaises(DataError):load_with_scripts({}, {},base,bad)

    def test_live_names_references_and_language_separation(self):
        d=self.doc();d.set_text(1,'Readable English');self.assertEqual(edited_names({'Text':d}),{'MID_Second':'Readable English'})
        jp=MessageDocument(fixture(True),'Msg/JPja/Test.msbt.zst');jp.set_text(1,'日本語')
        self.assertEqual(edited_names({'Text':d,'Japanese':jp}),{'MID_Second':'Readable English'})
        person=Person(person_fixture());person.set(person.records[0],person.by_offset[0x20],'MID_Second')
        uses=references({'Characters':person,'Text':d},'MID_Second');self.assertEqual(len(uses),1)
        self.assertEqual(uses[0][2],person.records[0].pid);self.assertFalse(references({'Characters':person},'MID_Secon'))

    def test_remembered_matching_source_takes_precedence_over_a_different_bank_near_gamedata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);base=root/'GameData';base.mkdir()
            native=root/'Msg/USen/Test.msbt.zst';native.parent.mkdir(parents=True);native.write_bytes(compress(fixture()))
            alternate=root/'alternate/Test.msbt.zst';alternate.parent.mkdir();alternate.write_bytes(compress(MessageBank(fixture()).build({1:'Other source'})))
            d=MessageDocument(alternate.read_bytes(),'Msg/USen/Test.msbt.zst',alternate);d.set_text(1,'An edit')
            docs={};load_with_scripts(docs,{},base,d.project())
            copy=next(iter(docs.values()));self.assertEqual(copy.source_path,alternate.resolve());self.assertEqual(copy.changes,d.changes)


class MessageExportTests(unittest.TestCase):
    def test_export_only_edited_banks_no_backups_reset_cleanup_and_source_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'original/romfs/Msg/USen/Test.msbt.zst';source.parent.mkdir(parents=True)
            d=MessageDocument(compress(fixture()),'Msg/USen/Test.msbt.zst',source);source.write_bytes(d.raw)
            docs={'Text':d};sources={'Text':source};out=root/'mod'
            export_suite(docs,sources,out);self.assertFalse((out/'romfs/Msg').exists())
            d.set_text(1,'Edited');export_suite(docs,sources,out)
            target=out/'romfs'/d.filename;self.assertEqual(MessageBank(target.read_bytes()).texts[1],'Edited')
            self.assertEqual(source.read_bytes(),d.raw);self.assertFalse(list(out.rglob('*.backup-*')))
            original=target.read_bytes();target.write_bytes(b'External edit')
            with self.assertRaisesRegex(DataError,'edited outside'):export_suite(docs,sources,out)
            self.assertEqual(target.read_bytes(),b'External edit')
            target.write_bytes(original);d.clear_edits();export_suite(docs,sources,out);self.assertFalse(target.exists())
            d.set_text(1,'Edited')
            with self.assertRaises(DataError):export_suite(docs,sources,root/'original')
            unowned=root/'unowned/romfs'/d.filename;unowned.parent.mkdir(parents=True);unowned.write_bytes(b'Other mod')
            with self.assertRaises(DataError):export_suite(docs,sources,root/'unowned')
            self.assertEqual(unowned.read_bytes(),b'Other mod')

    def test_invalid_export_manifest_message_path_and_outside_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);d=MessageDocument(fixture(),'Msg/USen/Test.msbt.zst');d.set_text(1,'Edited')
            out=root/'mod';out.mkdir();project=suite_project({'Text':d});project['message_outputs']={'romfs/Msg/USen/../../unsafe.msbt.zst':'0'*64}
            (out/'suite-edits.json').write_text(json.dumps(project))
            with self.assertRaises(DataError):export_suite({'Text':d},{},out)
            (out/'suite-edits.json').unlink();outside=root/'outside';outside.mkdir();(out/'romfs').symlink_to(outside,target_is_directory=True)
            with self.assertRaises(DataError):export_suite({'Text':d},{},out)
            self.assertFalse(list(outside.rglob('*.zst')))

    def test_generated_append_and_existing_text_edit_are_merged(self):
        original=message_fixture();d=MessageDocument(original,'Msg/USen/Item.msbt.zst');d.set_text(0,'Edited old item name')
        generated=append_messages(original,[('NEW','New item name','MIID_Materials')])
        result=MessageBank(d.apply_to_generated(generated));self.assertEqual(result.texts[0],'Edited old item name')
        self.assertEqual(result.texts[result.labels['NEW']],'New item name')
        changed=MessageBank(original).build({0:'Different original'})
        with self.assertRaises(DataError):d.apply_to_generated(changed)

    def test_skill_variants_and_text_editor_export_together_and_ownership_can_transition(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);english=root/'USen';english.mkdir();source=english/'Skill.msbt';source.write_bytes(skill_bank())
            skill=skill_fixture();row=skill.create_variant('SID_Variant',skill.records[0].pid,name='New skill',description='New description')
            text=MessageDocument(source.read_bytes(),'Msg/USen/Skill.msbt.zst',source)
            i=text.bank.labels['MSID_SYNTHETIC_0'];text.set_text(i,'Edited original name')
            docs={'Skills':skill,'Text':text};out=root/'mod';export_suite(docs,{'Text':source},out,english)
            target=out/'romfs/Msg/USen/Skill.msbt.zst';decoded=messages(target.read_bytes())
            self.assertEqual(decoded['MSID_SYNTHETIC_0'],'Edited original name')
            self.assertEqual(decoded[skill.text_keys(row.pid)[0]],'New skill')
            manifest=json.loads((out/'suite-edits.json').read_text());self.assertIn('message_outputs',manifest)
            text.reset(i);export_suite(docs,{'Text':source},out,english)
            manifest=json.loads((out/'suite-edits.json').read_text());self.assertIn('generated_outputs',manifest);self.assertNotIn('message_outputs',manifest)
            text.set_text(i,'Another original edit');export_suite(docs,{'Text':source},out,english)
            skill.remove_skill(row.pid);export_suite(docs,{'Text':source},out,english)
            self.assertEqual(messages(target.read_bytes())['MSID_SYNTHETIC_0'],'Another original edit')
            self.assertNotIn(skill.text_keys(row.pid)[0],messages(target.read_bytes()))
            text.reset(i);export_suite(docs,{'Text':source},out,english);self.assertFalse(target.exists())


MESSAGES=Path(os.environ.get('FW_MESSAGES','/nonexistent/messages'))
@unittest.skipUnless((MESSAGES/'Skill.msbt.zst').is_file(),'Set FW_MESSAGES for real MSBT preservation checks.')
class RealTextTests(unittest.TestCase):
    def test_dialogue_supports_names_items_and_skills_preserve_controls_and_all_metadata(self):
        for stem in ('Skill','Item','Person','SE_Kai_Dit_BA','1_KAI_c06'):
            source=MESSAGES/(stem+'.msbt.zst');b=MessageBank(source.read_bytes());self.assertEqual(b.build({}),source.read_bytes())
            changed={i:t.replace('a','A',1)+'\nTest' for i,t in enumerate(b.texts) if i%7==0}
            result=MessageBank(b.build(changed));self.assertEqual(result.labels,b.labels)
            for i in range(b.count):
                self.assertEqual(result.texts[i],changed.get(i,b.texts[i]))
                self.assertEqual(result.controls[i],b.controls[i])
                if i not in changed:self.assertEqual(result.chunks[i],b.chunks[i])
            self.assertEqual({k:v for k,v in result.parts.items() if k!=b'TXT2'},{k:v for k,v in b.parts.items() if k!=b'TXT2'})
