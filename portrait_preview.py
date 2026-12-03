"""Independent static reader for FW's Spine 4.1 portrait assets.

Reads setup bones, slot draw order and the default skin. It does not execute
Spine runtimes, animations, constraints, or game code. See preview limitations.
"""
import math
import struct

from media_binary import AssetError, Reader, finite

# Repeating byte mask used for the supplied atlas text; binary skeletons are
# not masked. Validate the resulting atlas instead of accepting arbitrary text.
ATLAS_MASK = bytes.fromhex('2d7a777e3f502160393a515c7d373b2c2435497a645a705e76346969315c2724')


def atlas_text(raw):
    def valid(data):
        try:
            text = data.decode('utf8')
        except UnicodeError:
            return None
        return text if '\nsize:' in text and '\nbounds:' in text else None
    text = valid(raw)
    if text is None:
        text = valid(bytes(byte ^ ATLAS_MASK[i % len(ATLAS_MASK)] for i, byte in enumerate(raw)))
    if text is None:
        raise AssetError('Unsupported or invalid portrait atlas encoding.')
    return text


def atlas_regions(raw):
    text = atlas_text(raw)
    regions, current, page = {}, None, None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            current = None
            continue
        if ':' not in line:
            if page is None or line.lower().endswith(('.png', '.jpg', '.webp')):
                page = line
                current = None
                continue
            if len(regions) >= 4096:
                raise AssetError('Portrait atlas exceeds the region limit.')
            current = {'name': line, 'page': page, 'rotate': 0}
            regions[line] = current
        elif current is not None:
            key, value = line.split(':', 1)
            if key in ('bounds', 'offsets'):
                try:
                    numbers = [int(x) for x in value.split(',')]
                except ValueError as exc:
                    raise AssetError('Invalid portrait atlas coordinates.') from exc
                if len(numbers) != 4 or any(abs(x) > 32768 for x in numbers):
                    raise AssetError('Portrait atlas coordinates exceed the preview limit.')
                current[key] = numbers
            elif key == 'rotate':
                current[key] = 90 if value == 'true' else 0 if value == 'false' else int(value)
    for region in regions.values():
        if 'bounds' not in region or region['rotate'] not in (0, 90, 180, 270):
            raise AssetError('Unsupported portrait atlas region.')
        _, _, width, height = region['bounds']
        region.setdefault('offsets', [0, 0, width, height])
        if width <= 0 or height <= 0 or min(region['offsets'][2:]) <= 0:
            raise AssetError('Invalid portrait atlas dimensions.')
    return regions


