"""Dialogue speaker/command edits, preservation and shared project/export flows."""
from copy import deepcopy
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest

from dialogue_data import FIELD_NAMES, ENUM_FIELDS, commands, enum_choices, replace_command, scene_key, speaker
from fw_editor import DataError, export_suite, suite_project
from message_append import append_messages
from script_data import compress, load_with_scripts
from text_data import MessageBank, MessageDocument


def dialogue_fixture(utf16=False, full=False):
    encoding='utf-16le' if utf16 else 'utf8';unit=2 if utf16 else 1
    labels=('MID_TEST_m01','MID_TEST_m01_001','MID_TEST_m01_002','MID_OTHER_m01_001')
    texts=('<EDH>','First line.','Second line.','A different scene.')
    lbl=bytearray(struct.pack('<III',1,len(labels),12))
    for i,name in enumerate(labels):
        value=name.encode();lbl+=bytes([len(value)])+value+struct.pack('<I',i)
    present=set(range(41)) if full else set(range(22))|{36}
    offsets=[];stride=0
    for i in range(41):
        offsets.append(stride if i in present else 0xffffffff)
        if i in present:stride+=1 if i in ENUM_FIELDS else 4
    rows=[{}, {'PID':'ActorA','Expression':'通常','Event':'// setup\r\nキャラモーション再生(PID_ActorA, 通常, Idle, 1)\r\n*\r\nFutureCommand(unknown, 42)',
               'Sound':'Play(TEST_CUE, 0)\r\n*Stop(TEST_CUE, 250)'}, {'PID':'ActorB','MPID':'TestName'},{}]
    attr=bytearray(struct.pack('<II',4,stride)+b'\0'*(4*stride))
    for i,row in enumerate(rows):
        for field in present:
            name=FIELD_NAMES[field];at=8+i*stride+offsets[field]
            if field in ENUM_FIELDS:attr[at]=0
            else:
                struct.pack_into('<I',attr,at,len(attr));attr.extend(row.get(name,'').encode(encoding)+b'\0'*unit)
    txt=bytearray(struct.pack('<I',4)+b'\0'*16)
    for i,value in enumerate(texts):
        struct.pack_into('<I',txt,4+i*4,len(txt));txt.extend(value.encode(encoding)+b'\0'*unit)
    parts=[(b'LBL1',bytes(lbl)),(b'ATO1',struct.pack('<41I',*offsets)),(b'ATR1',bytes(attr)),
           (b'TSY1',b'\x11'*16),(b'TXT2',bytes(txt)),(b'AOCM',b'\4\0abcd'),(b'UNKN',b'Unrelated section\0\xff')]
    return pack(parts,utf16)


def pack(parts,utf16=False):
    parts=list(parts)
    raw=bytearray(32);raw[:10]=b'MsgStdBn\xff\xfe';raw[12]=int(utf16);raw[13]=3
    struct.pack_into('<H',raw,14,len(parts))
    for name,payload in parts:
        raw+=name+struct.pack('<I',len(payload))+b'\0'*8+payload;raw+=b'\xab'*(-len(raw)%16)
    struct.pack_into('<I',raw,18,len(raw));return bytes(raw)


