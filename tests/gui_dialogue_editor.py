"""Exercise the Tk dialogue editor through selection, command edits and project export."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import fw_editor as fw
from script_data import compress
from text_data import MessageBank
from text_ui import open_editor
from test_dialogue_editor import dialogue_fixture


errors=[];failures=[];mainloop=tk.Tk.mainloop
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp);os.environ['FW_EDITOR_CONFIG']=str(root/'config')
    bank_path=root/'Msg/USen/Test.msbt.zst';bank_path.parent.mkdir(parents=True)
    bank_path.write_bytes(compress(dialogue_fixture()))
    def loop(app,*args,**kwargs):
        def exercise():
            try:
                window=open_editor(app);window.load_path(bank_path)
                while window.loading:app.update()
                doc=window.banks['Msg/USen/Test.msbt.zst'];window.show(doc,1);app.update()
                view=window.dialogue
                assert len(view.conversation.get_children())==3
                assert 'ActorA' in view.info.get()
                assert len(view.cues.get_children())==6
                assert 'Motion / expression' in str(view.cues.item('Event:1','values'))
                view.variables['PID'].set('ActorC');view.variables['Expression'].set('驚き')
                view.cues.selection_set('Sound:0');app.update()
                assert view.raw_line.get()=='Play(TEST_CUE, 0)'
                assert len(view.argument_vars)==2
                view.argument_vars[0].set('NEW_CUE');view.use_arguments();app.update()
                assert 'NEW_CUE' in view.raw_boxes['Sound'].get('1.0','end-1c')
                assert window.dirty()
                # Navigation applies both the pending words and speaker/cue fields.
                window.editor.delete('1.0','end');window.editor.insert('1.0','Changed words.')
                view.step(1);app.update();assert window.index==2
                assert doc.attributes_at(1)['PID']=='ActorC';assert doc.value_at(1)=='Changed words.'
                assert doc.attributes_at(1)['Event']==doc.bank.dialogue.values[1]['Event']
                assert doc.attributes_at(1)['Sound']=='Play(NEW_CUE, 0)\r\n*Stop(TEST_CUE, 250)'
                # Going back exposes the edited values; remove an unknown command deliberately.
                view.step(-1);app.update();view.cues.selection_set('Event:3');app.update()
                view.remove_command();assert window.apply()
                assert 'FutureCommand' not in doc.attributes_at(1)['Event']
                assert '*\r\n' in doc.attributes_at(1)['Event']
                # Bad enum must stop navigation/export without changing model state.
                before=doc.project();view.variables['PartVoice'].set('invalid');view.step(1)
                assert window.index==1 and doc.project()==before
                view.variables['PartVoice'].set('0')
                assert window.apply()
                window.action(app.save_project);project=json.loads((root/'project.json').read_text())
                assert project['documents'][doc.filename]['format']=='fw-message-edits-v2'
                window.action(app.export);out=MessageBank((root/'mod/romfs'/doc.filename).read_bytes())
                assert out.texts[1]=='Changed words.' and out.dialogue.values[1]['PID']=='ActorC'
                assert bank_path.read_bytes()==doc.raw
                window.modified.set(True);window.filter();assert len(window.results)==1
                # A bank-wide view stays bank-wide when moving through lines.
                view.scene.set('All bank messages');view.change_scene();app.update()
                assert len(view.conversation.get_children())==4
                view.step(1);app.update();assert view.scene.get()=='All bank messages'
                window.action(app.load_project);app.update()
                assert window.doc.attributes_at(1)['PID']=='ActorC'
                # Global save also applies an argument field without its local button.
                window.show(window.doc,1);view.cues.selection_set('Sound:0');app.update()
                view.argument_vars[0].set('PENDING_CUE');assert window.dirty()
                app.save_project();assert 'PENDING_CUE' in window.doc.attributes_at(1)['Sound']
                view.cues.selection_set('Sound:0');app.update()
                view.raw_line.set('Play(RAW_PENDING_CUE, 0)');app.save_project()
                assert 'RAW_PENDING_CUE' in window.doc.attributes_at(1)['Sound']
                window.show(window.doc,1);window.geometry('1320x940');app.update()
                previews=Path(os.environ.get('FW_PREVIEW_DIR',root));previews.mkdir(parents=True,exist_ok=True)
                subprocess.run(['import','-display',os.environ['DISPLAY'],'-window',str(window.winfo_id()),str(previews/'dialogue-editor.png')],check=True)
                window.geometry('1000x760');app.update()
                assert view.cue_tabs.winfo_rootx()+view.cue_tabs.winfo_width()<=window.winfo_rootx()+window.winfo_width()
                assert view.arguments.winfo_rooty()+view.arguments.winfo_height()<window.winfo_rooty()+window.winfo_height()
                assert not errors,errors
                print('PASS: speaker/cue editing, readable commands, structured arguments, CRLF preservation, pending edits on navigation, invalid enum rejection, reset/reload, v2 project, export, original preservation and compact layout.')
            except Exception as exc:
                import traceback;traceback.print_exc();failures.append(exc)
            finally:app.destroy()
        app.after(100,exercise);mainloop(app,*args,**kwargs)
    sys.argv=['fw_editor.py']
    with patch.object(tk.Tk,'mainloop',loop), \
         patch.object(filedialog,'asksaveasfilename',return_value=str(root/'project.json')), \
         patch.object(filedialog,'askopenfilename',return_value=str(root/'project.json')), \
         patch.object(filedialog,'askdirectory',return_value=str(root/'mod')), \
         patch.object(messagebox,'showinfo'), \
         patch.object(messagebox,'showerror',side_effect=lambda title,message,**kw:errors.append(str(message))), \
         patch.object(messagebox,'askyesno',return_value=True):fw.main()
    if failures:raise failures[0]
