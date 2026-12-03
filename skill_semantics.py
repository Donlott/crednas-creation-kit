"""Read-only interpretations of FW 1.00 skill fields, derived from user data.

No record catalogue or game assets are bundled here. Native-checked operations
are distinguished from description/data comparisons and provisional mappings.
All summaries take a value getter so unsaved edits and custom skills work too.
"""

COMPARISONS = {0: 'disabled / always passes', 1: '=', 2: '≠', 3: '≤', 4: '≥', 5: '<', 6: '>'}
OPERANDS = {
    1001: 'Str', 1002: 'Mag', 1003: 'Dex', 1004: 'Spd', 1005: 'Lck',
    1006: 'Def', 1007: 'Res', 1008: 'Cha', 1009: 'Sight', 1010: 'Mov',
    1012: 'current HP', 1013: 'max HP', 1014: 'half max HP (rounded down)',
    1015: 'level', 1016: 'random roll 0–99', 1017: 'random roll 0–199',
    1018: 'random roll 0–299', 1019: 'AS', 1020: 'combat distance',
    1021: 'battle damage-related value (provisional)', 1022: 'computed Hit',
    1026: 'available attack count', 1027: 'attack / follow-up sequence number',
}
TIMINGS = {
    0: 'No explicit stage; may be a container or engine marker',
    2: 'Continuous / passive modifier', 3: 'Combat setup / before combat',
    4: 'During-combat modifier / setup', 5: 'Combat-art calculation',
    6: 'Effectiveness calculation', 7: 'Attack setup / early strike',
    8: 'Attack-stage modifier', 11: 'After avoiding an attack',
    13: 'After combat', 14: 'Area / aura distribution', 15: 'Start of own phase',
    16: 'Enemy-phase setup', 17: 'Attack / damage calculation',
    18: 'Hit / damage resolution', 19: 'Critical-hit-related event',
}
EFFECTS = {
    0: 'No explicit effect operation; inspect stats, links and engine markers',
    1: 'Effectiveness marker; exact strength unresolved',
    2: 'Effectiveness marker; exact strength unresolved',
    3: 'Range adjustment', 9: 'Flat HP healing / healing addition',
    10: 'Max-HP percentage healing', 19: 'Choose a linked effect; weights unresolved',
    21: 'Build modifier', 23: 'Lethal-damage survival',
    25: 'Damage percentage multiplier', 27: 'Terrain movement-cost adjustment',
    29: 'Equipment-weight percentage multiplier', 31: 'Remove linked effects',
    40: 'Additional Staggering Blow uses', 49: 'Damage override / nullification',
}
TYPES = {0: 'Internal component / marker', 1: 'Equippable passive',
         2: 'Combat art', 3: 'Blaze Art', 10: 'Innate / personal skill'}
PERIODS = {1: 'map / battle lifetime', 3: 'own-phase expiry',
           6: 'combat-related expiry', 8: 'special completion event (unresolved)'}
LINKS = {0x1f0: 'Attached / co-learned component', 0x200: 'Granted / triggered effect',
         0x210: 'Resistance link', 0x220: 'Burst alternate (not always active)',
         0x2b8: 'Combat-art upgrade (not always active)'}
COMBAT_STATS = ('Physical attack', 'Magic attack', 'Physical defense', 'Magic defense',
                'Hit', 'Avoid', 'Critical', 'Critical avoid', 'Attack speed')
UNIT_STATS = ('HP', 'Strength', 'Magic', 'Dexterity', 'Speed', 'Luck', 'Defense',
              'Resistance', 'Charm', 'Sight', 'Movement')
STAT_BLOCKS = ((0x14a, 2, COMBAT_STATS, 'flat'), (0x15c, 4, COMBAT_STATS, 'scale'),
               (0x180, 2, UNIT_STATS, 'flat'), (0x198, 4, UNIT_STATS, 'scale'),
               (0x1c4, 2, UNIT_STATS, 'unknown'), (0x1da, 2, UNIT_STATS, 'growth'))
