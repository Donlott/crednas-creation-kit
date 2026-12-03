"""Append-only skill variants; original record identities and indexes stay fixed."""
from copy import deepcopy
import hashlib
import re
import struct

WEAPONS={'Sword':'SID_剣','Spear':'SID_槍','Axe':'SID_斧','Bow':'SID_弓','Gauntlet':'SID_格闘'}


def create_mixin(Record,DataError,FORMATS,TEXT_TYPES,LIST_TYPES,FLOAT_TYPES,NUMERIC_ARRAYS):
    class SkillCreation:
        def __init__(self,raw):
            self.new_skills={};self.skill_texts={}
            super().__init__(raw)
            self._source_records=list(self.records)

        @property
        def added_skill_count(self):return len(self.new_skills)

        @property
        def modified(self):return bool(self.changes or self.new_skills or self.skill_texts)

        def _index_skills(self):
            self.records=[*self._source_records,*[Record(key,-1-i,len(self._source_records)+i) for i,key in enumerate(self.new_skills)]]
            self.by_pid={r.pid:r for r in self.records}

        def original(self,record,field):
            if record.pid in self.new_skills:return deepcopy(self.new_skills[record.pid][field.offset])
            return super().original(record,field)

        def record_changed(self,pid):return pid in self.new_skills or super().record_changed(pid)

        def snapshot_edits(self):return deepcopy((self.changes,self.new_skills,self.skill_texts))

        def restore_edits(self,state):
            self.changes,self.new_skills,self.skill_texts=deepcopy(state);self._index_skills()

        def clear_edits(self):
            self.changes={};self.new_skills={};self.skill_texts={};self._index_skills()

        def reset_skill(self,key):
            self.changes={k:v for k,v in self.changes.items() if k[0]!=key}
            self.skill_texts.pop(key,None)

        def create_skill(self,key,copy_from=None,values=None):
            if not isinstance(key,str) or not re.fullmatch(r'''SID_[^\s,;|"'!&\x00]+''',key) or '::' in key:
                raise DataError('Enter a unique SID_ ID with a name, without whitespace, quotes, , ; | ! & or :: separators.')
            if key in self.labels or key in self.by_pid:raise DataError('That skill ID already exists in this file.')
            if len(self.records)>=65536:raise DataError('The skill index exceeds the 16-bit format limit.')
            if max(struct.unpack_from('<H',self.raw,r.offset+22)[0] for r in self._source_records)+self.added_skill_count+1>65535:
                raise DataError('No unused ascending skill-header tags remain.')
            inherited=None
            if copy_from is not None:
                if copy_from not in self.by_pid:raise DataError('Choose an existing skill to duplicate.')
                if values is not None:raise DataError('Choose either a skill copy or explicit values.')
                values={f.offset:self.value(self.by_pid[copy_from],f) for f in self.fields}
                inherited=deepcopy(self.skill_texts.get(copy_from))
            defaults={}
            for f in self.fields:
                if f.kind in FORMATS:defaults[f.offset]=0
                elif f.kind in FLOAT_TYPES:defaults[f.offset]=1.0
                elif f.kind in TEXT_TYPES:defaults[f.offset]=''
                elif f.kind in LIST_TYPES or f.kind in NUMERIC_ARRAYS:defaults[f.offset]=[]
                else:raise DataError('Unsupported new-skill field type: '+f.kind)
            if values is not None and (not isinstance(values,dict) or set(values)!=set(defaults)):
                raise DataError('New skills must provide every supported field.')
            before=self.snapshot_edits()
            try:
                self.new_skills[key]=defaults;self._index_skills();row=self.by_pid[key]
                for off,v in (values if values is not None else defaults).items():self.set(row,self.by_offset[off],v)
                self.new_skills[key]={f.offset:self.value(row,f) for f in self.fields}
                self.changes={k:v for k,v in self.changes.items() if k[0]!=key}
                if inherited:
                    # Resetting this copy must not leave references to another
                    # new skill's generated messages, which could be removed.
                    baseline=self.new_skills[key]
                    if inherited['name'] is not None:
                        baseline[0x20]=inherited['name_template'];baseline[0x28]=inherited['name_argument']
                    if inherited['description'] is not None:
                        baseline[0x30]=inherited['help_template'];baseline[0x38]=deepcopy(inherited['help_arguments'])
                    self.skill_texts[key]=inherited;self._assign_skill_text(key)
                return self.by_pid[key]
            except Exception:self.restore_edits(before);raise

        @staticmethod
        def text_keys(key):
            suffix=hashlib.sha256(key.encode('utf8')).hexdigest()[:24]
            return 'MSID_CCK_'+suffix,'MSID_H_CCK_'+suffix

        def _assign_skill_text(self,key):
            data=self.skill_texts[key];row=self.by_pid[key];name,help_=self.text_keys(key)
            for off,v in ((0x20,name if data['name'] is not None else data['name_template']),
                          (0x28,'' if data['name'] is not None else data['name_argument']),
                          (0x30,help_ if data['description'] is not None else data['help_template']),
                          (0x38,[] if data['description'] is not None else data['help_arguments'])):
                self.set(row,self.by_offset[off],v)

        def set_skill_text(self,key,name=None,description=None):
            if key not in self.new_skills:raise DataError('Duplicate the skill before giving it private English text.')
            def plain(v,title,multiline=False):
                if v is None or v=='':return None
                if not isinstance(v,str) or not v.strip() or any(ord(c)<32 and not (multiline and c=='\n') for c in v):
                    raise DataError(title+' must be plain text without control codes.')
                return v.strip()
            name=plain(name,'Name');description=plain(description,'Description',True)
            row=self.by_pid[key]
            data=deepcopy(self.skill_texts.get(key)) or {
                'name_template':self.value(row,self.by_offset[0x20]),
                'help_template':self.value(row,self.by_offset[0x30]),
                'name_argument':self.value(row,self.by_offset[0x28]),
                'help_arguments':self.value(row,self.by_offset[0x38])}
            data.update(name=name,description=description)
            self.skill_texts[key]=data;self._assign_skill_text(key)
            if name is None and description is None:del self.skill_texts[key]

        def remove_skill(self,key):
            if key not in self.new_skills:raise DataError('Only newly created skills can be removed.')
            from skill_index import strings,sid_tokens
            for row in self.records:
                if row.pid==key:continue
                for f in self.fields:
                    if any(sid==key for _,text in strings(self.value(row,f)) for sid,_ in sid_tokens(text)):
                        raise DataError('Another skill refers to this skill. Clear its links first.')
            self.changes={k:v for k,v in self.changes.items() if k[0]!=key}
            self.new_skills.pop(key);self.skill_texts.pop(key,None);self._index_skills()

        def create_variant(self,key,copy_from,*,plus=False,equippable=False,damage_percent=None,hit=None,weapon=None,name=None,description=None):
            if type(plus) is not bool or type(equippable) is not bool:raise DataError('Variant options must be booleans.')
            before=self.snapshot_edits()
            try:
                row=self.create_skill(key,copy_from)
                def v(off):return self.value(row,self.by_offset[off])
                def put(off,x):self.set(row,self.by_offset[off],x)
                if equippable:
                    if v(0x68) not in (1,10):raise DataError('Equippable-passive conversion supports ordinary and personal passive skills only.')
                    put(0x68,1);put(0x6c,1);put(0x6f,100)
                    put(0x98,[g for g in v(0x98) if g!=['SID_個人スキル無効']])
                if plus:
                    if v(0x68) not in (1,10):raise DataError('The + preset supports passive skills. Combat-art upgrade links remain editable under Links.')
                    put(0x28,'MID_Plus');put(0x6c,min(255,max(2,v(0x6c)+1)));put(0x6f,max(130,v(0x6f)))
                if damage_percent is not None:
                    if type(damage_percent) is not int or not 0<=damage_percent<=100:raise DataError('Incoming damage percentage must be a whole number from 0 to 100.')
                    if v(0xfa)!=25 or v(0x75)!=2 or len(v(0x100))!=1:raise DataError('This skill does not have the supported single incoming-damage multiplier.')
                    old=v(0x100)[0];put(0x100,[damage_percent])
                    put(0x38,[str(damage_percent) if a==str(old) else a for a in v(0x38)])
                if hit is not None:
                    old=v(0x152);put(0x152,hit)
                    put(0x38,[f'{hit:+d}' if a==f'{old:+d}' else str(hit) if a==str(old) else a for a in v(0x38)])
                if weapon is not None:
                    if weapon not in WEAPONS:raise DataError('Choose a supported weapon condition.')
                    old=v(0x88)
                    if not any(x in WEAPONS.values() for g in old for x in g):raise DataError('No existing weapon condition to replace. Use the Conditions tab for complex rules.')
                    put(0x88,[[WEAPONS[weapon] if x in WEAPONS.values() else x for x in g] for g in old])
                # Empty icons rely on engine lookup of the original identity.
                # Use a known generic icon rather than inventing an asset key.
                if not v(0x370):put(0x370,'IconSkill_Others')
                if name is not None or description is not None:self.set_skill_text(key,name,description)
                return self.by_pid[key]
            except Exception:self.restore_edits(before);raise

    return SkillCreation
