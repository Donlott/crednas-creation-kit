"""Lossless MSBT text editing. Opaque engine controls stay protected byte tokens."""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
from pathlib import Path,PurePosixPath
import re
import struct

TOKEN=re.compile(r'⟦C([0-9]{4,})⟧')
LANGUAGE=re.compile(r'[A-Z]{2}[a-z]{2}')
LIMIT=64*1024*1024


def error(message):
    from fw_editor import DataError
    raise DataError(message)


def valid_source(name):
    if not isinstance(name,str) or '\\' in name or ':' in name or any(ord(c)<32 for c in name):return False
    p=PurePosixPath(name)
    return (not p.is_absolute() and len(p.parts)>=3 and p.parts[0]=='Msg'
            and LANGUAGE.fullmatch(p.parts[1]) is not None
            and all(x not in ('','.','..') for x in name.split('/'))
            and name.endswith('.msbt.zst'))


def logical_name(name):return name.removesuffix('.zst')


@dataclass(frozen=True)
class Control:
    marker:str
    raw:bytes
    summary:str


class MessageBank:
    def __init__(self,source):
        from fw_editor import decompress
        self.source=bytes(source)
        self.raw=decompress(source) if not source.startswith(b'MsgStdBn') else bytes(source)
        raw=self.raw
        if len(raw)<32 or len(raw)>LIMIT or raw[:10]!=b'MsgStdBn\xff\xfe' or raw[12] not in (0,1):
            error('Text editor supports little-endian UTF-8/UTF-16 MSBT banks up to 64 MiB.')
        if struct.unpack_from('<I',raw,18)[0]!=len(raw):error('Message file size does not match its header.')
        self.encoding='utf-8' if raw[12]==0 else 'utf-16le';self.unit=1 if raw[12]==0 else 2
        self.sections=[];self.parts={};at=32
        for _ in range(struct.unpack_from('<H',raw,14)[0]):
            if at+16>len(raw):error('Truncated MSBT section header.')
            header=raw[at:at+16];size=struct.unpack_from('<I',header,4)[0];end=at+16+size;aligned=(end+15)&~15
            if end>len(raw) or aligned>len(raw) or header[:4] in self.parts:error('Invalid or duplicate MSBT section.')
            payload=raw[at+16:end];self.parts[header[:4]]=payload
            self.sections.append((header,payload,raw[end:aligned]));at=aligned
        if at!=len(raw) or not {b'LBL1',b'TXT2'}<=self.parts.keys():error('Invalid MSBT sections or trailing data.')
        txt=self.parts[b'TXT2']
        if len(txt)<4:error('Missing message count.')
        self.count=struct.unpack_from('<I',txt)[0]
        if self.count>1_000_000 or 4+4*self.count>len(txt):error('Invalid message count.')
        self.offsets=list(struct.unpack_from(f'<{self.count}I',txt,4));start=4+4*self.count
        if any(o<start or o>=len(txt) or (self.unit==2 and o%2) for o in self.offsets):error('Invalid message text offset.')
        self.prefix=txt[start:min(self.offsets,default=len(txt))]
        bounds=sorted(set(self.offsets));ends=dict(zip(bounds,bounds[1:]+[len(txt)]))
        self.chunks=[txt[o:ends[o]] for o in self.offsets]
        self.texts=[];self.controls=[];self.tails=[]
        for chunk in self.chunks:
            text,controls,tail=self.decode(chunk)
            self.texts.append(text);self.controls.append(controls);self.tails.append(tail)
        self.labels={};self.names=[[] for _ in range(self.count)];lbl=self.parts[b'LBL1']
        if len(lbl)<4:error('Missing MSBT labels.')
        buckets=struct.unpack_from('<I',lbl)[0]
        if not 1<=buckets<=65536 or 4+8*buckets>len(lbl):error('Invalid MSBT label buckets.')
        for i in range(buckets):
            amount,pos=struct.unpack_from('<II',lbl,4+i*8)
            if amount>self.count+len(lbl)//5:error('Invalid MSBT label count.')
            for _ in range(amount):
                if pos>=len(lbl):error('Invalid MSBT label offset.')
                length=lbl[pos];end=pos+1+length
                if end+4>len(lbl):error('Truncated MSBT label.')
                try:name=lbl[pos+1:end].decode('utf8')
                except UnicodeError:error('Invalid MSBT label encoding.')
                index=struct.unpack_from('<I',lbl,end)[0]
                if index>=self.count or name in self.labels:error('Duplicate MSBT label or invalid message index.')
                self.labels[name]=index;self.names[index].append(name);pos=end+4
        self.plains=[self.plain(t) for t in self.texts]
        from dialogue_data import DialogueAttributes
        self.dialogue=DialogueAttributes(self)

    def decode(self,chunk):
        at=0;begin=0;out=[];controls=[]
        def literal(end):
            try:value=chunk[begin:end].decode(self.encoding)
            except UnicodeError:error('Invalid message text encoding.')
            if TOKEN.search(value):error('Original message contains a reserved CCK control marker.')
            out.append(value)
        while at+self.unit<=len(chunk):
            code=int.from_bytes(chunk[at:at+self.unit],'little')
            if code==0:
                literal(at);return ''.join(out),tuple(controls),chunk[at:]
            if code in (14,15) or (code<32 and code not in (9,10,13)):
                literal(at);width=self.unit+(6 if code==14 else 4 if code==15 else 0)
                if at+width>len(chunk):error('Truncated message control code.')
                if code in (14,15):
                    group,kind=struct.unpack_from('<HH',chunk,at+self.unit)
                    summary=f'{"Start" if code==14 else "End"} control · group {group}, type {kind}'
                    if code==14:width+=struct.unpack_from('<H',chunk,at+self.unit+4)[0]
                else:summary=f'Control character U+{code:04X}'
                if at+width>len(chunk) or (self.unit==2 and width%2):error('Invalid message control payload size.')
                marker=f'⟦C{len(controls):04d}⟧';controls.append(Control(marker,chunk[at:at+width],summary))
                out.append(marker);at+=width;begin=at
            else:at+=self.unit
        error('Message has no terminating NUL character.')

    @staticmethod
    def plain(text):return TOKEN.sub('',text)

    def encode(self,index,text):
        if type(index) is not int or not 0<=index<self.count:error('Unknown message index.')
        if not isinstance(text,str) or any(ord(c)<32 and c not in '\n\r\t' for c in text):error('Text cannot contain raw control characters. Keep the protected control markers.')
        controls=self.controls[index];markers=[m.group() for m in TOKEN.finditer(text)]
        if markers!=[c.marker for c in controls]:error('Keep every protected control marker exactly once and in its original order. You can edit the text around them.')
        pieces=[];at=0
        try:
            for control,match in zip(controls,TOKEN.finditer(text)):
                pieces.extend((text[at:match.start()].encode(self.encoding),control.raw));at=match.end()
            pieces.append(text[at:].encode(self.encoding))
        except UnicodeError:error('Text contains an invalid Unicode character.')
        data=b''.join(pieces)+self.tails[index]
        if len(data)>LIMIT:error('Message exceeds the supported size limit.')
        return data

    def build(self,changes,attribute_changes=None):
        attribute_changes=attribute_changes or {}
        if not changes and not attribute_changes:return self.source
        chunks=list(self.chunks)
        for index,text in changes.items():chunks[index]=self.encode(index,text)
        txt=bytearray(struct.pack('<I',self.count)+b'\0'*(4*self.count)+self.prefix);cache={}
        for i,chunk in enumerate(chunks):
            identity=(self.offsets[i],chunk)
            if identity not in cache:cache[identity]=len(txt);txt.extend(chunk)
            struct.pack_into('<I',txt,4+4*i,cache[identity])
        attributes=self.dialogue.build(attribute_changes) if attribute_changes else self.parts.get(b'ATR1')
        result=bytearray(self.raw[:32])
        for header,payload,padding in self.sections:
            value=bytes(txt) if header[:4]==b'TXT2' and changes else attributes if header[:4]==b'ATR1' else payload
            head=bytearray(header);struct.pack_into('<I',head,4,len(value));result.extend(head+value)
            size=-len(result)%16;result.extend(padding if len(padding)==size else b'\xab'*size)
        if len(result)>LIMIT:error('Message bank exceeds the supported size limit.')
        struct.pack_into('<I',result,18,len(result));result=bytes(result)
        # Reparse and verify edits, all untouched entries and opaque controls.
        checked=MessageBank(result)
        if checked.labels!=self.labels or checked.count!=self.count:error('Text export changed message identities.')
        for i,chunk in enumerate(chunks):
            if checked.chunks[i]!=chunk:error('Text export failed byte-preservation verification.')
        if attribute_changes:
            if checked.parts.get(b'ATR1')!=attributes or not checked.dialogue.fields:error('Dialogue export failed verification.')
            for i,row in enumerate(self.dialogue.values):
                for name,value in row.items():
                    if checked.dialogue.values[i][name]!=attribute_changes.get((i,name),value):error('Dialogue export changed an unrelated attribute.')
        if self.source.startswith(b'MsgStdBn'):return result
        from script_data import compress
        return compress(result)