class SpineSetup:
    def __init__(self, data):
        self.r, self.cursor, self.strings = Reader(data), 0, []
        self.warnings = []

    def take(self, n):
        data = self.r.span(self.cursor, n)
        self.cursor += n
        return data

    def varint(self):
        value = 0
        for i in range(5):
            byte = self.take(1)[0]
            value |= (byte & 127) << (7 * i)
            if not byte & 128:
                if value > 1000000:
                    raise AssetError('Portrait count exceeds the preview limit.')
                return value
        raise AssetError('Invalid portrait variable-length integer.')

    def floats(self, count):
        if count > 1000000:
            raise AssetError('Portrait vertex array exceeds the preview limit.')
        return list(finite(struct.unpack('>' + 'f' * count, self.take(count * 4))))

    def text(self):
        size = self.varint()
        if size > 4096:
            raise AssetError('Portrait string exceeds the preview limit.')
        try:
            return self.take(size - 1).decode('utf8') if size > 1 else ''
        except UnicodeError as exc:
            raise AssetError('Invalid portrait string.') from exc

    def ref(self):
        index = self.varint()
        if index > len(self.strings):
            raise AssetError('Portrait references a missing string.')
        return self.strings[index - 1] if index else ''

    def color(self):
        return [v / 255 for v in self.take(4)]

    def shorts(self):
        n = self.varint()
        return list(struct.unpack('>' + 'H' * n, self.take(n * 2)))

    def sequence(self):
        if self.take(1)[0]:
            values = [self.varint() for _ in range(4)]
            self.warnings.append('Image sequences are shown at their setup attachment only.')
            return values
        return None

    def vertices(self, count):
        if count > 100000:
            raise AssetError('Portrait mesh exceeds the vertex limit.')
        weighted = self.take(1)[0]
        if not weighted:
            return {'weighted': False, 'values': self.floats(count * 2)}
        values = []
        for _ in range(count):
            n = self.varint()
            if n > 64:
                raise AssetError('Too many bone influences in portrait.')
            values.append([(self.varint(), *self.floats(3)) for _ in range(n)])
        return {'weighted': True, 'values': values}

    def attachment(self, fallback, nonessential):
        name = self.ref() or fallback
        kind = self.take(1)[0]
        item = {'name': name, 'kind': kind}
        if kind == 0:
            item['path'] = self.ref() or name
            item['transform'] = self.floats(7)
            item['color'] = self.color()
            self.sequence()
        elif kind == 2:
            item['path'] = self.ref() or name
            item['color'] = self.color()
            count = self.varint()
            if count > 100000:
                raise AssetError('Portrait mesh exceeds the vertex limit.')
            item['uv'] = self.floats(count * 2)
            item['indices'] = self.shorts()
            if any(i >= count for i in item['indices']) or len(item['indices']) % 3:
                raise AssetError('Invalid portrait triangle indices.')
            item['vertices'] = self.vertices(count)
            self.varint()  # hull length
            self.sequence()
            if nonessential:
                self.shorts()
                self.floats(2)
        elif kind == 3:
            item['path'] = self.ref() or name
            item['color'] = self.color()
            item['skin'] = self.ref()
            item['parent'] = self.ref()
            self.take(1)
            self.sequence()
            if nonessential:
                self.floats(2)
        elif kind in (1, 4, 6):
            if kind == 4:
                self.take(2)
            elif kind == 6:
                item['end_slot'] = self.varint()
            count = self.varint()
            item['vertices'] = self.vertices(count)
            if kind == 4:
                self.floats(count // 3)
            if nonessential:
                self.take(4)
        elif kind == 5:
            self.floats(3)
            if nonessential:
                self.take(4)
        else:
            raise AssetError('Unsupported portrait attachment kind.')
        return item

    def read(self):
        self.take(8)
        version = self.text()
        if not version.startswith('4.1.'):
            raise AssetError('Portrait preview currently supports Spine 4.1 setup data.')
        bounds = self.floats(4)
        nonessential = self.take(1)[0]
        if nonessential:
            self.floats(1)
            self.text()
            self.text()
        n = self.varint()
        if n > 100000:
            raise AssetError('Portrait string pool exceeds the preview limit.')
        self.strings = [self.text() for _ in range(n)]
        bones = []
        count = self.varint()
        if count > 4096:
            raise AssetError('Portrait skeleton exceeds the preview limit.')
        for i in range(count):
            name, parent = self.text(), self.varint() if i else -1
            if parent >= i or parent < -1:
                raise AssetError('Invalid portrait bone hierarchy.')
            transform = self.floats(8)
            mode = self.varint()
            self.take(1)
            if nonessential:
                self.take(4)
            bones.append({'name': name, 'parent': parent, 'transform': transform, 'mode': mode})
        slots = []
        count = self.varint()
        if count > 4096:
            raise AssetError('Portrait draw order exceeds the preview limit.')
        for _ in range(count):
            name, bone, color = self.text(), self.varint(), self.color()
            self.take(4)  # two-color tint, unused by this static preview
            attachment, blend = self.ref(), self.varint()
            if bone >= len(bones):
                raise AssetError('Portrait slot references a missing bone.')
            slots.append({'name': name, 'bone': bone, 'color': color, 'attachment': attachment, 'blend': blend})
        constraint_counts = []
        for kind in range(3):
            count = self.varint()
            if count > 4096:
                raise AssetError('Too many portrait constraints.')
            constraint_counts.append(count)
            for _ in range(count):
                self.text()
                self.varint()
                self.take(1)
                n = self.varint()
                if n > 4096:
                    raise AssetError('Invalid portrait constraint bone count.')
                for _ in range(n):
                    self.varint()
                self.varint()  # target bone / slot
                if kind == 0:
                    self.floats(2)
                    self.take(4)
                elif kind == 1:
                    self.take(2)
                    self.floats(12)
                else:
                    for _ in range(3):
                        self.varint()
                    self.floats(6)
        attachments = {}
        count = self.varint()  # default skin only
        if count > len(slots):
            raise AssetError('Portrait skin references too many slots.')
        for _ in range(count):
            slot, n = self.varint(), self.varint()
            if slot >= len(slots) or n > 4096:
                raise AssetError('Invalid portrait skin slot.')
            for _ in range(n):
                key = self.ref()
                attachments[(slot, key)] = self.attachment(key, nonessential)
        return {'version': version, 'bounds': bounds, 'bones': bones, 'slots': slots,
                'attachments': attachments, 'constraints': constraint_counts, 'warnings': self.warnings}


def setup_matrices(bones):
    result = []
    for bone in bones:
        rotation, x, y, sx, sy, shx, shy, length = bone['transform']
        ax, ay = math.radians(rotation + shx), math.radians(rotation + 90 + shy)
        a, b, c, d = math.cos(ax) * sx, math.cos(ay) * sy, math.sin(ax) * sx, math.sin(ay) * sy
        if bone['parent'] >= 0:
            pa, pb, pc, pd, px, py = result[bone['parent']]
            a, b, c, d, x, y = (pa*a+pb*c, pa*b+pb*d, pc*a+pd*c, pc*b+pd*d,
                                pa*x+pb*y+px, pc*x+pd*y+py)
        result.append((a, b, c, d, x, y))
    return result


def point(matrix, x, y):
    a, b, c, d, tx, ty = matrix
    return a*x+b*y+tx, c*x+d*y+ty


def atlas_uv(region, u, v, texture_width, texture_height):
    x, y, width, height = region['bounds']
    off_x, off_y, original_w, original_h = region['offsets']
    angle = region['rotate']
    # Work in original-image pixels, then place the trimmed/rotated rectangle
    # in the packed texture. UVs in the skeleton refer to the untrimmed image.
    px, py = u * original_w, v * original_h
    if angle == 0:
        px, py = px - off_x, py - (original_h - off_y - height)
    elif angle == 90:
        px, py = py - (original_h - off_y - height), original_w - px - (original_w - off_x - width)
    elif angle == 180:
        px, py = original_w - px - (original_w - off_x - width), original_h - py - off_y
    else:
        px, py = original_h - py - off_y, px - off_x
    return (x + px) / texture_width, (y + py) / texture_height


def portrait_geometry(skeleton, regions, texture_width, texture_height):
    matrices = setup_matrices(skeleton['bones'])
    attachments, layers = skeleton['attachments'], []
    warnings = list(skeleton['warnings'])
    if any(skeleton['constraints']) or any(b['mode'] for b in skeleton['bones']):
        warnings.append('Static setup pose: constraints and special inheritance modes are not simulated.')
    for slot_index, slot in enumerate(skeleton['slots']):
        if not slot['attachment'] or slot['color'][3] == 0:
            continue
        attachment = attachments.get((slot_index, slot['attachment']))
        if not attachment:
            warnings.append(slot['name'] + ': setup attachment not found in the default skin')
            continue
        if attachment['kind'] == 3:
            overrides = {'path': attachment['path'], 'color': attachment['color']}
            seen = set()
            while attachment['kind'] == 3:
                parent = attachment.get('parent', '')
                if parent in seen or attachment.get('skin') not in ('', 'default'):
                    attachment = None
                    break
                seen.add(parent)
                inherited = attachments.get((slot_index, parent))
                if inherited is None:
                    attachment = None
                    break
                if inherited['kind'] == 3:
                    attachment = inherited
                else:
                    attachment = {**inherited, **overrides}
        if not attachment or attachment['kind'] not in (0, 2):
            warnings.append(slot['name'] + ': non-renderable / unsupported setup attachment')
            continue
        region = regions.get(attachment['path'])
        if not region:
            warnings.append(slot['name'] + ': atlas region missing')
            continue
        positions, uv = [], []
        if attachment['kind'] == 2:
            vertices = attachment['vertices']
            if vertices['weighted']:
                for influences in vertices['values']:
                    x = y = 0
                    for bone, bx, by, weight in influences:
                        if bone >= len(matrices):
                            raise AssetError('Portrait vertex references a missing bone.')
                        wx, wy = point(matrices[bone], bx, by)
                        x, y = x + wx * weight, y + wy * weight
                    positions.extend((x, y))
            else:
                values = vertices['values']
                for i in range(0, len(values), 2):
                    positions.extend(point(matrices[slot['bone']], values[i], values[i + 1]))
            source_uv, indices = attachment['uv'], attachment['indices']
        else:
            angle, x, y, sx, sy, width, height = attachment['transform']
            ox, oy, ow, oh = region['offsets']
            rw, rh = region['bounds'][2:]
            corners = [(ox, oy), (ox + rw, oy), (ox + rw, oy + rh), (ox, oy + rh)]
            source_uv = []
            a = math.radians(angle)
            for px, py in corners:
                bx, by = (px / ow - .5) * width * sx, (py / oh - .5) * height * sy
                positions.extend(point(matrices[slot['bone']], x + math.cos(a)*bx - math.sin(a)*by,
                                       y + math.sin(a)*bx + math.cos(a)*by))
                source_uv.extend((px / ow, 1 - py / oh))
            indices = [0, 1, 2, 0, 2, 3]
        for i in range(0, len(source_uv), 2):
            uv.extend(atlas_uv(region, source_uv[i], source_uv[i + 1], texture_width, texture_height))
        color = [slot['color'][i] * attachment['color'][i] for i in range(4)]
        layers.append({'name': slot['name'], 'attachment': attachment['name'],
                       'positions': positions, 'uv': uv, 'indices': indices,
                       'color': color, 'blend': slot['blend']})
    if not layers:
        raise AssetError('No supported default-skin portrait layers were found.')
    return {'layers': layers, 'warnings': sorted(set(warnings)), 'version': skeleton['version']}
