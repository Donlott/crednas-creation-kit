"""Mount records share the Classes document; no second Job.bin export exists."""
import json
from tkinter import ttk, messagebox
import tkinter as tk
from fw_editor import EditableTable, DataError, LIST_TYPES, FORMATS, Job
from mount_catalog import variant_seeds

class MountTable(EditableTable):
    group_name='乗り物'; layout=(336,131); prefix='RID_'; filename='Job.bin'
    def __init__(self,owner):
        self.owner=owner; before=dict(owner.changes)
        super().__init__(owner.raw)
        owner.changes=before
    @property
    def changes(self):return self.owner.changes
    @changes.setter
    def changes(self,value):self.owner.changes=value
    def build(self):return self.owner.build()
    def set_pairs(self,row,pairs):
        if any(len(p)!=2 or not all(isinstance(s,str) and s.startswith('SID_') for s in p) for p in pairs):
            raise DataError('Each pair needs two SID_ skill references.')
        self.set(row,self.by_offset[0x70],[p[0] for p in pairs])
        self.set(row,self.by_offset[0x80],[p[1] for p in pairs])

LABELS={0x20:'Mount type code',0x28:'Name message key',0x30:'Description message key',0x38:'Appearance flags',
        0x48:'Variation reference',0x58:'Duplicate conversion mount',0x68:'Meat preference (raw)',
        0x69:'Fish preference (raw)',0x6a:'Plant preference (raw)',0x6b:'Taste code',0x6c:'Unique flag',
        0x6d:'Growth code (raw)',0x6e:'Value tier',0x6f:'Renown experience (raw)',
        0x70:'Normal skill pool — bond 3–4',0x80:'Upgraded skill pool — bond 5'}

def open_editor(app):
    existing=getattr(app,'mount_edit_window',None)
    if existing is not None and existing.winfo_exists():existing.lift();return existing
    owner=next((d for d in app.documents.values() if isinstance(d,Job)),None)
    if owner is None or owner.mounts is None:app.error('Open GameData containing the mount section of Job.bin first.');return
    window=MountEditor(app,owner);app.mount_edit_window=window;return window

