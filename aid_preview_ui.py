"""AID asset selection in Tk; offline visual rendering in the local browser."""
import importlib.util
import json
from pathlib import Path
import queue
import tempfile
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import webbrowser

from aid_media import AssetSource, choices, make_payload, suggested
from media_binary import AssetError
from visual_viewer import viewer_html


def build_tab(app, parent, aid):
    available = choices(app.asset_index, aid)
    initial = suggested(available)
    body = ttk.Frame(parent, padding=10)
    body.pack(fill='both', expand=True)
    ttk.Label(body, text='Preview local models, a static portrait and voice clips. Candidates come from appearance references; selecting them does not edit your project.',
              wraplength=620, style='Hint.TLabel').pack(fill='x', pady=(0, 8))
    folder = ttk.Frame(body)
    folder.pack(fill='x')
    folder_text = tk.StringVar(value='Choose the extracted romfs folder containing the visual/audio assets.')
    label = ttk.Label(folder, textvariable=folder_text, wraplength=460)
    label.pack(side='left', fill='x', expand=True)
    state = {'source': None, 'busy': False, 'poll': None, 'alive': True}
    cancelled = threading.Event()
    updates = queue.Queue()
    status = tk.StringVar(value='3D preview opens in your browser and works offline. Original files stay unchanged.')

    def set_source(path, remember=False):
        source = AssetSource(path)
        state['source'] = source
        folder_text.set(str(source.root))
        if remember:
            app.remember_paths(last_assets=str(source.root))
        return source

    def choose_folder():
        path = filedialog.askdirectory(title='Choose extracted romfs assets',
                                       initialdir=app.preferences.initial_dir('last_assets'), parent=app)
        if path:
            try:
                set_source(path, True)
            except (AssetError, OSError) as exc:
                app.error(exc)

    ttk.Button(folder, text='Locate assets…', command=choose_folder).pack(side='right', padx=(6, 0))
    guesses = [app.preferences.values.get('last_assets'), app.data_directory]
    for path in guesses:
        if path:
            try:
                set_source(path)
                break
            except (AssetError, OSError):
                pass
    form = ttk.LabelFrame(body, text='Preview components', padding=8)
    form.pack(fill='x', pady=10)
    controls = {}
    for row, (key, title) in enumerate((('body', 'Body model'), ('head', 'Head model'), ('hair', 'Hair model'),
                                        ('portrait', 'Portrait ID'), ('voice', 'Voice set'))):
        ttk.Label(form, text=title, width=15).grid(row=row, column=0, sticky='w', pady=3)
        variable = tk.StringVar(value=initial[key])
        widget = ttk.Combobox(form, textvariable=variable, values=[''] + available[key], width=35)
        widget.grid(row=row, column=1, sticky='ew', pady=3)
        controls[key] = variable
    form.columnconfigure(1, weight=1)
    language = tk.StringVar(value='English')
    ttk.Label(form, text='Voice language').grid(row=5, column=0, sticky='w', pady=3)
    voice_options = ttk.Frame(form)
    voice_options.grid(row=5, column=1, sticky='ew')
    ttk.Combobox(voice_options, values=('English', 'Japanese'), textvariable=language, state='readonly', width=12).pack(side='left')
    ttk.Label(voice_options, text='Clip filter').pack(side='left', padx=(12, 5))
    voice_filter = tk.StringVar()
    ttk.Entry(voice_options, textvariable=voice_filter, width=15).pack(side='left', fill='x', expand=True)
    include = tk.BooleanVar(value=True)
    ttk.Checkbutton(form, text='Include voice previews (up to 100 clips)', variable=include).grid(row=6, column=0, columnspan=2, sticky='w', pady=(5, 0))
    refs = ttk.LabelFrame(body, text='Referenced alternatives · class / outfit / story rules are not evaluated', padding=6)
    refs.pack(fill='both', expand=True)
    listing = ttk.Treeview(refs, columns=('source', 'body', 'head', 'hair', 'condition'), show='headings', height=4)
    for key, title, width in (('source', 'Source / row', 150), ('body', 'Body', 100), ('head', 'Head', 85), ('hair', 'Hair', 85), ('condition', 'Condition / label', 180)):
        listing.heading(key, text=title)
        listing.column(key, width=width, minwidth=60)
    scrollbar = ttk.Scrollbar(refs, command=listing.yview)
    listing.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side='right', fill='y')
    listing.pack(fill='both', expand=True)
    for i, row in enumerate(available['references']):
        summary = row['label'] or ' / '.join(', '.join(app.translator.resolve(text).text for text in group)
                                            for group in row['conditions'])
        listing.insert('', 'end', iid=str(i), values=(f'{row["source"]} #{row["row"]}',
                                                    *(row['models'].get(key, '') for key in ('body', 'head', 'hair')), summary))
    condition_text = tk.StringVar(value='Select a reference row to inspect its conditions, then use its components if wanted.')
    ttk.Label(body, textvariable=condition_text, style='Hint.TLabel', wraplength=620).pack(fill='x', pady=5)

    def selected(event=None):
        if listing.selection():
            row = available['references'][int(listing.selection()[0])]
            raw = row['label'] or json.dumps(row['conditions'], ensure_ascii=False)
            condition_text.set((row['source'] + ' · ' + raw)[:450])

    def use_row(event=None):
        if listing.selection():
            row = available['references'][int(listing.selection()[0])]
            for key, value in {**row['models'], **row['media']}.items():
                if value:
                    controls[key].set(value)

    listing.bind('<<TreeviewSelect>>', selected)
    listing.bind('<Double-1>', use_row)
    buttons = ttk.Frame(body)
    buttons.pack(fill='x', pady=(3, 6))
    ttk.Button(buttons, text='Use components from selected row', command=use_row).pack(side='left')

    def setup():
        text = ('Choose your extracted romfs folder with Character, UI/Face and Sound assets.\n\n'
                'The visual viewer opens locally in a browser with WebGL enabled. It needs no internet connection. '
                'Model previews use the static bind pose and basic materials. Portraits use the default-skin setup pose; animations and constraints are not simulated.\n\n'
                'Texture and portrait decoding require texture2ddecoder, included in Windows builds made with the viewer dependencies. '
                'Linux/source setup is explained in docs/Asset-previews.md. Without it, untextured models and voice playback remain available.\n\n'
                'Generated previews contain your selected assets and stay in temporary local files while CCK is open. They are never included in mod exports.')
        messagebox.showinfo('Asset preview setup', text, parent=app)

    ttk.Button(buttons, text='Preview setup…', command=setup).pack(side='right')
    action = ttk.Frame(body)
    action.pack(fill='x', pady=(2, 4))
    progress = ttk.Progressbar(action, mode='indeterminate')
    progress.pack(side='left', fill='x', expand=True, padx=(0, 8))
    open_button = ttk.Button(action, text='Open visual viewer', style='Accent.TButton')
    open_button.pack(side='right')
    ttk.Label(body, textvariable=status, wraplength=620, style='Hint.TLabel').pack(fill='x')
    if importlib.util.find_spec('texture2ddecoder') is None:
        status.set('Texture decoder is not installed. Untextured 3D and voices work; see Preview setup for textures and portraits.')

    def finish():
        state['busy'] = False
        progress.stop()
        open_button.configure(state='normal')

    def poll():
        state['poll'] = None
        if not state['alive']:
            return
        try:
            while True:
                kind, value = updates.get_nowait()
                if kind == 'progress':
                    status.set(value)
                elif kind == 'error':
                    finish()
                    status.set('Preview could not be prepared.')
                    app.error(value)
                    return
                else:
                    finish()
                    if not hasattr(app, 'asset_preview_files'):
                        app.asset_preview_files = []

                        def cleanup(event):
                            if event.widget is app:
                                for temporary in app.asset_preview_files:
                                    temporary.cleanup()
                        app.bind('<Destroy>', cleanup, add='+')
                    temporary = tempfile.TemporaryDirectory(prefix='cck-asset-preview-')
                    app.asset_preview_files.append(temporary)
                    while len(app.asset_preview_files) > 3:
                        app.asset_preview_files.pop(0).cleanup()
                    path = Path(temporary.name) / 'viewer.html'
                    path.write_text(value, encoding='utf8')
                    app.asset_preview_path = path
                    opened = webbrowser.open(path.as_uri())
                    status.set('Visual viewer opened in your browser.' if opened else 'Preview prepared at ' + str(path))
                    return
        except queue.Empty:
            pass
        state['poll'] = app.after(100, poll)

    def open_viewer():
        if state['busy']:
            return
        source = state['source']
        if source is None:
            choose_folder()
            source = state['source']
            if source is None:
                return
        selection = {key: value.get() for key, value in controls.items()}
        title = app.heading.get() + ' · ' + aid
        selected_language = 'EN' if language.get() == 'English' else 'JP'
        selected_filter = voice_filter.get()
        with_voices = include.get()
        state['busy'] = True
        cancelled.clear()
        open_button.configure(state='disabled')
        progress.start(15)
        status.set('Preparing local preview…')

        def worker():
            try:
                payload = make_payload(source, selection, title, language=selected_language,
                                       include_voices=with_voices,
                                       voice_filter=selected_filter,
                                       progress=lambda text: updates.put(('progress', text)),
                                       cancelled=cancelled.is_set)
                page = viewer_html(payload)
                if len(page) > 128 * 1024 * 1024:
                    raise AssetError('Preview exceeds 128 MiB. Try fewer components or disable voice previews.')
                if not cancelled.is_set():
                    updates.put(('result', page))
            except Exception as exc:
                if not cancelled.is_set():
                    updates.put(('error', str(exc)))
        threading.Thread(target=worker, daemon=True).start()
        state['poll'] = app.after(100, poll)

    def destroyed(event):
        if event.widget is body:
            state['alive'] = False
            cancelled.set()
            if state['poll'] is not None:
                app.after_cancel(state['poll'])
                state['poll'] = None
    body.bind('<Destroy>', destroyed, add='+')
    open_button.configure(command=open_viewer)
    app.aid_media_controls = controls
    app.aid_media_open = open_viewer
    app.aid_media_set_source = set_source
    app.aid_media_status = status
    app.aid_media_state = state
    app.aid_media_button = open_button
