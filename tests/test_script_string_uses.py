"""Private instruction-string edits must not alter shared callers or module structure."""
from copy import deepcopy
from pathlib import Path
import os, tempfile, unittest

from fw_editor import Person,suite_project,export_suite
from fixture import person_fixture
from script_bytecode import Module,ScriptError,ReviewedProgram,OPCODES
from script_data import ScriptDocument,compress,load_with_scripts
from test_script_editor import fixture,op


def shared_fixture():
    raw=bytearray(fixture());module=Module(raw);old=module.functions[0].instructions[4]
    # Two uses of the same constant in an invented module. Identical instruction
    # widths retain the already-valid wrapper, function length and branch target.
    replacement=op('PGA',0);assert len(replacement)==old.end-old.start
    raw[old.start:old.end]=replacement
    return bytes(raw)


class PrivateStringUseTests(unittest.TestCase):
    def doc(self):return ScriptDocument(shared_fixture(),'Script/cmdbtl/Test.bin')

    def test_only_selected_use_changes_and_metadata_and_branches_are_preserved(self):
        doc=self.doc();old=doc.module
        doc.set_string_use(0,0,'AID_A new longer appearance 日本語');rebuilt=Module(doc.build_raw())
        instructions=rebuilt.functions[0].instructions
        self.assertEqual(instructions[0].arguments,(4,));self.assertEqual(instructions[4].arguments,(0,))
        self.assertEqual(rebuilt.constants[0].text,'SharedName')
        self.assertEqual(rebuilt.constants[2].text,'AID_A new longer appearance 日本語')
        self.assertEqual(len(instructions),len(old.functions[0].instructions))
        for index in range(1,len(instructions)):
            self.assertEqual((instructions[index].opcode,instructions[index].arguments),
                             (old.functions[0].instructions[index].opcode,old.functions[0].instructions[index].arguments))
        self.assertEqual(rebuilt.functions[0].signature,old.functions[0].signature)
        self.assertEqual(rebuilt.function_storage,old.function_storage);self.assertEqual(rebuilt.bindings,old.bindings)

    def test_equal_private_values_keep_separate_slots_and_shared_edits_do_not_leak(self):
        doc=self.doc();doc.set_string_use(0,0,'Private');doc.set_string_use(0,4,'Private');doc.set_string(0,'Shared edit')
        rebuilt=Module(doc.build_raw());ins=rebuilt.functions[0].instructions
        self.assertNotEqual(ins[0].arguments,ins[4].arguments)
        self.assertEqual([t.text for t in rebuilt.constants],['Shared edit','日本語','Private','Private'])
        doc.clear_string_use(0,0)
        self.assertEqual(doc.string_use_value(0,0),'Shared edit');self.assertEqual(doc.string_use_value(0,4),'Private')
        self.assertEqual(len(Module(doc.build_raw()).constants),3)

    def test_empty_text_restore_and_export_do_not_accumulate_constants(self):
        doc=self.doc();source=doc.raw;doc.set_string_use(0,0,'')
        for _ in range(3):self.assertEqual(len(Module(doc.build_raw()).constants),3)
        self.assertEqual(Module(doc.build_raw()).constants[-1].text,'')
        doc.set_string_use(0,0,'SharedName');self.assertFalse(doc.modified);self.assertEqual(doc.build(),source)
        doc.set_string_use(0,0,'New');doc.clear_edits()
        self.assertEqual(doc.build(),source);self.assertEqual(len(doc.records),2)

    def test_invalid_instruction_text_and_conflicting_edits_fail_without_changes(self):
        doc=self.doc();before=doc.snapshot_edits()
        for fi,ii,value in [(True,0,'bad'),(-1,0,'bad'),(0,-1,'bad'),(0,1,'bad'),(0,0,None),(0,0,'bad\0text')]:
            with self.subTest(fi=fi,ii=ii,value=value):
                with self.assertRaises(ScriptError):doc.set_string_use(fi,ii,value)
                self.assertEqual(doc.snapshot_edits(),before)
        old=doc.module.functions[0].instructions[0]
        with self.assertRaises(ScriptError):doc.module.rebuild({}, {(0,0):(old.opcode,old.arguments)},string_uses={(0,0):'Private'})
        with self.assertRaises(ScriptError):doc.module.rebuild({}, {},string_uses={(0,1):'Not a string'})
        ret=next(i for i,(name,_) in enumerate(OPCODES) if name=='RET')
        with self.assertRaises(ScriptError):doc.module.rebuild({}, {},reviewed_programs={0:ReviewedProgram(((ret,(0,)),))},string_uses={(0,0):'Private'})

    def test_project_roundtrip_and_invalid_replay_are_transactional(self):
        doc=self.doc();doc.set_string_use(0,0,'PID_New');doc.set_string(1,'Shared change')
        project=doc.project();self.assertEqual(project['format'],'fw-script-edits-v3')
        fresh=self.doc();fresh.load_project(project)
        self.assertEqual(fresh.build_raw(),doc.build_raw());before=fresh.snapshot_edits()
        for kind in ('duplicate','instruction','text','format','type'):
            bad=deepcopy(project)
            if kind=='duplicate':bad['string_uses']*=2
            elif kind=='instruction':bad['string_uses'][0]['instruction']=1
            elif kind=='text':bad['string_uses'][0]['value']='bad\0text'
            elif kind=='format':bad['format']='fw-script-edits-v2';bad['tutorial_programs']=[]
            else:bad['string_uses']={}
            with self.assertRaises(ScriptError):fresh.load_project(bad)
            self.assertEqual(fresh.snapshot_edits(),before)
        snapshot=fresh.snapshot_edits();fresh.clear_edits();fresh.restore_edits(snapshot)
        self.assertIn('SCRIPT_USE_0_0',fresh.by_pid)

    def test_private_identifiers_participate_in_live_reference_guards(self):
        from person_index import uses as person_uses
        from class_index import uses as class_uses
        from item_index import ItemIndex
        from skill_index import SkillIndex
        doc=self.doc();docs={'Scripts · Test':doc}
        for prefix,finder in [('PID_',person_uses),('JID_',class_uses),('IID_',ItemIndex().uses),('SID_',SkillIndex().uses)]:
            doc.set_string_use(0,0,prefix+'Private')
            found=finder(prefix+'Private',docs)
            self.assertTrue(any(u.record=='SCRIPT_USE_0_0' for u in found))
            row=doc.by_pid['SCRIPT_USE_0_0'];self.assertEqual(doc.value(row,doc.by_offset[0x20]),prefix+'Private')
            doc.clear_string_use(0,0);self.assertFalse(finder(prefix+'Private',docs))

    def test_project_export_reopen_preserves_compression_and_original_sources(self):
        for zipped in (False,True):
            name='Script/cmdbtl/Test.bin'+('.zst' if zipped else '')
            doc=ScriptDocument(compress(shared_fixture()) if zipped else shared_fixture(),name)
            doc.set_string_use(0,0,'PID_Private');person=Person(person_fixture())
            with tempfile.TemporaryDirectory() as directory:
                root=Path(directory);base=root/'game/romfs/GameData';base.mkdir(parents=True)
                (base/'Person.bin').write_bytes(person.raw);source=base.parent/name;source.parent.mkdir(parents=True);source.write_bytes(doc.raw)
                docs={'Characters':person,'Scripts · Test':doc};sources={'Characters':base/'Person.bin','Scripts · Test':source}
                export_suite(docs,sources,root/'mod')
                written=ScriptDocument((root/'mod/romfs'/name).read_bytes(),name)
                self.assertEqual(written.module.constants[-1].text,'PID_Private');self.assertEqual(source.read_bytes(),doc.raw)
                fresh={'Characters':Person(person.raw)};fresh_sources={'Characters':base/'Person.bin'}
                load_with_scripts(fresh,fresh_sources,base,suite_project(docs))
                loaded=next(d for d in fresh.values() if isinstance(d,ScriptDocument))
                self.assertEqual(loaded.project(),doc.project());self.assertEqual(loaded.build(),doc.build())

    def test_reviewed_tutorial_function_guards_detect_private_edits(self):
        from tutorial_data import checked_functions,TutorialError
        doc=self.doc();self.assertEqual(checked_functions(doc,doc.filename,doc.sha256,('SharedName()',)),(0,))
        doc.set_string_use(0,0,'Private')
        with self.assertRaises(TutorialError):checked_functions(doc,doc.filename,doc.sha256,('SharedName()',))