class DialogueTests(unittest.TestCase):
    def doc(self,**kwargs):return MessageDocument(compress(dialogue_fixture(**kwargs)),'Msg/USen/Test.msbt.zst')

    def test_speakers_and_commands_decoded_for_packed_and_full_schema_both_encodings(self):
        for utf16 in (False,True):
            for full in (False,True):
                b=MessageBank(dialogue_fixture(utf16,full));self.assertTrue(b.dialogue.fields)
                self.assertEqual(b.dialogue.values[1]['PID'],'ActorA')
                self.assertEqual(b.dialogue.values[1]['Expression'],'通常')
                self.assertEqual(len(commands(b.dialogue.values[1]['Event'])),4)
                self.assertEqual(len(commands(b.dialogue.values[1]['Sound'])),2)
                self.assertEqual(len(b.dialogue.fields),41 if full else 23)

    def test_attribute_only_edit_preserves_text_every_other_section_pool_and_unedited_rows(self):
        for utf16 in (False,True):
            d=self.doc(utf16=utf16);b=d.bank;before=b.parts[b'ATR1'];stride=b.dialogue.stride
            d.set_attributes(1,{'PID':'ActorC','Expression':'驚き','Sound':'Play(NEW_CUE, 0)','PartVoice':23})
            out=MessageBank(d.build());self.assertEqual(out.dialogue.values[1]['PID'],'ActorC')
            for k,v in b.parts.items():
                if k!=b'ATR1':self.assertEqual(out.parts[k],v)
            after=out.parts[b'ATR1'];self.assertEqual(after[8:8+stride],before[8:8+stride])
            self.assertEqual(after[8+2*stride:len(before)],before[8+2*stride:])
            self.assertEqual(out.dialogue.values[2:],b.dialogue.values[2:])
            self.assertEqual(d.raw,b.source);self.assertEqual(d.changes,{})
            self.assertTrue(d.edited_at(1));self.assertTrue(d.modified)

    def test_joint_text_and_attribute_edit_and_reset(self):
        d=self.doc();d.set_entry(1,'Changed words.',{'PID':'ActorB','Event':'ウェイト(0.5)'})
        out=MessageBank(d.build());self.assertEqual(out.texts[1],'Changed words.')
        self.assertEqual(out.dialogue.values[1]['Event'],'ウェイト(0.5)')
        state=d.snapshot_edits();d.reset(1);self.assertFalse(d.modified);self.assertEqual(d.build(),d.raw)
        d.restore_edits(state);self.assertTrue(d.modified)
        d.clear_edits();self.assertFalse(d.modified)

    def test_rejected_attribute_or_text_never_half_applies_entry(self):
        d=self.doc();before=d.project()
        for values in [{'PID':'ActorB','PartVoice':999},{'PID':'ActorB','Missing':'x'},
                       {'PID':'bad\0text'},{'PartVoice':True},{'PID':'\ud800'}]:
            with self.assertRaises(DataError):d.set_entry(1,'New text',values)
            self.assertEqual(d.project(),before)
        with self.assertRaises(DataError):d.set_entry(1,'bad\0text',{'PID':'ActorB'})
        self.assertEqual(d.project(),before)

    def test_unknown_attribute_schema_or_invalid_pointer_stays_readonly_text_still_editable(self):
        b=MessageBank(dialogue_fixture())
        for key in ('pointer','offset','count'):
            parts=dict(b.parts)
            if key=='pointer':
                raw=bytearray(parts[b'ATR1']);struct.pack_into('<I',raw,8,2);parts[b'ATR1']=raw
            elif key=='offset':
                raw=bytearray(parts[b'ATO1']);struct.pack_into('<I',raw,12,123);parts[b'ATO1']=raw
            else:
                raw=bytearray(parts[b'ATR1']);struct.pack_into('<I',raw,0,500);parts[b'ATR1']=raw
            d=MessageDocument(pack(parts.items()),'Msg/USen/Test.msbt.zst');self.assertFalse(d.bank.dialogue.fields)
            with self.assertRaises(DataError):d.set_attributes(1,{'PID':'ActorB'})
            d.set_text(1,'Edited text');out=MessageBank(d.build())
            self.assertEqual(out.parts[b'ATR1'],parts[b'ATR1']);self.assertEqual(out.texts[1],'Edited text')

    def test_project_v2_roundtrip_and_transactional_validation(self):
        d=self.doc();d.set_attributes(1,{'PID':'ActorC','Sound':'Play(TEST, 0)'});d.set_text(2,'New')
        project=json.loads(json.dumps(d.project()));self.assertEqual(project['format'],'fw-message-edits-v2')
        other=self.doc();other.load_project(project);self.assertEqual(d.build(),other.build())
        before=other.project()
        for kind in ('field','index','value','duplicate'):
            bad=deepcopy(project)
            if kind=='field':bad['attribute_changes'][0]['field']='not_a_field'
            elif kind=='index':bad['attribute_changes'][0]['index']=-1
            elif kind=='value':bad['attribute_changes'][0]['value']=123
            else:bad['attribute_changes']*=2
            with self.assertRaises(DataError):other.load_project(bad)
            self.assertEqual(other.project(),before)

    def test_text_only_legacy_project_compatibility(self):
        d=self.doc();d.set_text(1,'New');self.assertEqual(d.project()['format'],'fw-message-edits-v1')
        other=self.doc();other.set_attributes(1,{'PID':'ActorC'});other.load_project(d.project())
        self.assertFalse(other.attribute_changes);self.assertEqual(other.build(),d.build())

    def test_export_project_reload_and_no_original_writes_or_backups(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);source=root/'Msg/USen/Test.msbt.zst';source.parent.mkdir(parents=True)
            source.write_bytes(compress(dialogue_fixture()));d=MessageDocument(source.read_bytes(),'Msg/USen/Test.msbt.zst',source)
            d.set_attributes(1,{'PID':'ActorC'});docs={'Text':d};out=root/'mod'
            export_suite(docs,{'Text':source},out)
            self.assertEqual(MessageBank((out/'romfs'/d.filename).read_bytes()).dialogue.values[1]['PID'],'ActorC')
            self.assertEqual(source.read_bytes(),d.raw);self.assertFalse(list(root.rglob('*.backup-*')))
            loaded={};load_with_scripts(loaded,{},root,suite_project(docs));copy=next(iter(loaded.values()))
            self.assertEqual(copy.build(),d.build())
            alone={};load_with_scripts(alone,{},root,d.project());self.assertEqual(next(iter(alone.values())).build(),d.build())
            d.clear_edits();export_suite(docs,{'Text':source},out);self.assertFalse((out/'romfs'/d.filename).exists())

    def test_generated_message_merge_preserves_generated_rows_and_relocated_metadata(self):
        bank=MessageBank(dialogue_fixture())
        d=MessageDocument(pack((k,v) for k,v in bank.parts.items() if k!=b'UNKN'),'Msg/USen/Test.msbt.zst')
        d.set_attributes(1,{'PID':'ActorC','Event':'ウェイト(1)'});d.set_text(2,'Edited')
        generated=append_messages(d.raw,[('CCK_NAME','Own generated message','MID_TEST_m01_001')])
        out=MessageBank(d.apply_to_generated(generated));g=MessageBank(generated)
        self.assertEqual(out.texts[-1],g.texts[-1]);self.assertEqual(out.dialogue.values[-1],g.dialogue.values[-1])
        self.assertEqual(out.dialogue.values[1]['PID'],'ActorC');self.assertEqual(out.texts[2],'Edited')
        changed=d.bank.build({},{(0,'PID'):'Another original'})
        with self.assertRaises(DataError):d.apply_to_generated(changed)

    def test_command_names_arguments_markers_unknowns_and_newline_preservation(self):
        text='// note\r\nキャラモーション再生(PID_Test, 驚き, Motion01, 1)\r\n*Stop(CUE, 500) // retain\r\nFutureCall(nested(1), "a,b")\r\n*\r\n'
        rows=commands(text);self.assertEqual(rows[1].title,'Motion / expression')
        self.assertEqual(rows[1].argument_titles[1],'Expression');self.assertIn('Surprised',rows[1].readable)
        self.assertEqual(rows[2].prefix,'*');self.assertEqual(rows[2].suffix,' // retain')
        self.assertEqual(rows[3].arguments,());self.assertEqual(rows[4].title,'Timing marker (*)')
        changed=replace_command(text,2,'*Stop(NEW, 750) // retain')
        self.assertEqual(changed.splitlines(keepends=True)[0:2],text.splitlines(keepends=True)[0:2])
        self.assertEqual(changed.splitlines(keepends=True)[3:],text.splitlines(keepends=True)[3:])
        self.assertIn('*Stop(NEW, 750) // retain\r\n',changed)
        for replacement in ('bad\nline','bad\0line','bad\rline'):
            with self.assertRaises(DataError):replace_command(text,2,replacement)

    def test_scene_grouping_and_explicit_speaker_name_override_without_inheritance(self):
        self.assertEqual(scene_key(['MID_TEST_m01_001'],1),scene_key(['MID_TEST_m01'],0))
        self.assertNotEqual(scene_key(['MID_OTHER_m01_001'],3),scene_key(['MID_TEST_m01_001'],1))
        self.assertEqual(speaker({'PID':'ActorA'},{},{'PID_ActorA':'Alice'}),'Alice')
        self.assertEqual(speaker({'PID':'ActorA','MPID':'Oldman'},{'MPID_Oldman':'Old Man'},{'PID_ActorA':'Alice'}),'Old Man')
        self.assertEqual(speaker({},{},{}),'Unspecified')

    def test_optional_project_schema_enum_names_and_mismatched_or_truncated_schema_fallback(self):
        # A tiny original fixture: one synthetic choice pair per list, no game text.
        lists=bytearray(struct.pack('<I',12)+b'\0'*48)
        for i in range(12):
            struct.pack_into('<I',lists,4+i*4,len(lists))
            lists+=struct.pack('<III',2,12,17)+b'None\0OwnChoice\0'
        types=bytearray(struct.pack('<I',41));offset=0;enum=0
        for i in range(41):
            is_enum=i in ENUM_FIELDS
            types+=struct.pack('<HHI',9 if is_enum else 8,enum if is_enum else 0,offset)
            offset+=1 if is_enum else 4
            enum+=int(is_enum)
        labels=bytearray(struct.pack('<III',1,41,12))
        for i,name in enumerate(FIELD_NAMES):
            value=name.encode();labels+=bytes([len(value)])+value+struct.pack('<I',i)
        raw=bytearray(pack([(b'ALI2',lists),(b'ATI2',types),(b'ALB1',labels)]));raw[:8]=b'MsgPrjBn'
        with tempfile.TemporaryDirectory() as temp:
            source=Path(temp)/'Test.msbt.zst';path=source.parent/'Msg.msbp'
            self.assertEqual(enum_choices(source),{})
            path.write_bytes(raw);choices=enum_choices(source)
            self.assertEqual(choices['PartVoice'],('None','OwnChoice'))
            self.assertEqual(choices['LipSync'],('None','OwnChoice'))
            for value in (raw[:20],raw[:raw.index(b'ATI2')+17],raw.replace(b'PIDComment_EN',b'NoSuchComment')):
                path.write_bytes(value);self.assertEqual(enum_choices(source),{})


@unittest.skipUnless(os.environ.get('FW_MESSAGES'),'Set FW_MESSAGES for original bank checks.')
class RealDialogueTests(unittest.TestCase):
    def test_original_dialogue_speaker_motion_sound_edit_and_other_sections_unchanged(self):
        root=Path(os.environ['FW_MESSAGES']);paths=list(root.glob('SE_*.msbt.zst'))
        self.assertTrue(paths)
        for path in paths[:12]:
            d=MessageDocument(path.read_bytes(),'Msg/USen/'+path.name,path)
            self.assertTrue(d.bank.dialogue.fields)
            index=next(i for i,row in enumerate(d.bank.dialogue.values) if row.get('PID'))
            attrs=d.attributes_at(index);d.set_attributes(index,{'PID':attrs['PID'],'Sound':'Play(CCK_TEST_CUE, 0)','Expression':'通常'})
            changed=MessageBank(d.build());self.assertEqual(changed.dialogue.values[index]['Sound'],'Play(CCK_TEST_CUE, 0)')
            for key,raw in d.bank.parts.items():
                if key!=b'ATR1':self.assertEqual(changed.parts[key],raw)
