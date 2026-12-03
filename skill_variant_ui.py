"""Duplicate a skill or prepare a passive + variant without editing its source."""
import tkinter as tk
from tkinter import ttk
from skill_creation import WEAPONS


def open_variant(app,record,plus=False,text_only=False):
    if not app.apply(True):return
    doc=app.doc
    if text_only and record.pid not in doc.new_skills:return
    owners=[d for d in app.documents.values() if d.prefix=='SID_']
    stem=record.pid+('＋' if plus else '_Copy');key=stem;number=2
    while any(key in d.by_pid or key in d.labels for d in owners):key=f'{stem}_{number}';number+=1
    v=lambda off:doc.value(record,doc.by_offset[off])
    dialog=tk.Toplevel(app);dialog.title('Edit variant text' if text_only else 'Create skill variant')
    dialog.geometry('660x640');dialog.minsize(660,640);dialog.transient(app)
    body=ttk.Frame(dialog,padding=12);body.pack(fill='both',expand=True);body.columnconfigure(1,weight=1)
    ttk.Label(body,text=app.display(record),font=('DejaVu Sans',11,'bold')).grid(row=0,column=0,columnspan=2,sticky='w',pady=(0,8))
    data=doc.skill_texts.get(record.pid,{}) if text_only else {}
    sid=tk.StringVar(value=record.pid if text_only else key)
    name=tk.StringVar(value=data.get('name') or '')
    is_plus=tk.BooleanVar(value=plus)
    equip=tk.BooleanVar(value=False)
    damage=tk.StringVar(value=str(v(0x100)[0]) if v(0xfa)==25 and v(0x75)==2 and len(v(0x100))==1 else '')
    hit=tk.StringVar(value=str(v(0x152)))
    weapon=tk.StringVar(value='Keep current')
    def entry(row,title,variable,state='normal'):
        ttk.Label(body,text=title).grid(row=row,column=0,sticky='nw',padx=(0,10),pady=4)
        w=ttk.Entry(body,textvariable=variable,state=state);w.grid(row=row,column=1,sticky='ew',pady=4);return w
    entry(1,'New skill ID',sid,'readonly' if text_only else 'normal')
    entry(2,'Private English name',name)
    ttk.Label(body,text='Leave name or description blank to reuse the source message. Custom text is exported into your English Skill message bank.',
              style='Hint.TLabel',wraplength=605).grid(row=3,column=0,columnspan=2,sticky='w',pady=(0,7))
    ttk.Label(body,text='Private description').grid(row=4,column=0,sticky='nw',padx=(0,10))
    description=tk.Text(body,height=4,width=42,wrap='word',font=('DejaVu Sans',9),undo=True)
    description.insert('1.0',data.get('description') or '');description.grid(row=4,column=1,sticky='nsew')
    source_help=app.names.get(v(0x30),'No English description loaded.')
    if v(0x38):source_help+=' · Arguments: '+', '.join(v(0x38))
    source_box=tk.Text(body,height=3,width=60,wrap='word',font=('DejaVu Sans',9),relief='flat')
    source_box.insert('1.0','Source: '+source_help);source_box.configure(state='disabled')
    source_box.grid(row=5,column=0,columnspan=2,sticky='ew',pady=(5,9))
    if not text_only:
        ttk.Checkbutton(body,text='Prepare as a passive + version',variable=is_plus,
                        state='normal' if v(0x68) in (1,10) else 'disabled').grid(row=6,column=0,columnspan=2,sticky='w')
        ttk.Checkbutton(body,text='Convert to an equippable passive',variable=equip,
                        state='normal' if v(0x68) in (1,10) else 'disabled').grid(row=7,column=0,columnspan=2,sticky='w')
        entry(8,'Damage taken (% of hit)',damage,'normal' if damage.get() else 'disabled')
        entry(9,'Hit bonus',hit)
        ttk.Label(body,text='Weapon condition').grid(row=10,column=0,sticky='w',pady=4)
        options=['Keep current',*WEAPONS]
        ttk.Combobox(body,textvariable=weapon,values=options,state='readonly' if any(x in WEAPONS.values() for g in v(0x88) for x in g) else 'disabled').grid(row=10,column=1,sticky='ew',pady=4)
    ttk.Label(body,text='Copies keep linked effect skills; they are not duplicated recursively. Add the new SID to a learning list or another assignment after creation. Test equipment, + replacement and stacking in game.',
              style='Hint.TLabel',wraplength=600).grid(row=11,column=0,columnspan=2,sticky='w',pady=(10,5))
    error=tk.StringVar();ttk.Label(body,textvariable=error,foreground='#a33333',wraplength=600).grid(row=12,column=0,columnspan=2,sticky='w')
    buttons=ttk.Frame(body);buttons.grid(row=13,column=0,columnspan=2,sticky='ew',pady=(8,0))
    def submit():
        before=doc.snapshot_edits()
        try:
            custom_name=name.get().strip() or None
            custom_help=description.get('1.0','end-1c').strip() or None
            if text_only:
                doc.set_skill_text(record.pid,custom_name,custom_help);target=record.pid
            else:
                key=sid.get().strip()
                if any(key in d.by_pid or key in d.labels for d in owners):raise ValueError('That SID already exists in loaded skill data.')
                def integer(value,title):
                    try:return int(value,10)
                    except ValueError:raise ValueError(title+' must be a whole number.') from None
                target=doc.create_variant(key,record.pid,plus=is_plus.get(),equippable=equip.get(),
                    damage_percent=integer(damage.get(),'Damage percentage') if damage.get() else None,
                    hit=integer(hit.get(),'Hit bonus'),weapon=None if weapon.get()=='Keep current' else weapon.get(),
                    name=custom_name,description=custom_help).pid
            from fw_editor import validate_new_skill_ids
            validate_new_skill_ids(app.documents)
        except Exception as exc:
            doc.restore_edits(before);error.set(str(exc));return
        dialog.destroy();app.current=None;app.widgets={};app.clear_previews();app.suggestion_cache.clear();app.rebuild_translator()
        app.switch_module('Skills',target,source_file=doc.filename);app.notebook.select(0)
        app.status.set('Skill variant text updated.' if text_only else 'Skill variant created. Assign its SID in a learning list, class, character or item; save a project or export the mod.')
    ttk.Button(buttons,text='Save text' if text_only else 'Create variant',command=submit,style='Accent.TButton').pack(side='left')
    ttk.Button(buttons,text='Cancel',command=dialog.destroy).pack(side='right')
    app.skill_variant_dialog=dialog
    app.skill_variant_form={'sid':sid,'name':name,'description':description,'plus':is_plus,'equippable':equip,
                            'damage':damage,'hit':hit,'weapon':weapon,'submit':submit,'error':error}


