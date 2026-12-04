"""MSBT dialogue attributes and a non-executing view of attached scene commands.

Field identities/types were checked against the game's Msg.msbp ATI2/ALB1 schema.
ATO1 supplies the *bank-specific* packed offsets; omitted fields stay omitted.
No command interpreter, game messages or character data are included here.
"""
from dataclasses import dataclass
import re
import struct


FIELD_NAMES = (
    'Condition1', 'Condition2', 'Condition3', 'PID', 'MPID', 'Looks', 'Expression',
    'Event', 'Sound', 'RecollectionDefault', 'First', 'Favorability', 'Still',
    'Jump', 'PartVoice', 'PartVoiceEffect', 'FavorabilityPID', 'LipSync',
    'ConditionConjunction', 'ReferenceJPja', 'ReferenceUSen', 'Section', 'Use',
    'Speaker', 'Voice_Type', 'Voice_Timing', 'Voice_Timing_EN', 'Voice_File_Name',
    'VoicePlay_JP', 'VoicePlay_EN', 'USen_Status', 'USen_Direction', 'USen_Batch',
    'USen_Voice_Tech', 'NOE_Translation', 'Audio_Check_Notes', 'Rercording',
    'Check', 'PIDComment', 'PIDComment_EN', 'ExpressionComment_EN',
)
ENUM_FIELDS = {11, 14, 15, 17, 18, 21, 22, 23, 24, 30, 32, 34}
ENUM_LISTS = {field: i for i, field in enumerate(sorted(ENUM_FIELDS))}
FIELD_TITLES = {
    'PID': 'Speaker / actor ID', 'MPID': 'Displayed name override',
    'Looks': 'Appearance', 'Expression': 'Expression / reaction',
    'Event': 'Scene commands', 'Sound': 'Sound commands',
    'PartVoice': 'Reaction voice', 'PartVoiceEffect': 'Voice effect',
    'Still': 'Still image', 'Jump': 'Jump target', 'First': 'First / initial state',
    'Favorability': 'Support reaction', 'FavorabilityPID': 'Support target',
    'LipSync': 'Lip sync', 'ConditionConjunction': 'Condition combination',
}


class DialogueAttributes:
    """Strict schema recognition; an unknown schema never prevents text editing."""
    def __init__(self, bank):
        self.bank = bank
        self.fields = {}
        self.values = []
        self.reason = 'No supported dialogue attributes in this bank.'
        raw = bank.parts.get(b'ATR1', b'')
        ato = bank.parts.get(b'ATO1', b'')
        if len(ato) != 4 * len(FIELD_NAMES) or len(raw) < 8:
            return
        count, self.stride = struct.unpack_from('<II', raw)
        if count != bank.count or 8 + count * self.stride > len(raw):
            return
        offsets = struct.unpack('<41I', ato)
        at = 0
        fields = {}
        for i, offset in enumerate(offsets):
            if offset == 0xffffffff:
                continue
            width = 1 if i in ENUM_FIELDS else 4
            if offset != at:
                return
            fields[FIELD_NAMES[i]] = (offset, width)
            at += width
        if at != self.stride or not fields:
            return
        end = 8 + count * self.stride
        values = []
        try:
            for i in range(count):
                row = {}
                for name, (offset, width) in fields.items():
                    pos = 8 + i * self.stride + offset
                    if width == 1:
                        value = raw[pos]
                    else:
                        pointer = struct.unpack_from('<I', raw, pos)[0]
                        if not end <= pointer < len(raw):
                            raise ValueError('Attribute string points outside the string pool.')
                        stop = pointer
                        while stop + bank.unit <= len(raw) and raw[stop:stop + bank.unit] != b'\0' * bank.unit:
                            stop += bank.unit
                        if stop + bank.unit > len(raw):
                            raise ValueError('Unterminated dialogue attribute.')
                        value = raw[pointer:stop].decode(bank.encoding)
                    row[name] = value
                values.append(row)
        except (ValueError, UnicodeError, struct.error):
            self.reason = 'Dialogue attribute strings are invalid; attributes are read-only.'
            return
        self.fields = fields
        self.values = values
        self.reason = ''

    def validate(self, index, name, value):
        from text_data import error, LIMIT
        if type(index) is not int or not 0 <= index < self.bank.count or name not in self.fields:
            error('Unknown dialogue attribute or message index.')
        if self.fields[name][1] == 1:
            if type(value) is not int or not 0 <= value <= 255:
                error('Dialogue enum values must be integers from 0 to 255.')
        elif not isinstance(value, str) or '\0' in value:
            error('Dialogue attributes must be text without NUL characters.')
        else:
            try:
                encoded = value.encode(self.bank.encoding)
            except UnicodeError:
                error('Dialogue attribute contains invalid Unicode.')
            if len(encoded) > LIMIT:
                error('Dialogue attribute exceeds the supported size limit.')

    def build(self, changes):
        from text_data import LIMIT, error
        result = bytearray(self.bank.parts.get(b'ATR1', b''))
        strings = {}
        for (index, name), value in sorted(changes.items()):
            self.validate(index, name, value)
            offset, width = self.fields[name]
            at = 8 + index * self.stride + offset
            if width == 1:
                result[at] = value
            else:
                if value not in strings:
                    strings[value] = len(result)
                    result.extend(value.encode(self.bank.encoding) + b'\0' * self.bank.unit)
                struct.pack_into('<I', result, at, strings[value])
            if len(result) > LIMIT:
                error('Dialogue attributes exceed the supported size limit.')
        return bytes(result)