DATA=Path(os.environ.get('FW_GAME_DATA','/nonexistent/fw-game-data'))
@unittest.skipUnless((DATA.parent/'Script').is_dir(),'Set FW_GAME_DATA for native private-string regressions.')
class NativePrivateStringTests(unittest.TestCase):
    def test_private_edit_coexists_with_unrelated_reviewed_tutorial_program(self):
        import tutorial_data as td
        preset=td.BY_KEY['cai-arena'];source=DATA.parent/preset.script
        doc=ScriptDocument(source.read_bytes(),preset.script);reviewed=set(td.script_targets(doc,preset))
        target=next((fi,ii) for fi,f in enumerate(doc.module.functions) for ii,x in enumerate(f.instructions)
                    if fi not in reviewed and x.name in ('PGA','PshGPtr') and not x.arguments[0]&1)
        doc.set_string_use(*target,'PID_Private_Unrelated');doc.tutorial_programs.add(preset.key)
        rebuilt=Module(doc.build_raw());fi,ii=target;index=rebuilt.functions[fi].instructions[ii].arguments[0]>>1
        self.assertEqual(rebuilt.constants[index].text,'PID_Private_Unrelated')
        self.assertEqual(len(rebuilt.functions[fi].instructions),len(doc.module.functions[fi].instructions))
        fresh=ScriptDocument(doc.raw,doc.filename);fresh.load_project(doc.project())
        self.assertEqual(fresh.snapshot_edits(),doc.snapshot_edits());self.assertEqual(fresh.build_raw(),doc.build_raw())
        fresh.tutorial_programs.clear();self.assertEqual(Module(fresh.build_raw()).constants[-1].text,'PID_Private_Unrelated')

    def test_every_native_script_with_a_string_use_rebuilds_and_keeps_other_instructions(self):
        tested=0;globals_tested=0;scanned=0
        for path in sorted((DATA.parent/'Script').rglob('*.bin.zst')):
            source=path.read_bytes();doc=ScriptDocument(source,'Script/'+path.relative_to(DATA.parent/'Script').as_posix())
            scanned+=1
            first=None
            for fi,func in enumerate(doc.module.functions):
                for ii,ins in enumerate(func.instructions):
                    if ins.name in ('PGA','PshGPtr'):
                        if ins.arguments[0]&1:
                            with self.assertRaises(ScriptError):doc.set_string_use(fi,ii,'Not a global')
                            globals_tested+=1
                        elif first is None:first=(fi,ii)
            if first is None:
                self.assertEqual(doc.build(),source);continue
            fi,ii=first;doc.set_string_use(fi,ii,'PID_CCK_Private_Use_日本語');rebuilt=Module(doc.build_raw())
            self.assertEqual(len(rebuilt.constants),len(doc.module.constants)+1)
            self.assertEqual(rebuilt.constants[-1].text,'PID_CCK_Private_Use_日本語')
            for f,(before,after) in enumerate(zip(doc.module.functions,rebuilt.functions)):
                self.assertEqual(before.signature,after.signature);self.assertEqual(len(before.instructions),len(after.instructions))
                for n,(a,b) in enumerate(zip(before.instructions,after.instructions)):
                    self.assertEqual(a.opcode,b.opcode)
                    self.assertEqual(b.arguments,(len(doc.module.constants)*2,) if (f,n)==first else a.arguments)
            self.assertEqual(path.read_bytes(),source);tested+=1
        self.assertEqual(scanned,183);self.assertEqual(tested,169);self.assertGreater(globals_tested,0)