LABELS = {
    0x38: 'Description arguments (text only)', 0x73: 'Timing / event code',
    0x74: 'Combat initiation / phase', 0x75: 'Strike role',
    0xfa: 'Effect operation', 0x100: 'Effect parameters',
    0x119: 'Stack limit', 0x120: 'Expiry event selectors',
    0x130: 'Lifetime counter', 0x1f0: 'Attached / co-learned skills',
    0x220: 'Burst alternate skill', 0x2b8: 'Combat-art upgrade link',
}
for _start, _number in ((0x76, 1), (0x7e, 2)):
    for _delta, _title in ((0, 'participant'), (2, 'left operand'),
                           (4, 'comparison'), (6, 'right operand')):
        LABELS[_start + _delta] = f'Check {_number}: {_title}'


def operand(value):
    if value <= 1000:
        return str(value)
    return OPERANDS.get(value, f'Unknown operand selector {value}')


def participant(value):
    if value == 3:
        return 'Current evaluated participant'
    if value == 7:
        return 'Current minus other participant (left operand)'
    return f'Other evaluated participant (selector {value})'


def condition(get, start):
    """The native comparison evaluates two operands; do not combine clauses."""
    side, left, compare, right = (get(start + delta) for delta in (0, 2, 4, 6))
    if compare == 0:
        return 'Disabled / always passes'
    lhs = operand(left)
    if side == 7:
        lhs = f'({lhs} of current − {lhs} of other)'
    text = f'{lhs} {COMPARISONS.get(compare, f"[unknown comparison {compare}]")} {operand(right)}'
    text += f' · {participant(side)}'
    if side != 7 and left in (1016, 1017, 1018) and compare == 5:
        scale = {1016: 100, 1017: 200, 1018: 300}[left]
        if right <= 1000:
            chance = f'{min(100, max(0, 100 * right / scale)):g}%'
        elif right not in OPERANDS or right in (1016, 1017, 1018):
            chance = None
        else:
            chance = operand(right) + (f' ÷ {scale // 100}' if scale != 100 else '') + '%'
        if chance:
            text += f' → nominal {chance} activation chance'
    return text


def effect(get):
    code, values = get(0xfa), get(0x100)
    title = EFFECTS.get(code, f'Unknown effect operation {code}')
    if not values:
        return title
    n = values[0]
    if code == 25:
        title = f'Damage scale ×{n / 100:g} ({n}% of damage)'
        if 0 <= n < 100:
            title += f' · {100 - n}% reduction'
        elif n > 100:
            title += f' · {n - 100}% increase'
        title += '; action / recipient context selects incoming or outgoing damage'
    elif code == 29:
        title = f'Equipment weight ×{n / 100:g} ({n}%)'
    elif code == 10:
        title = f'Heal {n}% of evaluated max HP; positive healing rounds up (native-checked)'
    elif code in (3, 9, 21, 27, 40):
        title += f' {n:+d}'
    elif code == 49:
        title += f' · operand {n}; not percentage scaling'
    else:
        return f'{title} · raw parameters {values}'
    if len(values) > 1:
        title += f' · additional parameters unresolved: {values[1:]}'
    return title


def stat_info(offset):
    for start, step, names, mode in STAT_BLOCKS:
        index, remainder = divmod(offset - start, step)
        if remainder == 0 and 0 <= index < len(names):
            return names[index], mode
    return None


def stat_text(offset, value):
    info = stat_info(offset)
    if not info:
        return ''
    name, mode = info
    if mode == 'flat':
        return f'{name} {value:+g} flat points'
    if mode == 'scale':
        return f'{name} ×{value:g} ({value * 100:g}%); 1 is neutral'
    if mode == 'growth':
        return f'{name} growth {value:+g} percentage points? [inferred; not gameplay-verified]'
    return f'{name}: raw signed value {value:g}; purpose unknown'


def stat_changes(get):
    result = []
    for start, step, names, mode in STAT_BLOCKS:
        for index in range(len(names)):
            offset = start + index * step
            value = get(offset)
            if value != (1 if mode == 'scale' else 0):
                result.append((offset, stat_text(offset, value)))
    return result


