"""Searchable text workspace with protected controls and a read-only comparison bank."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from branding import APP_NAME
from text_data import MessageDocument,MessageBank,discover,references,TOKEN,LIMIT,LANGUAGE


def open_editor(app,selected='',index=0):
    existing=getattr(app,'text_window',None)
    if existing and existing.winfo_exists():existing.lift();return existing
    if not app.apply(True):return
    editor=TextEditor(app);app.text_window=editor
    editor.refresh_workspace(selected,index)
    if not editor.banks:
        candidates=[app.names_directory]
        if app.data_directory:candidates.extend([Path(app.data_directory).parent/'Msg',Path(app.data_directory)/'Msg'])
        previous=app.preferences.values.get('last_text')
        if previous:candidates.append(Path(previous))
        root=next((Path(p) for p in candidates if p and Path(p).exists()),None)
        if root:editor.load_path(root)
    elif editor.restore_comparison and Path(editor.restore_comparison).is_dir():
        comparison=editor.restore_comparison;editor.restore_comparison=None;editor.load_path(comparison,True)
    return editor


def restore_workspace(app,documents,sources,base):
    """Reopen a text-only project without requiring unrelated GameData tables."""
    if not app.apply(True):return False
    if app.documents and app.session_state()!=app.saved_state and not messagebox.askyesno('Open project','Replace current edits with this text project?',parent=app):return False
    existing=getattr(app,'text_window',None)
    if existing and existing.winfo_exists():existing.destroy()
    app.text_window=None;app.clear_previews();app.widgets={};app.current=None;app.doc=None
    app.source=None;app.learning_row=None;app.asset_index=None;app.current_aid=None;app.current_aid_source=None
    app.skill_index=None;app.item_index=None;app.battle_links=[];app.active_module='Characters';app.module.set('Characters')
    for name in ('aid','skill','item','support','appearance','profile','facility','shop','deployment','expanded','event'):
        getattr(app,name+'_controls').pack_forget()
    for name in ('copy_aid_button','copy_skill_button','copy_item_button','readonly_hint'):getattr(app,name).pack_forget()
    for tab in app.notebook.tabs():app.nametowidget(tab).destroy()
    for row in app.tree.get_children():app.tree.delete(row)
    app.documents=documents;app.sources=sources;app.data_directory=Path(base).resolve();app.project_path=None
    app.refresh_base_mode()
    app.names={};app.base_names={};app.names_directory=None;app.catalog={};app.suggestion_cache.clear()
    app.heading.set('Text project');app.details.set('Use Tools → Text editor to edit messages.');app.count_label.configure(text='Text workspace')
    app.path_label.configure(text='Original message banks stay unchanged. Export writes edited banks to a separate mod.')
    app.translation_status.set('Text workspace');app.search.set('')
    app.rebuild_translator();app.saved_state=app.session_state()
    return True


class TextEditor(tk.Toplevel):
    PAGE=250
    def __init__(self,app):
        super().__init__(app);self.app=app;self.banks={};self.comparison={};self.doc=None;self.index=None
        self.results=[];self.page=0;self.loading=False;self.pending=None;self.filter_job=None;self.selecting=False;self.filling=False
        self.restore_comparison=app.preferences.values.get('last_text_comparison')
        self.title(APP_NAME+' · Dialogue & text editor');self.geometry('1320x940');self.minsize(1000,760)
        self.transient(app);self.grab_set();self.protocol('WM_DELETE_WINDOW',self.close)
        self.query=tk.StringVar();self.source=tk.StringVar(value='All banks');self.modified=tk.BooleanVar();self.language=tk.StringVar(value='USen')
        self.notice=tk.StringVar(value='Open a message folder, or an individual MSBT bank.');self.heading=tk.StringVar(value='Select a message')
        self.details=tk.StringVar();self.count=tk.StringVar();self.context=tk.StringVar(value='Comparison: none')
        bar=ttk.Frame(self,padding=7);bar.pack(fill='x')
        for title,command in [('Open folder…',self.open_folder),('Open file…',self.open_file),('Compare folder…',self.open_comparison)]:
            ttk.Button(bar,text=title,command=command).pack(side='left',padx=(0,4))
        ttk.Label(bar,text='Language').pack(side='left',padx=(5,3))
        ttk.Combobox(bar,textvariable=self.language,values=('USen','JPja'),width=6).pack(side='left')
        ttk.Button(bar,text='Save project…',command=lambda:self.action(app.save_project)).pack(side='right',padx=4)
        ttk.Button(bar,text='Export mod…',command=lambda:self.action(app.export)).pack(side='right')
        ttk.Button(bar,text='Open project…',command=lambda:self.action(app.load_project)).pack(side='right')
        filters=ttk.Frame(self,padding=(7,0,7,5));filters.pack(fill='x')
        ttk.Label(filters,text='Find').pack(side='left',padx=(0,5))
        self.search=ttk.Entry(filters,textvariable=self.query);self.search.pack(side='left',fill='x',expand=True)
        self.source_choice=ttk.Combobox(filters,textvariable=self.source,state='readonly',width=36);self.source_choice.pack(side='left',padx=6)
        ttk.Checkbutton(filters,text='Edited only',variable=self.modified,command=self.filter).pack(side='left')
        panes=ttk.Panedwindow(self,orient='horizontal');panes.pack(fill='both',expand=True,padx=7)
        left=ttk.Frame(panes,width=360);right=ttk.Frame(panes);panes.add(left,weight=1);panes.add(right,weight=3)
        self.tree=ttk.Treeview(left,columns=('id','speaker','text','bank'),show='headings',selectmode='browse',height=17)
        self.tree.heading('speaker',text='Speaker');self.tree.column('speaker',width=100,minwidth=60)
        self.tree.heading('id',text='Message ID');self.tree.heading('text',text='Text')
        self.tree.heading('bank',text='Bank');self.tree.column('bank',width=90,minwidth=55)
        self.tree.column('id',width=160,minwidth=100);self.tree.column('text',width=130,minwidth=65)
        scroll=ttk.Scrollbar(left,orient='vertical',command=self.tree.yview);self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');self.tree.pack(fill='both',expand=True)
        self.tree.tag_configure('edited',foreground='#145868',background='#e7f2ef')
        self.tree.bind('<<TreeviewSelect>>',self.select)
        pager=ttk.Frame(left);pager.pack(fill='x',pady=4)
        ttk.Button(pager,text='‹ Previous',command=lambda:self.turn(-1)).pack(side='left')
        ttk.Button(pager,text='Next ›',command=lambda:self.turn(1)).pack(side='right')
        ttk.Label(pager,textvariable=self.count,style='Hint.TLabel').pack(side='left',padx=5)
        heading=ttk.Label(right,textvariable=self.heading,font=('DejaVu Sans',11,'bold'),wraplength=730);heading.pack(anchor='w',padx=7)
        details=ttk.Label(right,textvariable=self.details,style='Hint.TLabel',wraplength=730);details.pack(anchor='w',padx=7,pady=(2,5))
        right.bind('<Configure>',lambda e:(heading.configure(wraplength=max(200,e.width-14)),details.configure(wraplength=max(200,e.width-14))))
        ttk.Label(right,text='Edited text · keep the highlighted control markers in order',style='Hint.TLabel').pack(anchor='w',padx=7)
        self.editor=self.text(right,height=4);self.editor.tag_configure('control',background='#f5dfad',foreground='#634c17')
        self.editor.bind('<<Modified>>',self.changed)
        actions=ttk.Frame(right,padding=(5,4));actions.pack(fill='x')
        ttk.Button(actions,text='Apply dialogue',command=self.apply_and_filter,style='Accent.TButton').pack(side='left')
        ttk.Button(actions,text='Reset message',command=self.reset).pack(side='left',padx=5)
        ttk.Button(actions,text='Find references',command=self.find_references).pack(side='left')
        self.tabs=ttk.Notebook(right);self.tabs.pack(fill='both',expand=True,padx=6,pady=(0,4))
        from dialogue_ui import DialogueView
        self.dialogue=DialogueView(self);self.tabs.add(self.dialogue,text='Dialogue')
        original=ttk.Frame(self.tabs);compare=ttk.Frame(self.tabs);preview=ttk.Frame(self.tabs);usage=ttk.Frame(self.tabs);controls=ttk.Frame(self.tabs)
        self.usage_tab=usage
        for frame,title in [(original,'Original'),(compare,'Comparison'),(preview,'Text preview'),(usage,'References'),(controls,'Controls')]:self.tabs.add(frame,text=title)
        self.original=self.text(original,readonly=True);self.other=self.text(compare,readonly=True)
        self.preview=self.text(preview,readonly=True);self.usage=self.text(usage,readonly=True);self.control_details=self.text(controls,readonly=True)
        ttk.Label(self,textvariable=self.context,style='Hint.TLabel',padding=(8,2)).pack(fill='x')
        ttk.Label(self,textvariable=self.notice,padding=(8,6),wraplength=1190,relief='sunken').pack(fill='x')
        self.query.trace_add('write',lambda *_:self.queue_filter());self.source_choice.bind('<<ComboboxSelected>>',lambda _:self.filter())
        self.bind('<Control-s>',lambda _:self.action(app.save_project));self.bind('<Control-f>',lambda _:self.search.focus_set())
        self.after_idle(lambda:panes.sashpos(0,355))

    def text(self,parent,height=7,readonly=False):
        frame=ttk.Frame(parent);frame.pack(fill='both',expand=True,padx=6,pady=3)
        box=tk.Text(frame,height=height,width=35,wrap='word',undo=not readonly,font=('DejaVu Sans',10),padx=7,pady=6)
        scroll=ttk.Scrollbar(frame,orient='vertical',command=box.yview);box.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y');box.pack(fill='both',expand=True)
        if readonly:box.configure(state='disabled')
        return box

    @staticmethod
    def put(box,value):
        disabled=str(box.cget('state'))=='disabled'
        box.configure(state='normal');box.delete('1.0','end');box.insert('1.0',value)
        if disabled:box.configure(state='disabled')

    def dirty(self):return self.doc is not None and (self.editor.get('1.0','end-1c')!=self.doc.value_at(self.index) or self.dialogue.dirty())

    def changed(self,event=None):
        if not self.editor.edit_modified():return
        self.editor.edit_modified(False)
        self.editor.tag_remove('control','1.0','end')
        text=self.editor.get('1.0','end-1c')
        cursor='1.0'
        for m in TOKEN.finditer(text):
            start=self.editor.search(m.group(),cursor,stopindex='end',exact=True)
            if start:
                end=self.editor.index(f'{start}+{len(m.group())}c');self.editor.tag_add('control',start,end);cursor=end
        self.put(self.preview,MessageBank.plain(text))
        if not self.filling and self.doc:self.notice.set('Unapplied text · Apply text, save a project or export to keep it.')

    def apply(self):
        if self.doc is None:return True
        if not self.dirty():return True
        try:
            key=next((k for k,d in self.app.documents.items() if d.filename==self.doc.filename),'Text · '+self.doc.filename)
            if key in self.app.documents and self.app.documents[key] is not self.doc:raise ValueError('This message bank was replaced. Reopen Text Editor before editing.')
            self.doc.set_entry(self.index,self.editor.get('1.0','end-1c'),self.dialogue.values())
            self.app.documents[key]=self.doc;self.app.sources[key]=self.doc.source_path
            if self.app.data_directory is None:self.app.data_directory=self.doc.source_path.parent
            self.app.suggestion_cache.clear();self.app.rebuild_translator()
            self.dialogue.show(self.doc,self.index)
            self.notice.set('Dialogue applied to the project. Original files stay unchanged.');return True
        except Exception as exc:self.notice.set(str(exc));return False

    def apply_and_filter(self):
        if self.apply():self.filter()

    def reset(self):
        if self.doc is None:return
        self.doc.reset(self.index);self.show(self.doc,self.index)
        self.app.suggestion_cache.clear();self.app.rebuild_translator();self.filter();self.notice.set('Message restored to its original text and controls.')

    def action(self,command):
        if self.loading:self.notice.set('Wait for message loading to finish.');return
        if self.apply():command()

    def refresh_workspace(self,selected='',index=0):
        for doc in self.app.documents.values():
            if isinstance(doc,MessageDocument):self.banks[doc.filename]=doc
        if self.doc:
            replacement=next((d for d in self.app.documents.values() if d.filename==self.doc.filename),None)
            if replacement:self.doc=replacement;self.show(replacement,self.index)
        self.source_choice.configure(values=['All banks',*sorted(self.banks)])
        self.filter()
        if selected in self.banks:self.show(self.banks[selected],min(index,self.banks[selected].bank.count-1))
        elif self.doc is None and self.banks:
            first=next((d for d in self.banks.values() if d.bank.count),None)
            if first:self.show(first,0)

    def open_folder(self):
        if not self.apply():return
        path=filedialog.askdirectory(title='Choose Msg, a language folder, or a folder of MSBT files',initialdir=self.app.preferences.initial_dir('last_text'),parent=self)
        if path:self.load_path(path)

    def open_file(self):
        if not self.apply():return
        path=filedialog.askopenfilename(title='Open original MSBT bank',filetypes=[('MSBT banks','*.msbt *.msbt.zst'),('All files','*')],initialdir=self.app.preferences.initial_dir('last_text'),parent=self)
        if path:self.load_path(path)

    def open_comparison(self):
        path=filedialog.askdirectory(title='Choose the Japanese or other comparison-language folder',initialdir=self.app.preferences.initial_dir('last_text_comparison'),parent=self)
        if path:self.load_path(path,True)

    def load_path(self,path,comparison=False):
        if self.loading:return
        try:paths=discover(path,self.language.get())
        except Exception as exc:self.notice.set(str(exc));return
        if not paths:self.notice.set('No .msbt or .msbt.zst banks found.');return
        self.loading=True;staged={};failures=[];position=0
        def batch():
            nonlocal position
            self.pending=None
            for source,filename in paths[position:position+12]:
                try:
                    if source.stat().st_size>LIMIT:raise ValueError('Bank exceeds 64 MiB.')
                    existing=next((d for d in self.app.documents.values() if d.filename==filename),None) if not comparison else None
                    doc=MessageDocument(source.read_bytes(),filename,source)
                    old=(self.banks.get(filename) or existing) if not comparison else None
                    if old and old.fingerprint!=doc.fingerprint:raise ValueError('A different source is already loaded for '+filename)
                    staged[filename]=existing or old or doc
                except Exception as exc:failures.append((source,str(exc)))
            position+=12;self.notice.set(f'Loading messages: {min(position,len(paths))} / {len(paths)} banks…')
            if position<len(paths):self.pending=self.after(1,batch);return
            self.loading=False
            if comparison:
                self.comparison=staged;self.context.set('Comparison: '+str(path));self.app.remember_paths(last_text_comparison=str(Path(path).resolve()))
                if self.doc:self.show(self.doc,self.index)
            else:
                self.banks.update(staged);self.refresh_workspace();self.app.remember_paths(last_text=str(Path(path).resolve()))
            self.notice.set(f'Loaded {len(staged):,} banks · {sum(d.bank.count for d in staged.values()):,} messages'+(f' · {len(failures)} banks skipped (see loading report)' if failures else ''))
            self.loading_report=failures
            if failures:
                self.put(self.usage,'Loading report\n\n'+'\n\n'.join(str(p)+'\n'+e for p,e in failures));self.tabs.select(self.usage_tab)
            if not comparison and self.restore_comparison:
                previous=self.restore_comparison;self.restore_comparison=None
                if Path(previous).is_dir():self.load_path(previous,True)
        self.pending=self.after(1,batch)

    def queue_filter(self):
        if self.filter_job:self.after_cancel(self.filter_job)
        self.filter_job=self.after(150,self.filter)

    def filter(self):
        self.filter_job=None;query=self.query.get().casefold();source=self.source.get();rows=[]
        if self.banks:self.dialogue.resolve_names(self.doc or next(iter(self.banks.values())))
        from dialogue_data import speaker
        for filename,doc in sorted(self.banks.items()):
            if source not in ('All banks',filename):continue
            for i,names in enumerate(doc.bank.names):
                if self.modified.get() and not doc.edited_at(i):continue
                label=' / '.join(names) if names else f'#{i}'
                text=doc.bank.plain(doc.value_at(i)) if i in doc.changes else doc.bank.plains[i]
                attributes=doc.attributes_at(i)
                if query and query not in (filename+' '+label+' '+text+' '+speaker(attributes,self.dialogue.names,self.dialogue.actors)+' '+' '.join(str(v) for v in attributes.values())).casefold():continue
                rows.append((filename,i,label,text))
        self.results=rows;self.page=min(self.page,max(0,(len(rows)-1)//self.PAGE));self.render()

    def turn(self,amount):
        self.page=max(0,min(self.page+amount,max(0,(len(self.results)-1)//self.PAGE)));self.render()

    def render(self):
        self.selecting=True
        for child in self.tree.get_children():self.tree.delete(child)
        start=self.page*self.PAGE
        for n,(filename,i,label,text) in enumerate(self.results[start:start+self.PAGE],start):
            bank=Path(filename).name.removesuffix('.msbt.zst')+' · '+self.banks[filename].language
            from dialogue_data import speaker
            who=speaker(self.banks[filename].attributes_at(i),self.dialogue.names,self.dialogue.actors)
            self.tree.insert('','end',iid=str(n),values=(label,who,text.replace('\n',' ↵ ')[:180],bank),tags=('edited',) if self.banks[filename].edited_at(i) else ())
        self.count.set(f'{len(self.results):,} · {self.page+1}/{max(1,(len(self.results)+self.PAGE-1)//self.PAGE)}')
        self.selecting=False

    def select(self,event=None):
        selection=self.tree.selection()
        if self.selecting or not selection:return
        filename,i,_,_=self.results[int(selection[0])]
        if self.doc is self.banks[filename] and self.index==i:return
        if not self.apply():return
        self.show(self.banks[filename],i)

    def show(self,doc,index):
        if index is None or index<0 or index>=doc.bank.count:return
        self.doc=doc;self.index=index;self.filling=True
        self.heading.set(' / '.join(doc.bank.names[index]) or f'Message #{index}')
        self.details.set(f'{doc.filename} · index {index} · {len(doc.bank.controls[index])} protected controls')
        self.put(self.editor,doc.value_at(index));self.editor.edit_modified(True);self.changed();self.editor.edit_reset();self.filling=False
        self.put(self.original,doc.bank.texts[index]);self.put(self.preview,doc.bank.plain(doc.value_at(index)))
        relative='/'.join(doc.filename.split('/')[2:]);candidates=[d for d in self.comparison.values() if '/'.join(d.filename.split('/')[2:])==relative]
        other=candidates[0] if candidates else None
        aliases=doc.bank.names[index];other_index=next((other.bank.labels[k] for k in aliases if k in other.bank.labels),None) if other else None
        self.put(self.other,other.value_at(other_index) if other is not None and other_index is not None else 'No matching message in the comparison folder. Entries are matched by message ID, not row number.')
        self.put(self.usage,'Choose Find references to search current loaded tables and scripts for this message ID.')
        self.put(self.control_details,'\n\n'.join(c.marker+' · '+c.summary+'\nBytes: '+c.raw.hex(' ') for c in doc.bank.controls[index]) or 'No control codes in this message.')
        self.dialogue.show(doc,index)

    def find_references(self):
        if self.doc is None:return
        rows=[]
        for label in self.doc.bank.names[self.index]:rows.extend(references(self.app.documents,label))
        self.put(self.usage,'\n\n'.join(f'{filename}\n{module} · {record}\n{field}' for filename,module,record,field in rows) or 'No direct references found in currently loaded tables/scripts. Dialogue can also be selected by engine conventions or scripts that are not loaded.')
        self.tabs.select(self.usage_tab)

    def close(self):
        if not self.apply():return
        self.destroy()

    def destroy(self):
        for job in (self.pending,self.filter_job):
            if job:
                try:self.after_cancel(job)
                except tk.TclError:pass
        if getattr(self.app,'text_window',None) is self:self.app.text_window=None
        super().destroy()
