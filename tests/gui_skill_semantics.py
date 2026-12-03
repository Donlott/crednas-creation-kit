"""Optional real-data GUI regression; uses temporary settings and never saves game data."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fw_editor as fw

base = Path(os.environ['FW_GAME_DATA'])
english = Path(os.environ['FW_MESSAGES'])
original_loop = tk.Tk.mainloop
failures, errors = [], []

with tempfile.TemporaryDirectory() as temporary:
    os.environ['FW_EDITOR_CONFIG'] = str(Path(temporary) / 'config')

    def loop(app, *args, **kwargs):
        def exercise():
            try:
                app.read_names(english)
                assert app.switch_module('Skills', 'SID_守護騎士の務め')
                doc = app.doc
                assert len(app.widgets) == 157
                assert not doc.changes
                assert 'Interpretation' in [app.notebook.tab(tab, 'text') for tab in app.notebook.tabs()]
                reading = app.skill_reading
                assert 'Damage scale ×0.9' in reading.last_text
                assert 'Innate / personal' in reading.last_text

                def write(offset, value):
                    field, widget = app.widgets[offset]
                    if field.kind in fw.NUMERIC_ARRAYS or field.kind in fw.LIST_TYPES:
                        widget.delete('1.0', 'end')
                        widget.insert('1.0', value)
                    else:
                        widget.delete(0, 'end')
                        widget.insert(0, value)
                    widget.event_generate('<FocusOut>')
                    app.update()

                write(0x100, '[80]')
                assert '20% reduction' in reading.last_text
                assert '20% reduction' in dict(reading.hints)[0xfa].get()
                assert doc.value(app.current, doc.by_offset[0x100]) == [90]
                assert not doc.changes  # reading unapplied edits cannot mutate a table
                for bad in ('[', 'null', '[true]', '[32768]', '{"0": 80}'):
                    write(0x100, bad)
                    assert 'Finish entering valid values' in reading.last_text, bad
                    assert not errors
                write(0x100, '[90]')

                assert app.switch_module('Skills', 'SID_斧包丁')
                assert 'Hit +10 flat points' in dict(app.skill_reading.summaries)['Overview'].get()
                assert not doc.changes

                assert app.switch_module('Skills', 'SID_[e]守護騎士の教え[付与]')
                reading = app.skill_reading
                assert 'Internal component' in reading.last_text
                target = next(key for key, row in reading.targets.items()
                              if row[1] == 'SID_[e]守護騎士の教え[効果]')
                assert 'Damage scale ×0.9' in reading.targets[target][4]
                app.notebook.select(app.notebook.tabs()[-1])
                reading.links.selection_set(target)
                reading.open_link()
                assert app.current.pid == 'SID_[e]守護騎士の教え[効果]'
                assert app.doc is doc

                assert app.switch_module('Skills', 'SID_不退の覚悟')
                reading = app.skill_reading
                assert '30% activation chance' in reading.last_text
                write(0x7c, '40')
                assert '40% activation chance' in reading.last_text
                assert doc.value(app.current, doc.by_offset[0x7c]) == 30
                write(0x7c, '30')
                write(0xfa, '255')
                assert 'Unknown effect operation 255' in reading.last_text
                assert app.apply()
                assert doc.value(app.current, doc.by_offset[0xfa]) == 255
                app.reset()
                assert not doc.changes

                assert app.switch_module('Skills', 'SID_守護騎士の務め')
                app.geometry('1180x780')
                app.update()
                preview = Path(os.environ.get('FW_PREVIEW_DIR', temporary))
                preview.mkdir(parents=True, exist_ok=True)
                for tab, name in ((1, 'skill-effects'), (3, 'skill-stats'), (8, 'skill-interpretation')):
                    app.notebook.select(tab)
                    app.update()
                    subprocess.run(['import', '-display', os.environ['DISPLAY'], '-window', str(app.winfo_id()),
                                    str(preview / (name + '.png'))], check=True)
                app.geometry('1000x680')
                app.notebook.select(1)
                app.update()
                panel = app.nametowidget(app.notebook.select())
                canvas = next(w for w in panel.winfo_children() if isinstance(w, tk.Canvas))
                body = next(w for w in canvas.winfo_children())
                assert body.winfo_reqwidth() <= canvas.winfo_width() + 10, (body.winfo_reqwidth(), canvas.winfo_width())
                assert app.switch_module('Characters', 'PID_ディートリヒ')
                app.update()
                assert app.skill_reading is None and app.skill_reading_refresh is None
                assert not errors, errors
                print('PASS: live unapplied values, invalid input, wrapper navigation, unknown codes, reset, compact layout and cleanup.')
            except Exception as exc:
                failures.append(exc)
                import traceback
                traceback.print_exc()
            finally:
                app.destroy()

        app.after(350, exercise)
        original_loop(app, *args, **kwargs)

    sys.argv = ['fw_editor.py', str(base)]
    with patch.object(tk.Tk, 'mainloop', loop), \
         patch.object(messagebox, 'showinfo'), \
         patch.object(messagebox, 'showerror', side_effect=lambda *args, **kwargs: errors.append(args)), \
         patch.object(messagebox, 'askyesno', return_value=True):
        fw.main()
    if failures:
        raise failures[0]
