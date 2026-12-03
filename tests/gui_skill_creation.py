"""Actual Tk duplicate/+ presets, text editing, assignments and mod/project roundtrip."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog,messagebox
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import fw_editor as fw
from item_index import reference_ids
from skill_creation import WEAPONS

base=Path(os.environ['FW_GAME_DATA']);english=Path(os.environ['FW_MESSAGES'])
original_loop=tk.Tk.mainloop;failures=[];errors=[]
with tempfile.TemporaryDirectory() as temp:
    temp=Path(temp);os.environ['FW_EDITOR_CONFIG']=str(temp/'config')
    def loop(app,*args,**kwargs):
        def exercise():
            try:
                app.read_names(english);app.switch_module('Skills','SID_守護騎士の務め')
                doc=app.doc;source={f.offset:doc.value(app.current,f) for f in doc.fields}
                app.skill_creation_actions['Create + variant…'].invoke();form=app.skill_variant_form
                assert form['plus'].get()
                form['sid'].set('SID_CCK_GuardianPlus');form['equippable'].set(True);form['damage'].set('80')
                form['name'].set('Guardian’s Duty+');form['description'].insert('1.0','Reduces damage taken to 80%.')
                app.update();dialog=app.skill_variant_dialog
                assert dialog.winfo_reqheight()<=dialog.winfo_height(),(dialog.winfo_reqheight(),dialog.winfo_height())
                previews=Path(os.environ.get('FW_PREVIEW_DIR',temp));previews.mkdir(parents=True,exist_ok=True)
                subprocess.run(['import','-display',os.environ['DISPLAY'],'-window',str(dialog.winfo_id()),str(previews/'skill-variant-dialog.png')],check=True)
                form['submit']();app.update();assert not form['error'].get(),form['error'].get()
                assert app.current.pid=='SID_CCK_GuardianPlus';assert len(app.widgets)==157
                assert 'Guardian’s Duty+' in app.heading.get()
                assert int(app.tree.set(str(app.current.index),'serial'))==1
                assert doc.value(app.current,doc.by_offset[0x100])==[80]
                assert doc.value(app.current,doc.by_offset[0x68])==1
                assert {f.offset:doc.value(doc.by_pid['SID_守護騎士の務め'],f) for f in doc.fields}==source
                assert 'SID_CCK_GuardianPlus' in reference_ids(app,'SID_')
                # Invalid duplicate ID is transactional and leaves its dialog editable.
                app.skill_creation_actions['Duplicate / create variant…'].invoke();form=app.skill_variant_form
                form['sid'].set('SID_CCK_GuardianPlus');before=doc.project();form['submit']()
                assert form['error'].get();assert doc.project()==before;app.skill_variant_dialog.destroy()
                app.switch_module('Skills','SID_斧包丁');app.skill_creation_actions['Duplicate / create variant…'].invoke()
                form=app.skill_variant_form;form['sid'].set('SID_CCK_BladeMan');form['name'].set('Blade Man')
                form['description'].insert('1.0','Grants Hit+10 when using a sword.');form['weapon'].set('Sword');form['equippable'].set(True)
                form['submit']();app.update();assert not form['error'].get(),form['error'].get()
                assert app.current.pid=='SID_CCK_BladeMan';assert 'Blade Man' in app.heading.get()
                assert doc.value(app.current,doc.by_offset[0x88])==[[WEAPONS['Sword']]]
                app.skill_creation_actions['Edit variant text…'].invoke();form=app.skill_variant_form
                form['name'].set('Blade Man edited');form['submit']();app.update();assert 'Blade Man edited' in app.heading.get()
                # The actual SID picker includes the new record and readable private name.
                app.switch_module('Characters','PID_ディートリヒ');field,widget=app.widgets[0x98]
                app.pick(field,widget);dialog=next(w for w in app.winfo_children() if isinstance(w,tk.Toplevel))
                from tkinter import ttk
                entry=next(w for w in dialog.winfo_children() if isinstance(w,ttk.Entry))
                app.setvar(entry.cget('textvariable'),'Blade Man edited')
                listing=next(w for w in dialog.winfo_children() if isinstance(w,ttk.Treeview));assert listing.get_children()
                listing.selection_set(listing.get_children()[0]);next(w for w in dialog.winfo_children() if isinstance(w,ttk.Button)).invoke()
                assert app.apply();assert 'SID_CCK_BladeMan' in app.doc.value(app.current,field)
                app.switch_module('Skills','SID_CCK_BladeMan');assert any(u.record=='PID_ディートリヒ' for u in app.skill_usage_targets)
                app.skill_creation_actions['Remove new skill'].invoke();assert 'SID_CCK_BladeMan' in doc.by_pid
                assert len(errors)==1 and 'references' in errors[0],errors
                app.save_project();project=json.loads((temp/'project.json').read_text());app.export()
                bank=fw.messages((temp/'mod/romfs/Msg/USen/Skill.msbt.zst').read_bytes())
                assert bank[doc.text_keys('SID_CCK_BladeMan')[0]]=='Blade Man edited'
                result=fw.Skill((temp/'mod/romfs/GameData/Skill.bin').read_bytes());assert 'SID_CCK_GuardianPlus' in result.by_pid
                app.reset();assert 'SID_CCK_BladeMan' not in doc.skill_texts
                app.load_project();app.update();assert fw.suite_project(app.documents)==project
                assert 'Blade Man edited' in app.heading.get()
                assert int(app.tree.set(str(doc.by_pid['SID_CCK_GuardianPlus'].index),'serial'))==1
                assert '2 added entries' in app.status.get()
                app.geometry('1000x680');app.update()
                assert app.notebook.winfo_rootx()+app.notebook.winfo_width()<=app.winfo_rootx()+app.winfo_width()
                app.geometry('1280x820');app.update()
                subprocess.run(['import','-display',os.environ['DISPLAY'],'-window',str(app.winfo_id()),str(previews/'skill-variant-overview.png')],check=True)
                app.switch_module('Characters','PID_ディートリヒ');widget=app.widgets[0x98][1];widget.delete('1.0','end');app.apply()
                app.switch_module('Skills','SID_CCK_BladeMan');app.skill_creation_actions['Remove new skill'].invoke()
                assert 'SID_CCK_BladeMan' not in doc.by_pid
                assert 'SID_CCK_BladeMan' not in reference_ids(app,'SID_')
                assert doc.raw==(base/'Skill.bin').read_bytes()
                print('PASS: variant dialog, damage/+ and sword presets, independent English text, picker assignment, live references, delete guard, reset, project reload, original preservation and complete export.')
            except Exception as exc:
                failures.append(exc)
                import traceback;traceback.print_exc()
            finally:app.destroy()
        app.after(300,exercise);original_loop(app,*args,**kwargs)
    sys.argv=['fw_editor.py',str(base)]
    with patch.object(tk.Tk,'mainloop',loop), \
         patch.object(filedialog,'asksaveasfilename',return_value=str(temp/'project.json')), \
         patch.object(filedialog,'askopenfilename',return_value=str(temp/'project.json')), \
         patch.object(filedialog,'askdirectory',return_value=str(temp/'mod')), \
         patch.object(messagebox,'showinfo'), \
         patch.object(messagebox,'showerror',side_effect=lambda title,message,**kw:errors.append(str(message))), \
         patch.object(messagebox,'askyesno',return_value=True):fw.main()
    if failures:raise failures[0]