def enum_choices(source):
    """Read optional enum names from the user's Msg.msbp; never ship its contents."""
    from pathlib import Path
    path = Path(source).parent / 'Msg.msbp'
    if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        return {}
    try:
        raw = path.read_bytes()
        if raw[:10] != b'MsgPrjBn\xff\xfe' or raw[12] != 0:
            return {}
        at = 32
        parts = {}
        for _ in range(struct.unpack_from('<H', raw, 14)[0]):
            size = struct.unpack_from('<I', raw, at + 4)[0]
            end = at + 16 + size
            if end > len(raw):
                return {}
            key=raw[at:at + 4]
            if key in parts:return {}
            parts[key] = raw[at + 16:end]
            at = (end + 15) & ~15
        data=parts.get(b'ALI2');types=parts.get(b'ATI2',b'');labels=parts.get(b'ALB1',b'')
        if data is None or struct.unpack_from('<I', data)[0] != 12 or len(types)!=332 or struct.unpack_from('<I',types)[0]!=41:
            return {}
        # A different project's twelve enum lists must not acquire FW field names.
        names={};buckets=struct.unpack_from('<I',labels)[0]
        if not 1<=buckets<=4096 or 4+buckets*8>len(labels):return {}
        for i in range(buckets):
            amount,pos=struct.unpack_from('<II',labels,4+i*8)
            if amount>41:return {}
            for _ in range(amount):
                length=labels[pos];stop=pos+1+length
                index=struct.unpack_from('<I',labels,stop)[0]
                if index in names:return {}
                names[index]=labels[pos+1:stop].decode('utf8');pos=stop+4
        if names!={i:name for i,name in enumerate(FIELD_NAMES)}:return {}
        offset=0
        for i in range(41):
            kind,list_index,stored_offset=struct.unpack_from('<HHI',types,4+i*8)
            if (kind,list_index,stored_offset)!=(9 if i in ENUM_FIELDS else 8,ENUM_LISTS.get(i,0),offset):return {}
            offset+=1 if i in ENUM_FIELDS else 4
        result = {}
        for field, list_index in ENUM_LISTS.items():
            base = struct.unpack_from('<I', data, 4 + list_index * 4)[0]
            count = struct.unpack_from('<I', data, base)[0]
            if count > 256 or base + 4 + count * 4 > len(data):
                return {}
            choices = []
            for i in range(count):
                ptr = base + struct.unpack_from('<I', data, base + 4 + i * 4)[0]
                stop = data.find(b'\0', ptr)
                if not base + 4 + count * 4 <= ptr <= stop < len(data):
                    return {}
                choices.append(data[ptr:stop].decode('utf8'))
            result[FIELD_NAMES[field]] = tuple(choices)
        return result
    except (ValueError, UnicodeError, struct.error, OSError, IndexError):
        return {}