class MessageDocument:
    prefix='MESSAGE_';records=();fields=();views={}
    def __init__(self,raw,filename,source_path=None):
        if not valid_source(filename):error('Invalid message-bank output path.')
        self.raw=bytes(raw);self.filename=filename;self.source_path=Path(source_path).resolve() if source_path else None
        self.fingerprint=hashlib.sha256(raw).hexdigest();self.bank=MessageBank(raw);self.changes={};self.attribute_changes={}
        self.language=PurePosixPath(filename).parts[1]
    @property
    def modified(self):return bool(self.changes or self.attribute_changes)
    def edited_at(self,index):return index in self.changes or any(i==index for i,_ in self.attribute_changes)
    def attributes_at(self,index):
        if not self.bank.dialogue.fields:return {}
        if type(index) is not int or not 0<=index<self.bank.count:error('Unknown message index.')
        return {name:self.attribute_changes.get((index,name),value) for name,value in self.bank.dialogue.values[index].items()}
    def set_attributes(self,index,values):
        if not isinstance(values,dict):error('Dialogue attributes must be a field dictionary.')
        for name,value in values.items():self.bank.dialogue.validate(index,name,value)
        for name,value in values.items():
            key=(index,name)
            if value==self.bank.dialogue.values[index][name]:self.attribute_changes.pop(key,None)
            else:self.attribute_changes[key]=value
    def set_entry(self,index,text,attributes):
        # Validate both first so an invalid pending text/control never half-applies a speaker edit.
        self.bank.encode(index,text)
        for name,value in attributes.items():self.bank.dialogue.validate(index,name,value)
        self.set_text(index,text);self.set_attributes(index,attributes)
    def value_at(self,index):return self.changes.get(index,self.bank.texts[index])
    def set_text(self,index,value):
        self.bank.encode(index,value)
        if value==self.bank.texts[index]:self.changes.pop(index,None)
        else:self.changes[index]=value
    def reset(self,index):
        self.changes.pop(index,None);self.attribute_changes={k:v for k,v in self.attribute_changes.items() if k[0]!=index}
    def clear_edits(self):self.changes={};self.attribute_changes={}
    def snapshot_edits(self):return deepcopy((self.changes,self.attribute_changes))
    def restore_edits(self,state):self.changes,self.attribute_changes=deepcopy(state)
    def build(self):
        from script_data import compress
        result=self.bank.build(self.changes,self.attribute_changes)
        return compress(result) if result.startswith(b'MsgStdBn') else result
    def apply_to_generated(self,raw):
        other=MessageBank(raw)
        if other.encoding!=self.bank.encoding or other.count<self.bank.count or any(other.labels.get(k)!=v for k,v in self.bank.labels.items()) or other.chunks[:self.bank.count]!=self.bank.chunks:
            error('The text editor and generated purchase/skill text use different original message banks. Load matching sources before exporting.')
        if self.attribute_changes and (other.dialogue.fields!=self.bank.dialogue.fields or other.dialogue.values[:self.bank.count]!=self.bank.dialogue.values):
            error('Generated messages use different original dialogue attributes.')
        return other.build(self.changes,self.attribute_changes)
    def project(self):
        data={'format':'fw-message-edits-v2' if self.attribute_changes else 'fw-message-edits-v1','source_file':self.filename,'source_sha256':self.fingerprint,
              'changes':[{'index':i,'text':v} for i,v in sorted(self.changes.items())]}
        if self.attribute_changes:
            data['attribute_changes']=[{'index':i,'field':f,'value':v} for (i,f),v in sorted(self.attribute_changes.items())]
        if self.source_path:data['source_path']=str(self.source_path)
        return data
    def load_project(self,data):
        if not isinstance(data,dict) or data.get('format') not in ('fw-message-edits-v1','fw-message-edits-v2') or data.get('source_file')!=self.filename or data.get('source_sha256')!=self.fingerprint:error('Text project belongs to a different original message bank.')
        edits=data.get('changes');trial={}
        if not isinstance(edits,list):error('Invalid message edits.')
        for item in edits:
            if not isinstance(item,dict) or set(item)!={'index','text'} or type(item['index']) is not int or item['index'] in trial:error('Invalid or duplicate message edit.')
            i=item['index'];self.bank.encode(i,item['text'])
            if item['text']!=self.bank.texts[i]:trial[i]=item['text']
        attributes=data.get('attribute_changes',[]);attr_trial={}
        if not isinstance(attributes,list):error('Invalid dialogue attribute edits.')
        for item in attributes:
            if not isinstance(item,dict) or set(item)!={'index','field','value'} or type(item['index']) is not int or not isinstance(item['field'],str):error('Invalid dialogue attribute edit.')
            i,f,v=item['index'],item['field'],item['value'];key=(i,f)
            if key in attr_trial:error('Duplicate dialogue attribute edit.')
            self.bank.dialogue.validate(i,f,v)
            attr_trial[key]=v
        self.changes=trial
        self.attribute_changes={k:v for k,v in attr_trial.items() if v!=self.bank.dialogue.values[k[0]][k[1]]}


