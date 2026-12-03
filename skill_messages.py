"""Private English skill text, appended to the user's original USen bank."""
from pathlib import Path

BANK_OUTPUT='romfs/Msg/USen/Skill.msbt.zst'
GENERATED_PATHS=frozenset((BANK_OUTPUT,))


def custom_names(documents):
    result={}
    for doc in documents.values():
        for key,data in getattr(doc,'skill_texts',{}).items():
            name,help_=doc.text_keys(key)
            if data['name'] is not None:result[name]=data['name']
            if data['description'] is not None:result[help_]=data['description']
    return result


def build_outputs(documents,sources,names_directory=None):
    from fw_editor import DataError,messages
    from message_append import append_messages
    from script_data import compress
    pending=[]
    for doc in documents.values():
        for key,data in getattr(doc,'skill_texts',{}).items():
            row=doc.by_pid[key];name,help_=doc.text_keys(key)
            for off,label,text,template in [(0x20,name,data['name'],data['name_template']),
                                            (0x30,help_,data['description'],data['help_template'])]:
                if text is None:continue
                if doc.value(row,doc.by_offset[off])!=label:raise DataError('Private skill text reference changed. Use Edit variant text to update it: '+key)
                pending.append((label,text,template))
    if not pending:return {},None
    roots=[]
    if names_directory:roots.append(Path(names_directory))
    for path in sources.values():
        path=Path(path)
        if path.parent.name=='GameData':roots.append(path.parent.parent/'Msg/USen')
    candidates=[]
    for root in roots:
        for folder in (root,root/'USen',root/'Msg/USen',root/'romfs/Msg/USen'):
            for filename in ('Skill.msbt.zst','Skill.msbt'):
                p=folder/filename
                if p.is_file():candidates.append(p.resolve())
    if not candidates:raise DataError('Custom skill text needs the original English Skill.msbt.zst. Use English names to load its USen folder before exporting.')
    source=candidates[0];raw=source.read_bytes();existing=messages(raw);seen=set();additions=[]
    for label,text,template in pending:
        if label in seen:raise DataError('Custom skill message ID collision: '+label)
        seen.add(label)
        if not template:template=next(iter(existing),'')
        if template not in existing:raise DataError('The selected Skill message bank lacks a source template: '+template)
        additions.append((label,text,template))
    result=append_messages(raw,additions,allow_multiline=True)
    if result.startswith(b'MsgStdBn'):result=compress(result)
    return {BANK_OUTPUT:result},source
