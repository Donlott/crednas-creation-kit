"""Speaker-aware conversation workspace for the existing lossless text editor."""
import tkinter as tk
from tkinter import ttk

from dialogue_data import (COMMANDS, EXPRESSIONS, FIELD_TITLES, commands,
                           enum_choices, replace_command, scene_key, speaker)


class DialogueView(ttk.Frame):
    def __init__(self, owner):
        super().__init__(owner.tabs)
        self.owner = owner
        self.doc = None
        self.index = None
        self.filling = False
        self.variables = {}
        self.raw_boxes = {}
        self.original_values = {}
        self.command_rows = {}
        self.argument_vars = []
        self.argument_maps = []
        self.property_maps = {}
        self.actors = {}
        self.actor_signature = None
        self.names = {}
        self.enums = {}
        self.scene = tk.StringVar()
        self.info = tk.StringVar()
        self.speaker_name = tk.StringVar()
        self.raw_line = tk.StringVar()
        top = ttk.Frame(self); top.pack(fill='x', padx=6, pady=4)
        ttk.Label(top, text='Scene').pack(side='left')
        self.scene_choice = ttk.Combobox(top, textvariable=self.scene, state='readonly', width=38)
        self.scene_choice.pack(side='left', fill='x', expand=True, padx=5)
        self.scene_choice.bind('<<ComboboxSelected>>', self.change_scene)
        ttk.Button(top, text='‹ Line', command=lambda: self.step(-1)).pack(side='left')
        ttk.Button(top, text='Line ›', command=lambda: self.step(1)).pack(side='left', padx=4)
        conversation_frame=ttk.Frame(self)
        self.conversation = ttk.Treeview(conversation_frame, columns=('speaker','words','cues'), show='headings', height=4, selectmode='browse')
        for key, title, width in [('speaker','Speaker',145),('words','Dialogue / choice',440),('cues','Cues',55)]:
            self.conversation.heading(key,text=title); self.conversation.column(key,width=width,minwidth=40,stretch=key=='words')
        self.conversation.tag_configure('header', background='#e9e1ef', foreground='#442056')
        self.conversation.tag_configure('edited', background='#e7f2ef')
        self.tree_frame(self, self.conversation)
        self.conversation.bind('<<TreeviewSelect>>', self.select_line)
        ttk.Label(self, textvariable=self.info, style='Hint.TLabel', wraplength=670).pack(fill='x', padx=7, pady=3)
        self.properties = ttk.Frame(self); self.properties.pack(fill='x', padx=7)
        self.cue_tabs = ttk.Notebook(self); self.cue_tabs.pack(fill='both', expand=True, padx=5, pady=4)
        timeline = ttk.Frame(self.cue_tabs)
        self.cue_tabs.add(timeline, text='Commands')
        cues_frame=ttk.Frame(timeline)
        self.cues = ttk.Treeview(cues_frame, columns=('source','action','details'), show='headings', height=5, selectmode='browse')
        for key, title, width in [('source','Field · line',90),('action','Action',170),('details','Arguments / native text',390)]:
            self.cues.heading(key,text=title); self.cues.column(key,width=width,minwidth=50,stretch=key=='details')
        for kind, color in [('sound','#e5effb'),('motion','#f0e5f7'),('other','#f1f3f4')]:
            self.cues.tag_configure(kind, background=color)
        self.tree_frame(timeline, self.cues)
        self.cues.bind('<<TreeviewSelect>>', self.select_command)
        row = ttk.Frame(timeline); row.pack(fill='x', padx=4, pady=3)
        ttk.Entry(row, textvariable=self.raw_line).pack(side='left', fill='x', expand=True)
        ttk.Button(row, text='Set command', command=self.set_command).pack(side='left', padx=3)
        ttk.Button(row, text='Add…', command=self.add_command).pack(side='left')
        ttk.Button(row, text='Remove', command=self.remove_command).pack(side='left',padx=3)
        self.arguments = ttk.Frame(timeline); self.arguments.pack(fill='x', padx=5)
        ttk.Label(timeline, text='Event and Sound are separate command streams. Their cross-stream timing and * markers are engine-controlled.',
                  style='Hint.TLabel', wraplength=670).pack(fill='x', padx=6, pady=3)
        self.raw_tab = ttk.Frame(self.cue_tabs); self.cue_tabs.add(self.raw_tab, text='Raw commands')
        self.extra_tab = ttk.Frame(self.cue_tabs); self.cue_tabs.add(self.extra_tab, text='Conditions & other fields')
        # A canvas keeps long optional schemas inside the compact window.
        canvas = tk.Canvas(self.extra_tab, highlightthickness=0, height=120)
        scroll = ttk.Scrollbar(self.extra_tab, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set); scroll.pack(side='right',fill='y'); canvas.pack(fill='both',expand=True)
        self.extras = ttk.Frame(canvas); embedded = canvas.create_window((0,0),window=self.extras,anchor='nw')
        self.extras.bind('<Configure>', lambda _:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(embedded,width=e.width))

    @staticmethod
    def tree_frame(parent, tree):
        frame = tree.master; frame.pack(fill='both',expand=True,padx=5)
        bar = ttk.Scrollbar(frame,orient='vertical',command=tree.yview)
        tree.configure(yscrollcommand=bar.set); bar.pack(side='right',fill='y'); tree.pack(fill='both',expand=True)

    def resolve_names(self, doc):
        """Use loaded current character data, or matching nearby originals, for PID names."""
        from pathlib import Path
        from fw_editor import Person
        signature = (str(doc.source_path), tuple(id(d) for d in self.owner.app.documents.values()))
        self.names = dict(self.owner.app.names)
        for bank in self.owner.banks.values():
            if Path(bank.filename).name == 'Person.msbt.zst' and bank.language == doc.language:
                for label,i in bank.bank.labels.items(): self.names[label] = bank.bank.plain(bank.value_at(i))
        if signature != self.actor_signature:
            self.actor_signature = signature; self.person = None
            self.person = next((d for d in self.owner.app.documents.values() if isinstance(d,Person)),None)
            if self.person is None and doc.source_path:
                roots = list(doc.source_path.parents)[:3]
                if self.owner.app.data_directory: roots.insert(0,Path(self.owner.app.data_directory))
                for root in roots:
                    path = root/'Person.bin' if root.name=='GameData' else root/'GameData/Person.bin'
                    if path.is_file() and path.stat().st_size<=64*1024*1024:
                        try:self.person=Person(path.read_bytes())
                        except Exception:continue
                        break
        self.actors = {}
        if self.person:
            for record in self.person.records:
                field=self.person.by_offset.get(0x20)
                key=self.person.value(record,field) if field else ''
                self.actors[record.pid] = self.names.get(key,record.pid.removeprefix('PID_'))

    def show(self, doc, index):
        self.filling = True
        previous_doc=self.doc
        previous_scene=self.scene.get()
        self.doc = doc; self.index = index; self.resolve_names(doc)
        self.original_values = doc.attributes_at(index)
        self.enums = enum_choices(doc.source_path) if doc.source_path else {}
        for frame in (self.properties,self.raw_tab,self.extras):
            for child in frame.winfo_children():child.destroy()
        self.variables = {}; self.raw_boxes = {}; self.property_maps = {}
        keys=[]
        for i,names in enumerate(doc.bank.names):
            key=scene_key(names,i)
            if key not in keys:keys.append(key)
        self.scene_choice.configure(values=['All bank messages',*keys])
        current_scene=scene_key(doc.bank.names[index],index)
        self.scene.set(previous_scene if previous_doc is doc and previous_scene in ('All bank messages',current_scene) else current_scene)
        primary = ('PID','MPID','Expression','Looks')
        for n,key in enumerate(k for k in primary if k in self.original_values):
            row,col=divmod(n,2); var=tk.StringVar(value=self.original_values[key]);self.variables[key]=var
            ttk.Label(self.properties,text=FIELD_TITLES.get(key,key)).grid(row=row,column=col*2,sticky='w',padx=2,pady=2)
            suggestions = sorted({str(d.attributes_at(i).get(key,'')) for d in (doc,) for i in range(d.bank.count)}-{''})
            if key=='PID':
                suggestions=sorted(set(suggestions)|{pid.removeprefix('PID_') for pid in self.actors})
                mapping={f'{speaker({"PID":value},self.names,self.actors)} · {value}':value for value in suggestions}
            elif key=='Expression':
                suggestions=sorted(set(suggestions)|set(EXPRESSIONS))
                mapping={f'{EXPRESSIONS[value]} · {value}' if value in EXPRESSIONS else value:value for value in suggestions}
            else:mapping={value:value for value in suggestions}
            self.property_maps[key]=mapping
            native=var.get();var.set(next((label for label,value in mapping.items() if value==native),native))
            widget=ttk.Combobox(self.properties,textvariable=var,values=sorted(mapping),width=21)
            widget.grid(row=row,column=col*2+1,sticky='ew',padx=3)
            var.trace_add('write',lambda *_:self.mark_pending())
        for col in (1,3): self.properties.columnconfigure(col,weight=1)
        for key in ('Event','Sound'):
            if key not in self.original_values:continue
            frame=ttk.Frame(self.raw_tab);frame.pack(side='left',fill='both',expand=True)
            ttk.Label(frame,text=FIELD_TITLES[key]).pack(anchor='w',padx=6)
            box=self.owner.text(frame,height=5);self.owner.put(box,self.original_values[key].replace('\r\n','\n'))
            box.edit_modified(False);box.bind('<<Modified>>',self.raw_changed)
            self.raw_boxes[key]=box
        for row,key in enumerate(k for k in self.original_values if k not in primary+('Event','Sound')):
            value=self.original_values[key];var=tk.StringVar(value=str(value));self.variables[key]=var
            title=FIELD_TITLES.get(key,key)
            ttk.Label(self.extras,text=title).grid(row=row,column=0,sticky='w',padx=5,pady=2)
            choices=self.enums.get(key,())
            if isinstance(value,int):
                options=[f'{i} · {name}' for i,name in enumerate(choices)]
                if value<len(choices):var.set(options[value])
                box=ttk.Combobox(self.extras,textvariable=var,values=options,width=38)
            else:box=ttk.Entry(self.extras,textvariable=var,width=38)
            box.grid(row=row,column=1,sticky='ew',padx=5)
            var.trace_add('write',lambda *_:self.mark_pending())
        self.extras.columnconfigure(1,weight=1)
        self.filling = False
        self.render_conversation();self.render_commands()
        self.update_speaker()
        if not doc.bank.dialogue.fields:self.info.set(doc.bank.dialogue.reason+' Text editing remains available.')

    def values(self):
        result={}
        for key,var in self.variables.items():
            value=self.property_maps.get(key,{}).get(var.get(),var.get())
            if isinstance(self.original_values[key],int):
                try:value=int(value.split(' · ',1)[0])
                except ValueError:raise ValueError(key+' must be a byte value or a listed choice.')
            result[key]=value
        raw_fields={key:box.get('1.0','end-1c') for key,box in self.raw_boxes.items()}
        pending=self.pending_command()
        if pending:
            key,line,value=pending
            raw_fields[key]=replace_command(raw_fields[key],line,value)
        for key,value in raw_fields.items():
            original=self.original_values[key]
            # An untouched field keeps its exact original newline bytes, including mixed endings.
            if value==original.replace('\r\n','\n'):result[key]=original
            else:result[key]=value.replace('\n','\r\n') if '\r\n' in original else value
        return result

    def pending_command(self):
        selected=self.cues.selection()
        if not selected or selected[0] not in self.command_rows:return None
        field,cmd=self.command_rows[selected[0]]
        values=[mapping.get(var.get(),var.get()) for mapping,var in zip(self.argument_maps,self.argument_vars)]
        changed=bool(values) and values!=[arg.strip() for arg in cmd.arguments]
        raw_changed=self.raw_line.get()!=cmd.raw
        if changed and raw_changed:
            raise ValueError('Both command source and arguments changed. Choose Set command or Use arguments before leaving this line.')
        if changed:
            if any(any(c in value for c in ',()\r\n\0') for value in values):
                raise ValueError('Enter one simple value per argument, or edit the raw command instead.')
            value=cmd.prefix+cmd.name+'('+', '.join(values)+')'+cmd.suffix
            return field,cmd.line,value
        if raw_changed:return field,cmd.line,self.raw_line.get()
        return None

    def dirty(self):
        if not self.doc:return False
        try:return self.values()!=self.doc.attributes_at(self.index)
        except ValueError:return True

    def mark_pending(self):
        if self.filling:return
        self.update_speaker()
        self.owner.notice.set('Unapplied dialogue edits · Apply dialogue, save a project or export to keep them.')

    def update_speaker(self):
        values={key:self.property_maps.get(key,{}).get(var.get(),var.get()) for key,var in self.variables.items()}
        name=speaker(values,self.names,self.actors)
        self.info.set(f'Speaker: {name} · Bank order shown; branches may play differently.')

    def raw_changed(self,event):
        box=event.widget
        if not box.edit_modified():return
        box.edit_modified(False)
        if not self.filling:self.render_commands();self.mark_pending()

    def render_conversation(self):
        self.filling=True
        for item in self.conversation.get_children():self.conversation.delete(item)
        doc=self.doc
        for i,names in enumerate(doc.bank.names):
            if self.scene.get()!='All bank messages' and scene_key(names,i)!=self.scene.get():continue
            text=doc.bank.plain(doc.value_at(i));values=doc.attributes_at(i)
            count=sum(len(commands(values.get(k,''))) for k in ('Event','Sound'))
            tags=('header',) if text=='<EDH>' else ('edited',) if doc.edited_at(i) else ()
            self.conversation.insert('','end',iid=str(i),values=(speaker(values,self.names,self.actors),text.replace('\n',' ↵ '),count),tags=tags)
        if self.conversation.exists(str(self.index)):
            self.conversation.selection_set(str(self.index));self.conversation.see(str(self.index))
        self.filling=False

    def change_scene(self,event=None):
        if not self.owner.apply():return
        self.render_conversation()
        children=self.conversation.get_children()
        if children:self.owner.show(self.doc,int(children[0]))

    def select_line(self,event=None):
        selection=self.conversation.selection()
        if self.filling or not selection or int(selection[0])==self.index:return
        if self.owner.apply():self.owner.show(self.doc,int(selection[0]))

    def step(self,delta):
        if self.doc is None:return
        children=list(self.conversation.get_children())
        if str(self.index) not in children:return
        target=children.index(str(self.index))+delta
        if 0<=target<len(children) and self.owner.apply():self.owner.show(self.doc,int(children[target]))

    def render_commands(self):
        for item in self.cues.get_children():self.cues.delete(item)
        self.command_rows={};self.raw_line.set('')
        for child in self.arguments.winfo_children():child.destroy()
        for col in range(self.arguments.grid_size()[0]):self.arguments.columnconfigure(col,weight=0)
        self.argument_vars=[]
        for field,box in self.raw_boxes.items():
            for cmd in commands(box.get('1.0','end-1c')):
                key=f'{field}:{cmd.line}';self.command_rows[key]=(field,cmd)
                tag='sound' if cmd.name in ('Play','Stop','SetSlotVol') or field=='Sound' else 'motion' if 'モーション' in cmd.name else 'other'
                readable=' · '.join(self.actors.get(a.strip(),EXPRESSIONS.get(a.strip(),a.strip())) for a in cmd.arguments) if cmd.arguments else cmd.readable
                self.cues.insert('','end',iid=key,values=(f'{field} · {cmd.line+1}',cmd.title,readable),tags=(tag,))

    def select_command(self,event=None):
        selected=self.cues.selection()
        if not selected or selected[0] not in self.command_rows:return
        field,cmd=self.command_rows[selected[0]];self.raw_line.set(cmd.raw)
        for child in self.arguments.winfo_children():child.destroy()
        for col in range(self.arguments.grid_size()[0]):self.arguments.columnconfigure(col,weight=0)
        self.argument_vars=[];self.argument_maps=[]
        titles=cmd.argument_titles
        if not titles or not cmd.arguments:return
        for i,arg in enumerate(cmd.arguments):
            var=tk.StringVar(value=arg.strip());self.argument_vars.append(var)
            title=titles[i] if i<len(titles) else f'Argument {i+1}'
            ttk.Label(self.arguments,text=title).grid(row=0,column=i,sticky='w')
            if title in ('Actor','Target'):
                mapping={f'{name} · {pid}':pid for pid,name in self.actors.items()}
            elif title=='Expression':mapping={f'{name} · {native}':native for native,name in EXPRESSIONS.items()}
            else:mapping={}
            self.argument_maps.append(mapping)
            native=var.get();var.set(next((label for label,value in mapping.items() if value==native),native))
            box=ttk.Combobox(self.arguments,textvariable=var,values=sorted(mapping),width=12) if mapping else ttk.Entry(self.arguments,textvariable=var,width=12)
            box.grid(row=1,column=i,sticky='ew',padx=(0,4))
            self.arguments.columnconfigure(i,weight=1)
            var.trace_add('write',lambda *_:self.mark_pending())
        ttk.Button(self.arguments,text='Use arguments',command=self.use_arguments).grid(row=1,column=len(cmd.arguments))

    def use_arguments(self):
        selected=self.cues.selection()
        if not selected:return
        _,cmd=self.command_rows[selected[0]]
        # Editing the argument boxes is explicit. Raw/unrecognized calls stay raw.
        values=[mapping.get(var.get(),var.get()) for mapping,var in zip(self.argument_maps,self.argument_vars)]
        if any(any(c in value for c in ',()\r\n\0') for value in values):
            self.owner.notice.set('Enter one simple value per argument. Use the raw command field for complex calls.');return
        self.raw_line.set(cmd.prefix+cmd.name+'('+', '.join(values)+')'+cmd.suffix)
        self.set_command()

    def set_command(self):
        selected=self.cues.selection()
        if not selected or selected[0] not in self.command_rows:return
        field,cmd=self.command_rows[selected[0]];box=self.raw_boxes[field]
        try:value=replace_command(box.get('1.0','end-1c'),cmd.line,self.raw_line.get())
        except Exception as exc:self.owner.notice.set(str(exc));return
        self.owner.put(box,value);box.edit_modified(False);self.render_commands();self.mark_pending()
        key=f'{field}:{cmd.line}'
        if self.cues.exists(key):self.cues.selection_set(key);self.cues.see(key)

    def add_command(self):
        if not self.raw_boxes:return
        dialog=tk.Toplevel(self);dialog.title('Add dialogue command');dialog.transient(self.owner);dialog.grab_set()
        field=tk.StringVar(value='Event' if 'Event' in self.raw_boxes else next(iter(self.raw_boxes)))
        template=tk.StringVar(value='Motion / expression')
        templates={v[0]:k for k,v in COMMANDS.items()}
        ttk.Label(dialog,text='Command stream').pack(anchor='w',padx=10,pady=5)
        ttk.Combobox(dialog,textvariable=field,values=list(self.raw_boxes),state='readonly',width=38).pack(padx=10)
        ttk.Label(dialog,text='Template').pack(anchor='w',padx=10,pady=5)
        ttk.Combobox(dialog,textvariable=template,values=list(templates),state='readonly',width=38).pack(padx=10)
        ttk.Label(dialog,text='Adds a native command at the end of the selected stream.\nEdit its arguments before applying the dialogue.',wraplength=360).pack(padx=10,pady=10)
        def add():
            name=templates[template.get()];titles=COMMANDS[name][1]
            args=['' for _ in titles]
            if name in ('Play','Stop'):args=['SOUND_CUE_ID','0']
            elif name=='キャラモーション再生':
                value=self.variables['PID'].get() if 'PID' in self.variables else ''
                native=self.property_maps.get('PID',{}).get(value,value)
                args=['PID_'+native.removeprefix('PID_'),'通常','EventIdleLoop','1']
            box=self.raw_boxes[field.get()];value=box.get('1.0','end-1c')
            value+=('\n' if value and not value.endswith('\n') else '')+name+'('+', '.join(args)+')'
            self.owner.put(box,value);box.edit_modified(False);self.render_commands();self.mark_pending();dialog.destroy();self.owner.grab_set()
            last=self.cues.get_children()
            if last:self.cues.selection_set(last[-1]);self.cues.see(last[-1])
        ttk.Button(dialog,text='Add template',command=add).pack(pady=(0,10))

    def remove_command(self):
        self.raw_line.set('')
        self.set_command()