def discover(root,language='USen'):
    root=Path(root).resolve()
    if not LANGUAGE.fullmatch(language):error('Language codes use four letters, such as USen or JPja.')
    paths=[root] if root.is_file() else sorted(set(root.rglob('*.msbt'))|set(root.rglob('*.msbt.zst')))
    found=[]
    for p in paths:
        if not p.is_file() or not p.name.endswith(('.msbt','.msbt.zst')):continue
        if p.name.endswith('.msbt') and p.with_suffix('.msbt.zst').is_file():continue
        ancestors=list(p.parents);msg=next((x for x in ancestors if x.name=='Msg'),None)
        lang=next((x for x in ancestors if LANGUAGE.fullmatch(x.name)),None)
        if msg:
            relative=p.relative_to(msg).as_posix();name='Msg/'+relative
        elif lang:name='Msg/'+lang.name+'/'+p.relative_to(lang).as_posix()
        else:name='Msg/'+language+'/'+(p.name if root.is_file() else p.relative_to(root).as_posix())
        if name.endswith('.msbt'):name+='.zst'
        if not valid_source(name):error('Cannot determine a valid language/source path for '+str(p))
        found.append((p,name))
    return tuple(found)


def prepare_project(documents,sources,base,project):
    payload=project.get('documents',{}) if isinstance(project,dict) else {}
    if project.get('format') in ('fw-message-edits-v1','fw-message-edits-v2'):payload={project.get('source_file'):project}
    if not isinstance(payload,dict):return
    pending=[]
    for filename,data in payload.items():
        if not isinstance(filename,str) or not filename.startswith('Msg/'):continue
        if not valid_source(filename):error('Invalid message path in project.')
        if any(d.filename==filename for d in documents.values()):continue
        roots=[Path(base),Path(base).parent]
        candidates=[r/filename for r in roots]+[r/filename.removesuffix('.zst') for r in roots]
        if isinstance(data,dict) and isinstance(data.get('source_path'),str):
            remembered=Path(data['source_path'])
            if logical_name(remembered.name)!=logical_name(PurePosixPath(filename).name):error('Remembered message path does not match its source filename.')
            candidates.append(remembered)
        source=None;raw=None
        for candidate in candidates:
            if not candidate.is_file():continue
            if candidate.stat().st_size>LIMIT:error('Original message bank exceeds 64 MiB.')
            trial=candidate.read_bytes()
            if hashlib.sha256(trial).hexdigest()==data.get('source_sha256'):
                source=candidate.resolve();raw=trial;break
        if source is None:error('Matching original message bank is missing or has changed: '+filename+'\nOpen the matching original folder in Text Editor before loading the project.')
        doc=MessageDocument(raw,filename,source);doc.load_project(data)
        pending.append((filename,source,doc))
    for filename,source,doc in pending:
        documents['Text · '+filename]=doc;sources['Text · '+filename]=source


def edited_names(documents):
    result={}
    for doc in documents.values():
        if isinstance(doc,MessageDocument) and doc.language=='USen':
            for i,text in doc.changes.items():
                for name in doc.bank.names[i]:result[name]=doc.bank.plain(text)
    return result


def references(documents,label):
    from skill_index import document_views,strings
    match=re.compile(r'(?<![A-Za-z0-9_])'+re.escape(label)+r'(?![A-Za-z0-9_])')
    result=[]
    for module,doc in document_views(documents):
        for row in doc.records:
            for field in doc.fields:
                for path,value in strings(doc.value(row,field)):
                    if match.search(value):result.append((doc.filename,module,row.pid,field.label+path))
    return result
