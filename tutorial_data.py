"""Source-guarded tutorial plans; never substitute a different timeline event type.

Unimplemented native facility/quest paths deliberately have no executable recipe.
Projects store only reviewed recipe IDs, never arbitrary replacement programs.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from tutorial_catalog import CATALOG


class TutorialError(ValueError):pass


@dataclass(frozen=True)
class Preset:
    group:int
    key:str
    route:str
    chapter:int
    title:str
    rows:tuple
    script:str
    script_sha:str
    hook:str
    flags:tuple
    blocked:str
    description:str
    other_hooks:tuple=()
    off_flags:tuple=()
    read_keys:tuple=()
    read_stages:tuple=()
    advance:bool=True
    native_calls:tuple=()
    entry_args:tuple=()
    scene_context:bool=False
    omit_commands:tuple=()
    replace_commands:tuple=()
    row_commands:tuple=()
    requires:tuple=()

    @property
    def command_edits(self):return bool(self.omit_commands or self.replace_commands or self.row_commands)

    @property
    def argument_edits(self):return bool(self.entry_args or self.command_edits)

    @property
    def table_only(self):return self.command_edits and not self.script


PRESETS=tuple(Preset(**p) for p in CATALOG)
BY_KEY={p.key:p for p in PRESETS}
LEGACY={'cai-recruitment':(19,'グザラン'), 'dietrich-recruitment':(19,'ヨーカイ'),
        'cai-trading':(31,'機能開放_ヴァンダル商会')}
CONTROLLED=(0x21,0x28,0x48,0x70,0x90,0x98,0xa0,0xb0,0xc0)
BRIDGE_SOURCE='Script/hub/HubXml_Conditions.bin.zst'
BRIDGE_SHA='8b91ea416f320f03c947110fa7477bf848cf60c907e42c9c95148d8d54b8f3a7'
BRIDGE_PREFIX='unlock-bridge:'


def marker(key):return 'CCK_TUTORIAL_DONE_'+key


def read_mappings(preset):
    if preset.read_stages:
        keys=[key for hook,reads in preset.read_stages for key in reads]
        if len(keys)!=len(set(keys)) or set(keys)!=set(preset.read_keys) or {h for h,r in preset.read_stages}!={preset.hook,*preset.other_hooks}:
            raise TutorialError('Inconsistent reviewed tutorial stages.')
        return tuple((key,marker(preset.key+'_stage'+str(i+1))) for i,(hook,reads) in enumerate(preset.read_stages) for key in reads)
    return tuple((key,marker(preset.key)) for key in preset.read_keys)


def row_digest(view,row):
    values={str(f.offset):view.original(row,f) for f in view.fields}
    return hashlib.sha256(json.dumps(values,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def document(documents,filename):
    matches=[d for d in documents.values() if d.filename==filename]
    if len(matches)!=1:raise TutorialError('Load exactly one original source: '+filename)
    return matches[0]


def targets(documents,preset):
    if preset.row_commands:
        if preset.omit_commands or preset.replace_commands or preset.entry_args:
            raise TutorialError('Per-row command edits cannot mix with whole-sequence argument edits.')
        seen=set();refs={(name,pid) for name,pid,digest in preset.rows}
        for edit in preset.row_commands:
            if not isinstance(edit,tuple) or len(edit)!=4:
                raise TutorialError('Invalid reviewed per-row command edit.')
            name,pid,omit,replacements=edit
            if not isinstance(name,str) or not isinstance(pid,str) or (name,pid) in seen or (name,pid) not in refs or not isinstance(omit,tuple) or not isinstance(replacements,tuple) or not (omit or replacements):
                raise TutorialError('Unknown, duplicate or empty reviewed command row.')
            seen.add((name,pid))
    found=[]
    for filename,pid,digest in preset.rows:
        owner=document(documents,filename);view=getattr(owner,'views',{}).get('timeline')
        row=view.by_pid.get(pid) if view else None
        if row is None or row_digest(view,row)!=digest:
            raise TutorialError('The original tutorial row differs from supported game version 1.00: '+preset.title)
        found.append((owner,view,row))
    return found


def legacy_values(preset):
    kind,argument=LEGACY[preset.key]
    return {0x21:kind,0x28:[argument],0x48:[],0x70:'',0x90:'',0x98:0,0xa0:'',0xb0:[],0xc0:''}


def patched_args(preset,view,row):
    """Change only reviewed arguments; retain native event type and scheduling."""
    original=view.original(row,view.by_offset[0x28])
    omit=preset.omit_commands;replace=preset.replace_commands
    if preset.row_commands:
        match=next((edit for edit in preset.row_commands if edit[:2]==(view.filename,row.pid)),None)
        if match is None:return original
        _,_,omit,replace=match
    if preset.command_edits:
        if preset.entry_args or view.original(row,view.by_offset[0x21])!=16:
            raise TutorialError('Command edits require a native world-map event.')
        replacements={}
        for pair in replace:
            if not isinstance(pair,tuple) or len(pair)!=2:
                raise TutorialError('Invalid reviewed command replacement.')
            old,new=pair
            if not isinstance(old,str) or not old or old in replacements or not isinstance(new,tuple) or not new or any(not isinstance(c,str) or not c or any(x in c for x in ('\0','\n','\r')) for c in new):
                raise TutorialError('Invalid or duplicated reviewed command replacement.')
            replacements[old]=new
        keys=tuple(omit)+tuple(replacements)
        if any(not isinstance(cmd,str) or not cmd for cmd in keys) or len(set(keys))!=len(keys) or any(original.count(cmd)!=1 for cmd in keys):
            raise TutorialError('The reviewed compulsory command is missing or duplicated.')
        result=[]
        for command in original:
            if command in replacements:result.extend(replacements[command])
            elif command not in omit:result.append(command)
        if not result:raise TutorialError('A command edit must retain the native event cues.')
        return result
    return list(preset.entry_args) if preset.entry_args else original


def table_state(documents,preset):
    legacy=False;needed=0;applied=0
    for _,view,row in targets(documents,preset):
        current={off:view.value(row,view.by_offset[off]) for off in CONTROLLED}
        original={off:view.original(row,view.by_offset[off]) for off in CONTROLLED}
        patched={**original,0x28:patched_args(preset,view,row)} if preset.argument_edits else None
        if patched is not None and patched!=original:needed+=1
        if current==original:continue
        if patched is not None and current==patched:applied+=1;continue
        if preset.key in LEGACY and current==legacy_values(preset):legacy=True
        else:raise TutorialError('The tutorial timeline row has custom action/interval edits. Resolve them in Events first.')
    return 'legacy' if legacy else 'partial' if 0<applied<needed else 'hooked' if applied else 'normal'


def checked_functions(doc,filename,sha,labels):
    if doc.filename!=filename or doc.sha256!=sha:
        raise TutorialError('Original script differs from the reviewed version 1.00 source: '+filename)
    found=[]
    for label in labels:
        matches=[i for i,f in enumerate(doc.module.functions) if f.label==label]
        if len(matches)!=1:raise TutorialError('The reviewed entry function is missing or ambiguous: '+label)
        fi=matches[0];function=doc.module.functions[fi]
        if any(key[0]==fi for key in doc.instructions):raise TutorialError('Custom instruction edits overlap the reviewed function.')
        if any(key[0]==fi for key in doc.string_uses):raise TutorialError('Private string edits overlap the reviewed function.')
        constants={i.arguments[0]>>1 for i in function.instructions if i.name in ('PGA','PshGPtr') and not i.arguments[0]&1}
        if constants&doc.strings.keys():raise TutorialError('Custom string edits overlap the reviewed function.')
        found.append(fi)
    return tuple(found)


def script_targets(doc,preset):
    return checked_functions(doc,preset.script,preset.script_sha,tuple(h+'()' for h in (preset.hook,)+preset.other_hooks))


def script_target(doc,preset):return script_targets(doc,preset)[0]


def bridge_targets(doc):
    return checked_functions(doc,BRIDGE_SOURCE,BRIDGE_SHA,('IsAlreadyRead(string)','IsAlreadyRead(string, string)'))


def required_presets(preset,trail=()):
    if preset.key in trail:raise TutorialError('Cyclic tutorial requirements.')
    result={}
    for key in preset.requires:
        if key not in BY_KEY:raise TutorialError('Unknown required tutorial: '+str(key))
        required=BY_KEY[key];result[key]=required
        for other in required_presets(required,trail+(preset.key,)):result[other.key]=other
    return tuple(result.values())


def inspect_state(documents,preset):
    state,reason=inspect_own_state(documents,preset)
    if state in ('blocked','unavailable'):return state,reason
    try:
        for required in required_presets(preset):
            dependency,detail=inspect_own_state(documents,required)
            if state=='normal' and dependency in ('blocked','unavailable'):
                return 'unavailable','Requires '+required.title+': '+detail
            if state!='normal' and dependency!='disabled':
                return 'repair','This bypass also requires '+required.title+'. Apply to install both, or turn this bypass off.'
    except TutorialError as exc:return 'unavailable',str(exc)
    return state,reason


def inspect_own_state(documents,preset):
    if preset.blocked:return 'blocked',preset.blocked
    try:
        state=table_state(documents,preset)
        if preset.table_only:
            if state=='partial':return 'repair','Only part of this command bypass is present. Apply on to complete it, or off to restore every original command.'
            return ('disabled','Reviewed world-map command edits enabled; native cues and scheduling data are retained.') if state=='hooked' else ('normal','A reviewed command skip is available. See the retained rewards and omitted activity costs in the description.')
        doc=document(documents,preset.script);script_targets(doc,preset)
        bridge=document(documents,BRIDGE_SOURCE) if preset.read_keys else None
        if bridge:bridge_targets(bridge)
        if state=='legacy':return 'legacy','Old event-type replacement: Apply to migrate it, or turn it off to restore the native event.'
        if preset.key in doc.tutorial_programs:
            if (preset.argument_edits and state!='hooked') or (bridge and BRIDGE_PREFIX+preset.key not in bridge.tutorial_programs):
                return 'repair','Apply to complete this bypass and its persistent access checks.'
            return 'disabled','Guidance bypass enabled. Native scheduling retained; skipped introduction markers preserve facility access.'
        if state in ('hooked','partial'):return 'repair','Apply on to install the complete recipe, or off to restore its native entry arguments.'
        return 'normal','Original sequence. The reviewed completion recipe is available for testing.'
    except (ValueError,AttributeError) as exc:return 'unavailable',str(exc)


def load_sources(documents,sources,base):
    """Read only reviewed original scripts beside GameData, without following escapes."""
    from script_data import ScriptDocument
    root=Path(base).resolve().parent;pending=[]
    names={p.script for p in PRESETS if not p.blocked and p.script}
    if any(p.read_keys for p in PRESETS if not p.blocked):names.add(BRIDGE_SOURCE)
    for filename in sorted(names):
        if any(d.filename==filename for d in documents.values()):continue
        source=(root/filename).resolve()
        if not source.is_relative_to(root/'Script') or not source.is_file():continue
        doc=ScriptDocument(source.read_bytes(),filename)
        pending.append(('Scripts · '+filename,doc,source))
    for key,doc,source in pending:documents[key]=doc;sources[key]=source
    return len(pending)


class Assembly:
    """Small private emitter: symbolic forward branches, no user-provided code."""
    def __init__(self):self.code=[];self.labels={}
    def emit(self,name,*args):self.code.append((name,args))
    def label(self,name):
        if name in self.labels:raise TutorialError('Duplicate reviewed program label.')
        self.labels[name]=len(self.code)
    def finish(self):
        from script_bytecode import OPCODES
        ops={name:i for i,(name,_) in enumerate(OPCODES)};output=[]
        for i,(name,args) in enumerate(self.code):
            if name in ('JMP','JLowZ','JLowNZ'):
                target=self.labels[args[0]]
                if target<=i:raise TutorialError('Reviewed programs require forward branches.')
                args=(target-i-1,)
            output.append((ops[name],tuple(args)))
        return tuple(output)


def programs_for_document(doc):
    """Compile registered, source-pinned effects and persistent read compatibility."""
    from script_bytecode import ScriptError,ReviewedProgram
    programs={};extra=[];m=doc.module;owned_programs=set()
    string=(5,('string',''),12);boolean=(65,None,0);void=(80,None,0)
    def constant(value):
        if value not in extra:extra.append(value)
        return (len(m.constants)+extra.index(value))*2
    def api(name,parameters=(),inout=(),result=void,receiver=None,traits=0):
        found=[i for i,s in enumerate(m.used_functions) if s and s.label==name
               and s.kind==0 and s.result==result and s.parameters==parameters and s.inout==inout
               and s.object_type==receiver and not s.templates and s.traits==traits]
        if len(found)!=1:raise ScriptError('Required native API is missing or has a different signature: '+name)
        return found[0]
    def push_owned(a,text,tail=()):
        types=[i for i,t in enumerate(m.used_type_infos) if t==('string','')]
        if len(types)!=1:raise ScriptError('Required owned-string type is missing or ambiguous.')
        constructor=api('string::$beh0(string&)',(string,),(1,),void,('string',''))
        for value in reversed(tail):a.emit('PshC4',value)
        # ALLOC reserves reference zero for an absent constructor.
        a.emit('PSF',4);a.emit('PGA',constant(text));a.emit('ALLOC',types[0],constructor+1)
        a.emit('VAR',4);a.emit('GETOBJ',0);owned_programs.add(a)
    def imported(name,parameters=(),result=void):
        found=[i for i,(s,source) in enumerate(m.bindings) if s and s.kind==5 and s.name==name and s.result==result
               and s.parameters==parameters and s.inout==(0,)*len(parameters) and not s.object_type and not s.namespace and not s.traits and not s.templates]
        if len(found)!=1:raise ScriptError('Required reviewed import is missing or differs: '+name)
        return found[0]
    def owned_call(a,name,text,tail=(),result=void):
        parameters=((5,('string',''),0),)+tuple((68,None,0) for value in tail)
        target=imported(name,parameters,result);push_owned(a,text,tail);a.emit('CALLBND',target)
    def quest_call(a,kind,text):
        label={'quest-accept':'hub::RunTalkSelectQuestMenuAccept(string)','quest-done':'hub::RunQuestDone(string)'}[kind]
        target=api(label,((5,('string',''),0),),(0,));push_owned(a,text);a.emit('CALLSYS',target)
    def set_flag(a,flag,value):
        if any(s and s.label=='hub::EntryFlag(string&, bool)' for s in m.used_functions):
            a.emit('PshC4',int(value));a.emit('PGA',constant(flag))
            a.emit('CALLSYS',api('hub::EntryFlag(string&, bool)',(string,boolean),(3,0)))
        elif value:owned_call(a,'FlagOn',flag)
        else:raise ScriptError('The native flag-clearing API is unavailable.')
        a.emit('SUSPEND')
    def first_only(a,flag,done):
        if any(s and s.name=='TryFirstFlag' for s,source in m.bindings):
            owned_call(a,'TryFirstFlag',flag,result=boolean);a.emit('JLowZ',done)
        else:
            owned_call(a,'IsFlagOn',flag,result=boolean);a.emit('JLowNZ',done);owned_call(a,'FlagOn',flag)
    bridges=[]
    for key in sorted(doc.tutorial_programs):
        internal=key.startswith(BRIDGE_PREFIX);public=key[len(BRIDGE_PREFIX):] if internal else key
        preset=BY_KEY.get(public)
        if preset is None or preset.blocked:raise ScriptError('Unknown or unfinished tutorial recipe: '+key)
        if preset.table_only:raise ScriptError('A timeline-only recipe cannot be installed in a script.')
        if internal:
            if not preset.read_keys:raise ScriptError('This recipe has no read compatibility checks.')
            bridge_targets(doc);bridges.append(preset);continue
        for fi in script_targets(doc,preset):
            if fi in programs:raise ScriptError('Tutorial recipes overlap the same function.')
            a=Assembly();a.emit('SUSPEND');hook=m.functions[fi].signature.name
            if preset.scene_context:a.emit('CALLBND',imported('EventStart'));a.emit('SUSPEND')
            for n,(call_hook,guard,kind,value) in enumerate(preset.native_calls):
                if call_hook!=hook:continue
                if kind=='flag':set_flag(a,*value);continue
                if kind in ('item','single-item','equip','quest-accept','quest-done'):
                    first_only(a,guard,'reward_done_'+str(n))
                    if kind=='item':
                        item,count=value;owned_call(a,'RunItemGainCount',item,(count,))
                    elif kind=='single-item':owned_call(a,'RunItemGain',value)
                    elif kind in ('quest-accept','quest-done'):
                        if not preset.scene_context:raise ScriptError('Quest transitions require their original event context.')
                        quest_call(a,kind,value)
                    else:
                        person,item=value;a.emit('PGA',constant(item));a.emit('PGA',constant(person))
                        a.emit('CALLSYS',api('hub::unique::HasUnitItem(string&, string&)',(string,string),(3,3),boolean))
                        a.emit('JLowNZ','reward_done_'+str(n))
                        a.emit('PGA',constant(item));a.emit('PGA',constant(person))
                        a.emit('CALLSYS',api('hub::unique::ForceEquipItem(string&, string&)',(string,string),(3,3),boolean))
                    a.emit('SUSPEND')
                    a.label('reward_done_'+str(n));continue
                a.emit('PGA',constant(guard));a.emit('CALLSYS',api('hub::IsActiveFlag(string&)',(string,),(3,),boolean))
                a.emit('JLowNZ','reward_done_'+str(n));set_flag(a,guard,True)
                if kind=='gold':
                    a.emit('PshC4',value);a.emit('CALLSYS',api('hub::ui::GainGoldFund(int)',((68,None,0),),(0,)))
                elif kind=='battalion':
                    a.emit('PGA',constant(value));a.emit('CALLSYS',api('hub::ui::RunRecruitResult(string&)',(string,),(3,)))
                else:raise ScriptError('Unregistered tutorial reward kind.')
                a.emit('SUSPEND');a.label('reward_done_'+str(n))
            for flag in preset.flags:set_flag(a,flag,True)
            for flag in preset.off_flags:set_flag(a,flag,False)
            if preset.read_stages:
                read_mappings(preset)
                stage=next(i for i,(h,reads) in enumerate(preset.read_stages) if h==hook)
                set_flag(a,marker(preset.key+'_stage'+str(stage+1)),True)
            elif preset.read_keys:set_flag(a,marker(preset.key),True)
            if preset.advance:a.emit('CALLSYS',api('hub::ReserveJumpNextTimeline()'));a.emit('SUSPEND')
            if preset.scene_context:a.emit('CALLBND',imported('EventEnd'));a.emit('SUSPEND')
            a.emit('RET',0);code=a.finish()
            programs[fi]=ReviewedProgram(code,4,(4,)) if a in owned_programs else code
    if bridges:
        equals=api('string::opEquals(string&)',(string,),(1,),boolean,('string',''),1)
        active=api('hub::IsActiveFlag(string&)',(string,),(3,),boolean)
        read=api('hub::IsAlreadyRead(string&)',(string,),(3,),boolean)
        mappings=sorted({pair for p in bridges for pair in read_mappings(p)})
        for fi in bridge_targets(doc):
            count=len(m.functions[fi].signature.parameters);a=Assembly();a.emit('SUSPEND')
            for param in range(count):
                success='param_'+str(param)+'_true'
                for n,(key,flag) in enumerate(mappings):
                    next_pair=f'pair_{param}_{n}_next'
                    a.emit('PGA',constant(key));a.emit('PshVPtr',-param);a.emit('CALLSYS',equals);a.emit('JLowZ',next_pair)
                    a.emit('PGA',constant(flag));a.emit('CALLSYS',active);a.emit('JLowNZ',success);a.label(next_pair)
                a.emit('PshVPtr',-param);a.emit('CALLSYS',read)
                if param<count-1:a.emit('JLowZ','return')
                a.label(success)
            a.label('return');a.emit('CpyRtoV4',4);a.emit('CpyVtoR4',4)
            for param in range(count):a.emit('FREE',-param,0)
            a.emit('RET',0);programs[fi]=ReviewedProgram(a.finish(),4)
    return programs,tuple(extra)


def apply_choices(documents,choices):
    from fw_editor import is_choreless
    if is_choreless(documents):
        raise TutorialError('CCK tutorial patches are disabled for Choreless.')
    if not isinstance(choices,dict) or any(k not in BY_KEY or type(v) is not bool for k,v in choices.items()):
        raise TutorialError('Unknown tutorial choice.')
    expanded=dict(choices)
    for key,enabled in choices.items():
        if not enabled:continue
        for required in required_presets(BY_KEY[key]):
            if choices.get(required.key) is False:
                raise TutorialError(BY_KEY[key].title+' requires '+required.title+'. Turn off the dependent bypass first, or enable both.')
            expanded[required.key]=True
    plans=[];snapshots={};changed=0
    for key,disabled in expanded.items():
        preset=BY_KEY[key];state,reason=inspect_state(documents,preset)
        if state not in ('normal','disabled','legacy','repair'):raise TutorialError(preset.title+': '+reason)
        doc=None if preset.table_only else document(documents,preset.script)
        if state not in ('legacy','repair') and disabled==(state=='disabled'):continue
        refs=targets(documents,preset);bridge=document(documents,BRIDGE_SOURCE) if preset.read_keys else None
        plans.append((preset,doc,bridge,disabled,state,refs));changed+=1
        for owner in ([doc] if doc else [])+([bridge] if bridge else [])+[o for o,v,r in refs]:snapshots.setdefault(owner,owner.snapshot_edits())
    try:
        for preset,doc,bridge,disabled,state,refs in plans:
            for _,view,row in refs:
                if state=='legacy':
                    for off in CONTROLLED:view.set(row,view.by_offset[off],view.original(row,view.by_offset[off]))
                if preset.argument_edits:view.set(row,view.by_offset[0x28],patched_args(preset,view,row) if disabled else view.original(row,view.by_offset[0x28]))
            if doc is None:continue
            if disabled:
                doc.tutorial_programs.add(preset.key)
                if bridge:bridge.tutorial_programs.add(BRIDGE_PREFIX+preset.key)
            else:doc.tutorial_programs.discard(preset.key)
            # Keep marker-aware guards after disabling. Existing saves must not
            # lose facilities simply because their introduction was omitted.
        for owner in snapshots:owner.build()
        validate_requirements(documents)
    except Exception:
        for owner,state in snapshots.items():owner.restore_edits(state)
        raise
    return changed


def validate_requirements(documents):
    for preset in PRESETS:
        if not preset.requires or not all(any(d.filename==ref[0] for d in documents.values()) for ref in preset.rows):continue
        try:state=table_state(documents,preset)
        except TutorialError:continue # Unrelated manual event edits retain their ordinary export behavior.
        script=next((d for d in documents.values() if d.filename==preset.script),None)
        if state=='partial':raise TutorialError('Incomplete tutorial command bypass: '+preset.title+'. Repair or restore it before exporting.')
        if state!='hooked' and preset.key not in getattr(script,'tutorial_programs',()):continue
        for required in required_presets(preset):
            if inspect_own_state(documents,required)[0]!='disabled':
                raise TutorialError(preset.title+' requires '+required.title+'. Apply the complete bypass before exporting.')


def validate_export(documents):
    """Reject obsolete shortcuts and missing unlock guards."""
    from fw_editor import is_choreless, check_base_patches
    if is_choreless(documents):
        check_base_patches(documents)
        # Timeline-only presets have no script flag. Recognize actual recipe
        # edits against reviewed rows while leaving pre-existing events alone.
        for preset in PRESETS:
            if not preset.argument_edits and preset.key not in LEGACY:continue
            try:state=table_state(documents,preset)
            except TutorialError:continue
            if state in ('hooked','partial','legacy'):
                raise TutorialError('Remove the CCK tutorial edits before using Choreless: '+preset.title)
        return
    validate_requirements(documents)
    for preset in PRESETS:
        # Command recipes are ordinary source-guarded argument edits. Required
        # companions were checked above; unrelated custom event edits remain valid.
        if preset.table_only:continue
        if preset.key in LEGACY and any(d.filename==preset.rows[0][0] for d in documents.values()):
            try:state=table_state(documents,preset)
            except TutorialError:state=None
            if state=='legacy':raise TutorialError('An old tutorial event-type bypass is present. Review Tools → Forced tutorials and Apply its migration before exporting: '+preset.title)
        script=next((d for d in documents.values() if d.filename==preset.script),None)
        if script and preset.key in getattr(script,'tutorial_programs',()):
            # Active recipes must include their unchanged, reviewed native rows.
            state=table_state(documents,preset)
            if state!=('hooked' if preset.argument_edits else 'normal'):raise TutorialError('An active tutorial recipe conflicts with its timeline: '+preset.title)
            if preset.read_keys:
                bridge=document(documents,BRIDGE_SOURCE);bridge_targets(bridge)
                if BRIDGE_PREFIX+preset.key not in bridge.tutorial_programs:raise TutorialError('A tutorial recipe is missing persistent facility-access checks: '+preset.title)
        elif preset.argument_edits and all(any(d.filename==ref[0] for d in documents.values()) for ref in preset.rows):
            if table_state(documents,preset) in ('hooked','partial'):raise TutorialError('A tutorial entry hook is missing its completion recipe: '+preset.title)