def value_hint(offset, value, get):
    """Human reading only. Never converts values or writes to a document."""
    if offset == 0x68:
        return TYPES.get(value, f'Unmapped type {value}')
    if offset == 0x73:
        return TIMINGS.get(value, f'Unmapped timing {value}') + ' [provisional stage mapping]'
    if offset == 0x74:
        return {0: 'No explicit initiation / phase filter', 2: 'Enemy phase [inferred]',
                3: 'This side initiates combat [inferred]',
                4: 'Other side initiates combat [inferred]'}.get(value, f'Unmapped stance {value}')
    if offset == 0x75:
        return {0: 'No explicit strike-role filter', 1: 'Dealing a strike [inferred]',
                2: 'Receiving a strike [inferred]'}.get(value, f'Unmapped strike role {value}')
    if offset in (0xfa, 0x100):
        return effect(get) + (' [description/data comparison]' if get(0xfa) not in (0, 9, 10) else '')
    for start in (0x76, 0x7e):
        if offset == start:
            return participant(value) + ' · context-relative, not always the skill owner'
        if offset in (start + 2, start + 6):
            return operand(value) + ' [native operand lookup]'
        if offset == start + 4:
            return COMPARISONS.get(value, f'Unknown comparison {value}') + ' [native comparison]'
    if offset == 0x110:
        return {1: 'Other / opponent / hostile recipient', 2: 'Allied recipients',
                3: 'Self / evaluated recipient'}.get(value, f'Unmapped recipient {value}') + ' [context-dependent inference]'
    if offset in (0x116, 0x117):
        if get(0x73) == 14:
            return ('Inner' if offset == 0x116 else 'Outer') + f' aura distance {value}' + ('; effectively map-wide' if value == 99 else '') + ' [inferred]'
        return 'Range value; interpretation depends on this effect / action'
    if offset == 0x119:
        return f'Up to {value} stacks where supported; not the final stat cap [inferred]'
    if offset == 0x120:
        if not value:
            return 'No explicit expiry events'
        return '; '.join(PERIODS.get(n, f'Unknown expiry event {n}') for n in value) + ' [provisional; not turn counts]'
    if offset == 0x130:
        return 'Counter used with expiry events; not a universal number of turns [provisional]'
    if offset in (0x6c, 0x6f):
        return 'Ordering / variant metadata; not effect strength or activation chance'
    if stat_info(offset):
        return stat_text(offset, value)
    return 'Unmapped field; keep raw meaning'


def field_help(offset):
    if offset == 0x38:
        return 'Display text only. Editing these arguments does not change the mechanical effect.'
    if offset in (0xfa, 0x100):
        return 'Read operation and parameters together. [90] is 90% only for an operation that uses percentage units.'
    if offset in (0x88, 0x98, 0xb8, 0xc8):
        return 'Grouped skill checks. A/B participants and Boolean grouping are inferred; preserve nesting.'
    if offset in LINKS:
        return LINKS[offset] + '. A linked component is not automatically an unconditional bonus.'
    if offset in (0xf8, 0x148, 0x2f2):
        return 'Raw bitmask. Individual bit meanings are unresolved; this is not a percentage.'
    info = stat_info(offset)
    if info:
        return {'flat': 'Flat modifier; 0 is neutral. Combat attack channels and timing still matter.',
                'scale': 'Multiplier; 1 is neutral, 0.5 is half, 1.5 is 150%.',
                'unknown': 'Purpose unknown. This block is zero throughout the supplied original Skill table.',
                'growth': 'Probable growth bonuses based on Signs of Growth and class helpers; not gameplay-verified.'}[info[1]]
    return ''


def linked_ids(get):
    for offset, label in LINKS.items():
        values = get(offset)
        if isinstance(values, str):
            values = [values] if values else []
        for sid in values:
            yield offset, label, sid


def role(get):
    kind = get(0x68)
    title = TYPES.get(kind, f'Unmapped type {kind}')
    if kind == 0:
        title += ' · inspect attached / granted links; a neutral row may only distribute another effect'
    return title
