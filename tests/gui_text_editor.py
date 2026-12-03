"""Tk text-only and GameData flows: controls, comparison, search, project and export."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import filedialog,messagebox
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import fw_editor as fw
from text_data import MessageBank,MessageDocument
from text_ui import open_editor
from script_data import compress
from test_text_editor import fixture
from test_buyable_mounts import message_fixture
from message_append import append_messages
from fixture import skill_fixture

failures=[];errors=[];original_loop=tk.Tk.mainloop
def capture_error(title,message,**kw):
    import traceback
    traceback.print_exc();errors.append(str(message))
with tempfile.TemporaryDirectory() as temp:
    temp=Path(temp);os.environ['FW_EDITOR_CONFIG']=str(temp/'config')
    english=temp/'Msg/USen';english.mkdir(parents=True);source=english/'Test.msbt.zst';source.write_bytes(compress(fixture()))
    japanese=temp/'Msg/JPja';japanese.mkdir();jp=MessageBank(fixture(True));jtext=jp.texts[0].replace('Hello','こんにちは')
    (japanese/'Test.msbt.zst').write_bytes(compress(jp.build({0:jtext})))
    catalog=english/'Catalogue.msbt.zst';catalog.write_bytes(compress(append_messages(message_fixture(),[(f'MID_EXTRA_{i}','Own extra text '+str(i),'MIID_Materials') for i in range(270)])))
    base=temp/'GameData';base.mkdir();skill=fw.Skill(skill_fixture(variants=True));skill.set(skill.records[0],skill.by_offset[0x20],'MID_Test');(base/'Skill.bin').write_bytes(skill.build())
    def loop(app,*args,**kwargs):
        def exercise():
            try:
                def pump(window):
                    deadline=time.monotonic()+15
                    while window.loading and time.monotonic()<deadline:app.update()
                    assert not window.loading,'Loading did not finish';app.update()
                window=open_editor(app);window.load_path(english);pump(window)
                assert len(window.banks)==2;assert len(window.results)==274
                assert len(window.tree.get_children())==250;window.turn(1);assert len(window.tree.get_children())==24
                doc=window.banks['Msg/USen/Test.msbt.zst'];window.show(doc,0);window.load_path(japanese,True);pump(window)
                assert 'こんにちは' in window.other.get('1.0','end-1c')
                assert not app.documents,'Merely browsing must not register read-only banks as exports'
                window.editor.delete('1.0','end');window.editor.insert('1.0',doc.value_at(0).replace('Hello ','Hello 😀 '));app.update()
                ranges=window.editor.tag_ranges('control')
                assert [window.editor.get(a,b) for a,b in zip(ranges[::2],ranges[1::2])]==[c.marker for c in doc.bank.controls[0]]
                value=doc.value_at(0).replace('world','new friends')
                window.editor.delete('1.0','end');window.editor.insert('1.0',value);app.update()
                assert window.dirty();assert app.apply(True)
                assert len(app.documents)==1 and doc.modified
                assert app.names['MID_Test']=='Hello new friends!\n日本語'
                before=doc.project();window.editor.delete('1.0','end');window.editor.insert('1.0','Removed controls')
                assert not window.apply();assert doc.project()==before;assert 'protected control' in window.notice.get()
                window.editor.delete('1.0','end');window.editor.insert('1.0',value);assert window.apply()
                window.source.set(doc.filename);window.query.set('new friends');window.filter();assert len(window.results)==1
                window.modified.set(True);window.filter();assert len(window.results)==1
                window.action(app.save_project);project=json.loads((temp/'project.json').read_text());assert len(project['documents'])==1
                assert project['documents'][doc.filename]['changes'][0]['text']==value
                window.action(app.export);target=temp/'mod/romfs'/doc.filename
                exported=MessageBank(target.read_bytes());assert exported.texts[0]==value
                assert exported.controls[0]==doc.bank.controls[0];assert source.read_bytes()==doc.raw
                assert not (temp/'mod/romfs/Msg/JPja').exists();assert not list(temp.rglob('*.backup-*'))
                window.reset();assert not doc.modified;window.action(app.load_project);app.update()
                assert window.editor.get('1.0','end-1c')==value
                assert window.doc is next(d for d in app.documents.values() if isinstance(d,MessageDocument))
                previews=Path(os.environ.get('FW_PREVIEW_DIR',temp));previews.mkdir(parents=True,exist_ok=True)
                window.geometry('1240x800');window.tabs.select(1);app.update()
                subprocess.run(['import','-display',os.environ['DISPLAY'],'-window',str(window.winfo_id()),str(previews/'text-editor.png')],check=True)
                window.close();assert app.text_window is None;assert app.open_last_project();app.update()
                window=app.text_window;assert window and window.editor.get('1.0','end-1c')==value
                # Changing to GameData closes the old text window, keeping the model contexts separate.
                assert app.open_data(base),errors
                assert not window.winfo_exists()
                app.variants.set(True);app.filter()
                if app.current is None:app.show(app.doc.records[0])
                assert app.current
                window=open_editor(app);pump(window)
                if 'Msg/USen/Test.msbt.zst' not in window.banks:window.load_path(source);pump(window)
                window.show(window.banks['Msg/USen/Test.msbt.zst'],0);window.find_references()
                assert 'Skill.bin' in window.usage.get('1.0','end-1c')
                # Global Save flushes pending text, and previews update after an English edit.
                window.editor.delete('1.0','end');window.editor.insert('1.0',value.replace('friends','allies'))
                app.save_project();assert app.names['MID_Test']=='Hello new allies!\n日本語'
                assert 'Msg/USen/Test.msbt.zst' in json.loads((temp/'project.json').read_text())['documents']
                window.geometry('1000x680');app.update()
                assert window.tabs.winfo_rootx()+window.tabs.winfo_width()<=window.winfo_rootx()+window.winfo_width()
                assert not errors,errors
                print('PASS: text-only project, protected-code validation, comparison by label, pagination/search, lazy bank registration, global save, reset/reload, export, original preservation, last project, GameData references and compact UI.')
            except Exception as exc:
                failures.append(exc)
                import traceback;traceback.print_exc()
            finally:app.destroy()
        app.after(100,exercise);original_loop(app,*args,**kwargs)
    sys.argv=['fw_editor.py']
    with patch.object(tk.Tk,'mainloop',loop), \
         patch.object(filedialog,'asksaveasfilename',return_value=str(temp/'project.json')), \
         patch.object(filedialog,'askopenfilename',return_value=str(temp/'project.json')), \
         patch.object(filedialog,'askdirectory',return_value=str(temp/'mod')), \
         patch.object(messagebox,'showinfo'), \
         patch.object(messagebox,'showerror',side_effect=capture_error), \
         patch.object(messagebox,'askyesno',return_value=True):fw.main()
    if failures:raise failures[0]
