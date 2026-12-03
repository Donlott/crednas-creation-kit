"""Live, read-only explanations beside the original skill controls."""
import tkinter as tk
from tkinter import ttk

import skill_semantics as semantics


class SkillReading:
    def __init__(self, app, record):
        self.app, self.doc, self.record = app, app.doc, record
        self.hints = []
        self.summaries = []
        self.pending = None
        self.text = self.links = None
        self.last_text = self.last_links = None
        self.targets = {}
        app.skill_reading_refresh = self.queue
        app.skill_reading_cleanup = self.cleanup
        app.skill_reading = self

    def cleanup(self):
        if self.pending is not None:
            self.app.after_cancel(self.pending)
            self.pending = None
        self.app.skill_reading_refresh = None
        self.app.skill_reading = None

    def queue(self, event=None):
        if self.pending is None:
            self.pending = self.app.after_idle(self.refresh)

    def get(self, offset):
        control = self.app.widgets.get(offset)
        if control:
            from fw_editor import LIMITS, NUMERIC_ARRAYS
            field, widget = control
            value = self.app.widget_value(field, widget)
            # Parsing JSON is not validation: null, booleans and objects must not
            # acquire a misleading mechanical reading while a user is typing.
            if field.kind in NUMERIC_ARRAYS:
                low, high = (-32768, 32767) if field.kind == 's16[]' else (0, 255)
                if not isinstance(value, list) or len(value) > 65535 or any(
                        type(v) is not int or not low <= v <= high for v in value):
                    raise ValueError('Incomplete / invalid numeric list')
            elif field.kind in LIMITS:
                low, high = LIMITS[field.kind]
                if type(value) is not int or not low <= value <= high:
                    raise ValueError('Incomplete / invalid numeric value')
            return value
        return self.doc.value(self.record, self.doc.by_offset[offset])

    def hint(self, body, row, field, column=2):
        value = tk.StringVar()
        label = ttk.Label(body, textvariable=value, style='Hint.TLabel', wraplength=230 if column == 3 else 340)
        label.grid(row=row, column=column, columnspan=4-column, sticky='w', padx=(6, 0), pady=3)
        self.hints.append((field.offset, value))
        original = self.doc.by_offset[field.offset]
        label.bind('<Enter>', lambda event: self.app.status.set(
            f'{original.name} · {field.kind} · 0x{field.offset:03X} · '
            + (semantics.field_help(field.offset) or 'Unmapped meaning; original value remains editable.')))

    def summary(self, body, row, section):
        box = ttk.LabelFrame(body, text='Live reading', padding=7)
        box.grid(row=row, column=0, columnspan=4, sticky='ew', pady=(0, 7))
        value = tk.StringVar()
        label = ttk.Label(box, textvariable=value, wraplength=850, justify='left')
        label.pack(fill='x')
        label.bind('<Configure>', lambda event: label.configure(wraplength=max(200, event.width - 8)))
        self.summaries.append((section, value))

    def connect_controls(self):
        for field, widget in self.app.widgets.values():
            for event in ('<KeyRelease>', '<FocusOut>', '<ButtonRelease>', '<<Paste>>',
                          '<<PasteSelection>>', '<<Cut>>', '<<Undo>>', '<<Redo>>', '<<ComboboxSelected>>'):
                widget.bind(event, self.queue, add='+')
            if semantics.field_help(field.offset):
                widget.bind('<Enter>', lambda event, f=self.doc.by_offset[field.offset]: self.app.status.set(
                    f'{f.name} · {f.kind} · 0x{f.offset:03X} · {semantics.field_help(f.offset)}'), add='+')
        self.refresh()

    def reading(self, section):
        get = self.get
        if section == 'Overview':
            text = semantics.role(get) + '\n' + semantics.effect(get)
            modifiers = semantics.stat_changes(get)
            if modifiers:
                text += '\nDirect modifiers: ' + '; '.join(item for _, item in modifiers[:3])
                if len(modifiers) > 3:
                    text += f' (+{len(modifiers) - 3} more on Interpretation)'
            return text + '\nText arguments change wording only. Follow components on the Interpretation tab for the full skill.'
        if section == 'Conditions':
            return ('Check 1: ' + semantics.condition(get, 0x76)
                    + '\nCheck 2: ' + semantics.condition(get, 0x7e)
                    + '\nNative-checked operand/comparison decoding. Participant roles are context-relative; additional skill / flag checks below still apply.')
        text = semantics.effect(get)
        modifiers = semantics.stat_changes(get)
        if modifiers:
            text += '\nDirect modifiers: ' + '; '.join(item for _, item in modifiers[:3])
            if len(modifiers) > 3:
                text += f' (+{len(modifiers) - 3} more on Interpretation)'
        if get(0x119):
            text += f'\nStack limit: {get(0x119)} where supported; multiply a per-stack bonus by this limit to estimate its cap.'
        if get(0x120):
            text += '\nExpiry: ' + semantics.value_hint(0x120, get(0x120), get)
        return text

    def full_reading(self):
        get = self.get
        lines = [semantics.role(get), '', 'EFFECT · description/data comparison',
                 semantics.effect(get), '', 'ACTIVATION CHECKS · native operand/comparison decoding',
                 '1. ' + semantics.condition(get, 0x76),
                 '2. ' + semantics.condition(get, 0x7e),
                 'Other skill, flag and engine checks may also be required.', '',
                 'TIMING / CONTEXT · provisional stage mapping',
                 semantics.value_hint(0x73, get(0x73), get),
                 semantics.value_hint(0x74, get(0x74), get),
                 semantics.value_hint(0x75, get(0x75), get),
                 semantics.value_hint(0x110, get(0x110), get), '',
                 'NON-NEUTRAL STAT FIELDS · description/data comparisons']
        lines.extend(f'0x{offset:03X} · {text}' for offset, text in semantics.stat_changes(get))
        if not semantics.stat_changes(get):
            lines.append('No direct stat changes. Linked components or engine markers may still apply effects.')
        for offset in (0x119, 0x120, 0x130):
            if get(offset):
                lines.extend(['', semantics.value_hint(offset, get(offset), get)])
        lines.extend(['', 'READING THE DATA',
                      'Flat stat bonuses: 0 is neutral. Multipliers: 1 is neutral; 0.5 means half.',
                      'Effect 25: [90] means 90% damage (10% reduction); [80] means 80% damage (20% reduction).',
                      'Effect 9: flat healing; effect 10: max-HP percentage healing, rounded up for positive values.',
                      'Expiry [3] is an event selector, not three turns. Timing / expiry boundaries remain provisional.',
                      'Probable growth bonuses are marked inferred. The separate unknown signed block has no established meaning.',
                      'Text arguments, priorities and raw bitmasks do not directly set effect potency.',
                      'A helper, alternate or linked action is conditional; do not add every linked number together.',
                      'Research is based on FW 1.00. Unknown codes remain raw; these summaries do not validate in-game behavior.'])
        return '\n'.join(lines)

    def resolve(self, source, sid):
        # Prefer the source that contains the link; never silently combine sources.
        if sid in source.by_pid:
            return [source]
        return [doc for doc in self.app.documents.values()
                if getattr(doc, 'prefix', None) == 'SID_' and sid in doc.by_pid]

    def link_rows(self):
        queue = [(self.doc, self.record, self.get, 0)]
        seen = {(self.doc.filename, self.record.pid)}
        rows = []
        while queue and len(rows) < 64:
            source, record, get, depth = queue.pop(0)
            for offset, label, sid in semantics.linked_ids(get):
                matches = self.resolve(source, sid)
                for target in matches or [None]:
                    row = target.by_pid[sid] if target else None
                    def child_get(off, doc=target, child=row):
                        return doc.value(child, doc.by_offset[off])
                    name = self.app.translator.resolve(sid).text
                    detail = semantics.effect(child_get) if target else 'Not found in loaded skill sources'
                    if target:
                        modifiers = semantics.stat_changes(child_get)
                        if modifiers:
                            detail += ' · ' + '; '.join(text for _, text in modifiers[:3])
                            if len(modifiers) > 3:
                                detail += f' (+{len(modifiers) - 3} more stat fields)'
                    if target and child_get(0x68) in (2, 3, 5, 6):
                        detail = 'Linked action; applies when used · ' + detail
                    rows.append((target.filename if target else 'Not loaded', sid, label,
                                 name, detail, depth, offset))
                    key = (target.filename, sid) if target else None
                    # Alternates, upgrades and resistance links are references, not
                    # additional always-active components. Stop traversal at them.
                    if target and key not in seen and offset in (0x1f0, 0x200):
                        seen.add(key)
                        queue.append((target, row, child_get, depth + 1))
                    if len(rows) >= 64:
                        break
                if len(rows) >= 64:
                    break
        return rows

    def build_tab(self, parent):
        body = ttk.Frame(parent, padding=8)
        body.pack(fill='both', expand=True)
        label = ttk.Label(body, text='Live values, including unapplied edits. Comparisons are native-checked; effect/stat meanings come from descriptions and data. Inferred fields stay marked.',
                          style='Hint.TLabel', wraplength=620)
        label.pack(fill='x', pady=(0, 6))
        label.bind('<Configure>', lambda event: label.configure(wraplength=max(200, event.width - 8)))
        area = ttk.Frame(body)
        area.pack(fill='both', expand=True)
        self.text = tk.Text(area, height=13, width=50, wrap='word', state='disabled',
                            background='#edf5f5', font=('DejaVu Sans', 9), relief='flat', padx=8, pady=6)
        bar = ttk.Scrollbar(area, command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        self.text.pack(fill='both', expand=True)
        link_label = ttk.Label(body, text='Linked components · double-click to open. These are conditional, not a sum of passive bonuses. Up to 64 references are shown.',
                               style='Hint.TLabel', wraplength=620)
        link_label.pack(fill='x', pady=(8, 4))
        link_label.bind('<Configure>', lambda event: link_label.configure(wraplength=max(200, event.width - 8)))
        area = ttk.Frame(body)
        area.pack(fill='both')
        self.links = ttk.Treeview(area, columns=('link', 'name', 'effect', 'source'), show='headings', height=5)
        for name, title, width in (('link', 'Relationship', 190), ('name', 'Skill', 170),
                                   ('effect', 'Direct effect', 300), ('source', 'Source', 100)):
            self.links.heading(name, text=title)
            self.links.column(name, width=width, minwidth=55)
        bar = ttk.Scrollbar(area, command=self.links.yview)
        self.links.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        self.links.pack(fill='both', expand=True)
        self.link_status = tk.StringVar()
        ttk.Label(body, textvariable=self.link_status, style='Hint.TLabel', wraplength=850).pack(fill='x', pady=4)
        self.links.bind('<<TreeviewSelect>>', self.select_link)
        self.links.bind('<Double-1>', self.open_link)
        self.links.bind('<Return>', self.open_link)
        ttk.Button(body, text='Open selected component', command=self.open_link).pack(anchor='e')

    def select_link(self, event=None):
        selected = self.links.selection()
        if selected:
            source, sid, *_ = self.targets[selected[0]]
            self.link_status.set(f'{sid} · {source}')

    def open_link(self, event=None):
        selected = self.links.selection()
        if not selected:
            return
        source, sid, *_ = self.targets[selected[0]]
        if source == 'Not loaded':
            self.app.status.set('Load the skill source containing ' + sid + ' to inspect this component.')
            return
        self.app.switch_module('Skills', sid, source_file=source)

    def refresh(self):
        self.pending = None
        if self.app.doc is not self.doc or self.app.current is not self.record:
            return
        for offset, variable in self.hints:
            try:
                value = self.get(offset)
                variable.set(f'{semantics.value_hint(offset, value, self.get)} · 0x{offset:03X}')
            except (ValueError, TypeError, KeyError, OverflowError):
                variable.set(f'Incomplete / invalid input · 0x{offset:03X}')
        for section, variable in self.summaries:
            try:
                variable.set(self.reading(section))
            except (ValueError, TypeError, KeyError, OverflowError):
                variable.set('Finish entering valid values to update this reading. Nothing has been applied.')
        if self.text is None:
            return
        try:
            text = self.full_reading()
            rows = self.link_rows()
        except (ValueError, TypeError, KeyError, OverflowError):
            text = 'Finish entering valid values to update this reading. Nothing has been applied.'
            rows = []
        if text != self.last_text:
            position = self.text.yview()[0]
            self.text.configure(state='normal')
            self.text.delete('1.0', 'end')
            self.text.insert('1.0', text)
            self.text.configure(state='disabled')
            self.text.yview_moveto(position)
            self.last_text = text
        if rows != self.last_links:
            self.links.delete(*self.links.get_children())
            self.targets = {}
            for i, row in enumerate(rows):
                source, sid, label, name, detail, depth, offset = row
                key = str(i)
                self.targets[key] = row
                self.links.insert('', 'end', iid=key, values=('  ' * depth + label, name, detail, source))
            self.link_status.set('Select a component to see its SID.' if rows else 'No attached, granted, resistance or alternate links in this record.')
            self.last_links = rows
