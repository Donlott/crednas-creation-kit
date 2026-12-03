"""Optional real-asset GUI check; no browser is launched and no game data saved."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from tkinter import messagebox
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fw_editor as fw

base = Path(os.environ['FW_GAME_DATA'])
english = Path(os.environ['FW_MESSAGES'])
assets = Path(os.environ['FW_PREVIEW_ASSETS'])
original_loop = tk.Tk.mainloop
failures, errors, generated = [], [], []

with tempfile.TemporaryDirectory() as temporary:
    os.environ['FW_EDITOR_CONFIG'] = str(Path(temporary) / 'config')

    def loop(app, *args, **kwargs):
        def exercise():
            try:
                app.read_names(english)
                assert app.switch_module('AIDs')
                assert app.select_aid('AID_マジーデ')
                app.update()
                before = app.session_state()
                hashes = {p: hashlib.sha256(p.read_bytes()).digest() for p in assets.rglob('*') if p.is_file()}
                assert app.notebook.tab(app.notebook.tabs()[-1], 'text') == 'Visual preview'
                app.notebook.select(app.notebook.tabs()[-1])
                app.aid_media_set_source(assets, True)
                assert app.preferences.values['last_assets'] == str(assets.resolve())
                assert fw.RecentPaths(app.preferences.path).values['last_assets'] == str(assets.resolve())
                for key, value in {'body': 'CD_095', 'head': 'HD_095', 'hair': 'HR_095',
                                   'portrait': '095', 'voice': 'Maj0'}.items():
                    app.aid_media_controls[key].set(value)
                app.aid_media_open()
                deadline = time.monotonic() + 90
                while app.aid_media_state['busy'] and time.monotonic() < deadline:
                    app.update()
                    time.sleep(.02)
                assert not app.aid_media_state['busy'], 'Preview worker did not finish'
                assert not errors, errors
                path = app.asset_preview_path
                generated.append(path)
                assert path.is_file() and path.stat().st_size > 10000
                assert app.session_state() == before
                assert hashes == {p: hashlib.sha256(p.read_bytes()).digest() for p in hashes}
                output = Path(os.environ.get('FW_PREVIEW_DIR', temporary)); output.mkdir(parents=True, exist_ok=True)
                (output / 'viewer.html').write_bytes(path.read_bytes())
                app.geometry('1180x780'); app.update()
                subprocess.run(['import', '-display', os.environ['DISPLAY'], '-window', str(app.winfo_id()),
                                str(output / 'aid-preview-controls.png')], check=True)
                app.geometry('1000x680'); app.update()
                assert app.notebook.winfo_rootx() + app.notebook.winfo_width() <= app.winfo_rootx() + app.winfo_width()
                button=app.aid_media_button
                assert button.winfo_viewable()
                assert button.winfo_rooty()+button.winfo_height() <= app.notebook.winfo_rooty()+app.notebook.winfo_height()
                # Leaving the AID cancels its pending job and preserves the preview tab.
                old = app.aid_media_state
                app.aid_media_open()
                assert app.select_aid('AID_ディートリヒ')
                app.update()
                assert not old['alive'] and not app.aid_media_state['busy']
                assert app.notebook.tab(app.notebook.select(), 'text') == 'Visual preview'
                assert app.switch_module('Characters', 'PID_マジーデ')
                app.update()
                assert not errors, errors
                print('PASS: AID preview controls, saved asset path, background preparation, source/project immutability, cancellation and small-window layout.')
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
         patch.object(messagebox, 'showerror', side_effect=lambda *a, **k: errors.append(a)), \
         patch.object(messagebox, 'askyesno', return_value=True), \
         patch('aid_preview_ui.webbrowser.open', return_value=True) as opened:
        fw.main()
    if failures:
        raise failures[0]
    assert opened.call_count == 1, opened.call_count
    assert all(not path.exists() for path in generated), 'Temporary preview was not cleaned up'