def tools(app,body,record):
    bar=ttk.Frame(body);bar.grid(row=0,column=0,columnspan=4,sticky='ew',pady=(0,6))
    def remove():
        if not app.apply(True):return
        from skill_index import SkillIndex
        incoming=[u for u in SkillIndex().uses(record.pid,app.documents) if not (u.source==app.doc.filename and u.record==record.pid)]
        if incoming:app.error(f'This skill has {len(incoming)} references in loaded data. Clear them first; see Used by.');return
        doc=app.doc
        try:doc.remove_skill(record.pid)
        except Exception as exc:app.error(exc);return
        app.current=None;app.widgets={};app.clear_previews();app.suggestion_cache.clear();app.rebuild_translator()
        app.switch_module('Skills',doc.records[0].pid,source_file=doc.filename);app.status.set('New skill removed.')
    app.skill_creation_actions={}
    for label,action in [('Duplicate / create variant…',lambda:open_variant(app,record)),
                         ('Create + variant…',lambda:open_variant(app,record,True)),
                         ('Edit variant text…',lambda:open_variant(app,record,text_only=True)),
                         ('Remove new skill',remove)]:
        button=ttk.Button(bar,text=label,command=action);button.pack(side='left',padx=(0,5));app.skill_creation_actions[label]=button
    if app.doc.value(record,app.doc.by_offset[0x68]) not in (1,10):app.skill_creation_actions['Create + variant…'].configure(state='disabled')
    if record.pid not in app.doc.new_skills:
        for label in ('Edit variant text…','Remove new skill'):app.skill_creation_actions[label].configure(state='disabled')