COMMANDS = {
    'キャラモーション再生': ('Motion / expression', ('Actor', 'Expression', 'Motion', 'Blend / time')),
    '拠点_キャラモーション再生': ('Base motion / expression', ('Actor', 'Expression', 'Motion', 'Blend / time')),
    'キャラ配置': ('Place actor', ('Actor', 'Position')),
    'キャラ再配置': ('Reposition actor', ('Actor', 'Position')),
    'キャラ配置調整': ('Adjust position', ('Actor', 'X', 'Y', 'Z', 'Rotation')),
    'キャラ表示切替': ('Actor visibility', ('Actor', 'Visible')),
    'キャラ回転': ('Rotate actor', ('Actor', 'Rotation')),
    'キャラ視線': ('Look at', ('Actor', 'Target', 'Time', 'Blend')),
    'キャラカメラ': ('Character camera', ('Camera', 'Actor', 'Movement')),
    'ウェイト': ('Wait', ('Time', 'Option')),
    'フェードイン': ('Fade in', ('Time',)),
    'フェードアウト': ('Fade out', ('Time',)),
    'マップ': ('Map', ('Map',)),
    'Play': ('Play sound / music', ('Cue', 'Option')),
    'Stop': ('Stop sound / music', ('Cue', 'Fade')),
    'SetSlotVol': ('Sound volume', ('Slot', 'Volume', 'Time')),
    '会話中断': ('Dialogue interruption', ()),
}
EXPRESSIONS = {
    '通常': 'Normal', '驚き': 'Surprised', '落ち込み': 'Downcast', '困り': 'Troubled',
    'ニコ': 'Smile', '歓喜': 'Joy', '怒り': 'Anger', '悲しみ': 'Sadness',
    '深刻': 'Serious', '悲しみ否定': 'Sad / deny', '悲しみ同意': 'Sad / agree',
}


@dataclass(frozen=True)
class Command:
    line: int
    raw: str
    name: str
    arguments: tuple
    prefix: str = ''
    suffix: str = ''

    @property
    def title(self):
        if self.raw.lstrip().startswith('//'):
            return 'Comment'
        if self.raw.strip() == '*':
            return 'Timing marker (*)'
        return COMMANDS.get(self.name, (self.name or 'Raw command', ()))[0]

    @property
    def argument_titles(self):
        return COMMANDS.get(self.name, ('', ()))[1]

    @property
    def readable(self):
        return ' · '.join(EXPRESSIONS.get(a.strip(), a.strip()) for a in self.arguments) or self.raw


def commands(text):
    """Preserve every source line. Recognition adds labels, never executes code."""
    rows = []
    for i, raw in enumerate(text.splitlines()):
        if not raw.strip():
            continue
        match = re.fullmatch(r'(\s*\*?\s*)([^()/]+?)\((.*)\)(\s*(?://.*)?)', raw)
        if match:
            prefix, name, args, suffix = match.groups()
            # Complex/nested/quoted calls stay raw instead of using an unsafe split.
            simple = not any(c in args for c in '()"\'')
            values = tuple(args.split(',')) if simple and args else ()
            rows.append(Command(i, raw, name.strip(), values, prefix, suffix))
        else:
            rows.append(Command(i, raw, raw.strip(), ()))
    return tuple(rows)


def replace_command(text, line, replacement):
    from text_data import error
    if '\n' in replacement or '\r' in replacement or '\0' in replacement:
        error('A command row must be a single line without NUL characters.')
    lines = text.splitlines(keepends=True)
    if type(line) is not int or not 0 <= line < len(lines):
        error('Unknown command line.')
    old = lines[line]
    ending = '\r\n' if old.endswith('\r\n') else '\n' if old.endswith('\n') else '\r' if old.endswith('\r') else ''
    lines[line] = replacement + ending
    return ''.join(lines)


def scene_key(names, index):
    """Label-family grouping only; not a claim about branches or runtime order."""
    if not names:
        return f'#{index}'
    return re.sub(r'_\d{3,}$', '', names[0])


def speaker(values, names, actors):
    override = values.get('MPID', '')
    native = values.get('PID', '')
    if override:
        return names.get(override, names.get('MPID_' + override, override))
    pid = native if native.startswith('PID_') else 'PID_' + native
    return actors.get(pid, native) or 'Unspecified'