class MountEditor(tk.Toplevel):
    def __init__(self,app,owner):
        super().__init__(app);self.app=app;self.owner=owner;self.doc=owner.mounts;self.current=None;self.inputs={}
        self.title("Credna's Creation Kit · Mounts");self.geometry('1180x800');self.minsize(900,620)
        self.protocol('WM_DELETE_WINDOW',self.close)
        bar=ttk.Frame(self,padding=8);bar.pack(fill='x')
        ttk.Label(bar,text='Mounts',style='Title.TLabel').pack(side='left')
        ttk.Label(bar,text='Job.bin · shared with Classes · changes use the main Save project / Export mod buttons').pack(side='left',padx=15)
        body=ttk.Panedwindow(self,orient='horizontal');body.pack(fill='both',expand=True,padx=8)
        left=ttk.Frame(body);right=ttk.Frame(body);body.add(left,weight=1);body.add(right,weight=5)
        self.search=tk.StringVar();entry=ttk.Entry(left,textvariable=self.search);entry.pack(fill='x',pady=4)
        self.list=ttk.Treeview(left,show='tree',selectmode='browse');self.list.pack(fill='both',expand=True)
        self.list.bind('<<TreeviewSelect>>',self.select);self.search.trace_add('write',lambda *_:self.filter())
        self.heading=ttk.Label(right,style='Title.TLabel');self.heading.pack(anchor='w',pady=5)
        self.tabs=ttk.Notebook(right);self.tabs.pack(fill='both',expand=True)
        bottom=ttk.Frame(self,padding=8);bottom.pack(fill='x')
        ttk.Button(bottom,text='Apply edits',command=self.apply).pack(side='left')
        ttk.Button(bottom,text='Reset mount',command=self.reset).pack(side='left',padx=6)
        ttk.Button(bottom,text='Close',command=self.close).pack(side='right')
        self.notice=tk.StringVar(value='Skill pools are alternatives, not multiple skills learned together. Unlock levels remain engine-defined.')
        ttk.Label(bottom,textvariable=self.notice,wraplength=800).pack(side='left',padx=8)
        self.filter();self.list.selection_set('RID_馬' if 'RID_馬' in self.doc.by_pid else self.doc.records[0].pid)
    def name(self,key):
        if not key:return '—'
        if key in self.app.names:return self.app.names[key]
        if key.startswith('SID_'):
            for d in self.app.documents.values():
                if d.prefix=='SID_' and key in d.by_pid:
                    r=d.by_pid[key];n=self.app.names.get(d.value(r,d.by_offset[0x20]),key)
                    suffix=d.value(r,d.by_offset[0x28]);return n+self.app.names.get(suffix,'+' if key.endswith('＋') else '')
        result=self.app.translator.resolve(key)
        return result.text if result.source!='Untranslated' else key
    def mount_name(self,r):return self.name(self.doc.value(r,self.doc.by_offset[0x28]))
    def filter(self):
        q=self.search.get().casefold();self.list.delete(*self.list.get_children())
        for r in self.doc.records:
            pools=self.doc.value(r,self.doc.by_offset[0x70])+self.doc.value(r,self.doc.by_offset[0x80])
            if q in (' '.join([r.pid,self.mount_name(r)]+[self.name(s) for s in pools])).casefold():
                self.list.insert('','end',iid=r.pid,text=self.mount_name(r))
    def page(self,title):
        from skill_ui import scroll_body
        frame=ttk.Frame(self.tabs);self.tabs.add(frame,text=title);body,bind=scroll_body(frame);self.after_idle(bind);return body
    def select(self,event=None):
        chosen=self.list.selection()
        if not chosen or self.current and chosen[0]==self.current.pid:return
        if not self.apply():
            if self.current and self.list.exists(self.current.pid):self.list.selection_set(self.current.pid)
            return
        self.current=self.doc.by_pid[chosen[0]];self.inputs={}
        for tab in self.tabs.tabs():self.nametowidget(tab).destroy()
        self.heading.configure(text=self.mount_name(self.current)+' · '+self.current.pid)
        overview=self.page('Overview');skills=self.page('Skill sets');stats=self.page('Stats');rewards=self.page('Level item draws')
        for f in self.doc.fields:
            if 0x90<=f.offset<0x100:continue
            parent=overview if f.offset<0x70 else skills if f.offset<0x90 else rewards
            label=LABELS.get(f.offset,f'Bond {1+(f.offset-0x100)//16} item-draw reference')
            row=ttk.Frame(parent);row.pack(fill='x',pady=3)
            ttk.Label(row,text=label,width=30).pack(side='left',anchor='n')
            value=self.doc.value(self.current,f)
            if f.kind in LIST_TYPES:
                widget=tk.Text(row,height=4,width=45,wrap='none');widget.insert('1.0','\n'.join(value))
            else:
                widget=ttk.Entry(row,width=42);widget.insert(0,str(value))
            widget.pack(side='left',fill='x',expand=True);self.inputs[f.offset]=(f,widget)
            ttk.Label(row,text=f'{f.kind} · 0x{f.offset:03X}',style='Hint.TLabel').pack(side='left',padx=6)
            if f.offset>=0x100:
                ttk.Button(row,text='Open draw',command=lambda w=widget:self.open_related('Shop & Loot',w.get().strip(),'Item.bin','loot')).pack(side='left')
        ttk.Label(rewards,text='References lead to Item.bin lottery collections. They are not guaranteed stat bonuses.\nChanging these references does not change bond thresholds.',wraplength=750).pack(anchor='w',pady=8)
        ttk.Label(stats,text='All ten native stat blocks are exposed. Their role/stacking is not fully verified; labels retain block numbers.',wraplength=760).grid(row=0,column=0,columnspan=11,sticky='w',pady=6)
        for j in range(10):ttk.Label(stats,text=f'Block {j+1}').grid(row=1,column=j+1,padx=3)
        names=['HP','Strength','Magic','Dexterity','Speed','Luck','Defense','Resistance','Charm','Sight','Movement']
        for i,name in enumerate(names):
            ttk.Label(stats,text=name).grid(row=i+2,column=0,sticky='w')
            for j in range(10):
                off=0x90+j*11+i;f=self.doc.by_offset[off];w=ttk.Entry(stats,width=4)
                w.insert(0,str(self.doc.value(self.current,f)));w.grid(row=i+2,column=j+1,padx=2,pady=2);self.inputs[off]=(f,w)
        self.skill_controls(skills)
        bond=self.page('Bond progression')
        ttk.Label(bond,text='Shared mount experience curve from Growth.bin. Values are incremental; cumulative thresholds are their running total.\nThese apply to all mount types. Starting bond and skill-unlock levels are not patched here.',wraplength=760).pack(anchor='w',pady=8)
        table=ttk.Treeview(bond,columns=('level','xp','total'),show='headings',height=6)
        for k,t in [('level','Bond level'),('xp','Required XP (increment)'),('total','Cumulative XP')]:table.heading(k,text=t);table.column(k,width=180)
        table.pack(fill='x')
        def refresh_bond():
            table.delete(*table.get_children())
            for owner in self.app.documents.values():
                view=getattr(owner,'views',{}).get('exp_curve')
                if view is None:continue
                for collection in view.collections:
                    if view.names[collection.pid]=='EID_乗り物レベル':
                        total=0
                        for r in view.rows_by_table[collection.pid]:
                            xp=view.value(r,view.by_offset[0x22]);total+=xp
                            table.insert('','end',values=(view.value(r,view.by_offset[0x20]),xp,total))
        ttk.Button(bond,text='Edit shared bond requirements',command=lambda:self.open_related('Progression & Difficulty','EID_乗り物レベル','Growth.bin','exp_curve')).pack(anchor='w',pady=6)
        ttk.Button(bond,text='Refresh curve',command=refresh_bond).pack(anchor='w')
        refresh_bond()
    def open_related(self,module,key,source,section):
        if self.apply():self.app.switch_module(module,record_id=key,source_file=source,section=section)
    def pools(self):return [[s.strip() for s in self.inputs[o][1].get('1.0','end').splitlines() if s.strip()] for o in (0x70,0x80)]
    def skill_controls(self,parent):
        ttk.Label(parent,text='Pair editor: equal-sized pools use matching positions. Both pools share one saved random roll.\nUnequal pools remain editable above; the preview below shows actual reachable pairs.',wraplength=760).pack(anchor='w',pady=6)
        self.pair_tree=ttk.Treeview(parent,columns=('normal','upgrade','seeds'),show='headings',height=6)
        for k,t,w in [('normal','Normal → bond 3–4',290),('upgrade','Upgrade → bond 5',290),('seeds','Seeds / 256',95)]:self.pair_tree.heading(k,text=t);self.pair_tree.column(k,width=w)
        self.pair_tree.pack(fill='x');self.pair_tree.bind('<<TreeviewSelect>>',self.pair_selected)
        self.skill_choices={}
        for d in self.app.documents.values():
            if d.prefix=='SID_':
                for r in d.records:self.skill_choices[f'{self.name(r.pid)} [{r.pid}]']=r.pid
        choices=sorted(self.skill_choices,key=str.casefold)
        self.first=ttk.Combobox(parent,values=choices);self.second=ttk.Combobox(parent,values=choices)
        self.first.pack(fill='x',pady=3);self.second.pack(fill='x',pady=3)
        for widget in (self.first,self.second):
            widget.bind('<KeyRelease>',lambda e,w=widget:w.configure(values=[x for x in choices if w.get().casefold() in x.casefold()]))
        bar=ttk.Frame(parent);bar.pack(fill='x',pady=4)
        for label,action in [('Add pair','add'),('Replace pair','replace'),('Remove pair','remove'),('Move up','up'),('Move down','down')]:ttk.Button(bar,text=label,command=lambda a=action:self.edit_pair(a)).pack(side='left',padx=2)
        ttk.Button(bar,text='Refresh preview',command=self.preview).pack(side='left',padx=2)
        self.preview()
    def pair_selected(self,event=None):
        a,b=self.pools();sel=self.pair_tree.selection()
        if len(a)==len(b) and sel and int(sel[0])<len(a):
            i=int(sel[0]);self.first.set(next((x for x,s in self.skill_choices.items() if s==a[i]),a[i]));self.second.set(next((x for x,s in self.skill_choices.items() if s==b[i]),b[i]))
    def edit_pair(self,action):
        try:
            a,b=self.pools()
            if len(a)!=len(b):raise DataError('Pair operations require equal pool lengths. Adjust the raw pools above first; no entries were discarded.')
            sel=self.pair_tree.selection();i=int(sel[0]) if sel else -1;pairs=list(zip(a,b))
            if action in ('add','replace'):
                pair=tuple(self.skill_choices.get(w.get(),w.get().strip()) for w in (self.first,self.second))
                self.validate_skills(list(pair))
                if action=='add':pairs.append(pair)
                elif i>=0:pairs[i]=pair
                else:raise DataError('Select a pair first.')
            elif i<0:raise DataError('Select a pair first.')
            elif action=='remove':pairs.pop(i)
            else:
                j=i+(-1 if action=='up' else 1)
                if 0<=j<len(pairs):pairs[i],pairs[j]=pairs[j],pairs[i]
            for column,off in enumerate((0x70,0x80)):
                w=self.inputs[off][1];w.delete('1.0','end');w.insert('1.0','\n'.join(p[column] for p in pairs))
            self.preview()
        except Exception as e:messagebox.showerror('Mount skill sets',str(e),parent=self)
    def validate_skills(self,values):
        known=set(self.skill_choices.values())
        for s in values:
            if not s.startswith('SID_'):raise DataError('Use a SID_ skill ID or select a named skill.')
            if known and s not in known:raise DataError('Skill is not present in the loaded Skill tables: '+s)
    def preview(self):
        from mount_skills import skill_roll
        a,b=self.pools();self.pair_tree.delete(*self.pair_tree.get_children())
        if len(a)==len(b):
            for i,(x,y) in enumerate(zip(a,b)):
                count=sum(skill_roll(s)%len(a)==i for s in range(256))
                self.pair_tree.insert('','end',iid=str(i),values=(self.name(x),self.name(y),count))
        else:
            for i,(x,y,seed) in enumerate(variant_seeds(a,b)):
                count=sum((a[skill_roll(s)%len(a)] if a else '',b[skill_roll(s)%len(b)] if b else '')==(x,y) for s in range(256))
                self.pair_tree.insert('','end',iid=str(i),values=(self.name(x),self.name(y),count))
    def apply(self):
        if self.current is None:return True
        before=dict(self.owner.changes)
        try:
            for f,w in self.inputs.values():
                raw=w.get('1.0','end').strip() if isinstance(w,tk.Text) else w.get().strip()
                value=[x.strip() for x in raw.splitlines() if x.strip()] if f.kind in LIST_TYPES else int(raw) if f.kind in FORMATS else raw
                if f.offset in (0x70,0x80):self.validate_skills(value)
                self.doc.set(self.current,f,value)
            self.notice.set('Mount edits applied. Save project / Export mod in the main window. Refresh Buyable mounts after changing skills.')
            return True
        except Exception as e:self.owner.changes=before;messagebox.showerror('Mount edits',str(e),parent=self);return False
    def reset(self):
        if self.current is None:return
        if not messagebox.askyesno('Reset mount','Restore this mount to its original source values?',parent=self):return
        pid=self.current.pid
        for key in list(self.owner.changes):
            if key[0]==pid:self.owner.changes.pop(key)
        self.current=None;self.select()
    def close(self):
        if self.apply():self.destroy()
