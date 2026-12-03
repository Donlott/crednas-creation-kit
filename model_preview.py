"""Read-only BFRES 9.x bind-pose preview. No engine/shader emulation.

Layout references: BfresLibrary and bfrespy (see docs/Asset-previews.md).
The bounded reader and conversion code here are specific to CCK.
"""
import math
import struct

from media_binary import AssetError, Reader, finite


def identity():
    return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]


def multiply(a, b):
    return [sum(a[row * 4 + k] * b[k * 4 + col] for k in range(4))
            for row in range(4) for col in range(4)]


def transform(matrix, point, direction=False):
    return [sum(matrix[row * 4 + i] * point[i] for i in range(3))
            + (0 if direction else matrix[row * 4 + 3]) for row in range(3)]


def bone_matrix(scale, rotation, position, flags):
    if flags & 0x1000:
        x, y, z = rotation[:3]
        cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
        matrix = [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx, 0,
                  sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx, 0,
                  -sy, cy * sx, cy * cx, 0, 0, 0, 0, 1]
    else:
        x, y, z, w = rotation
        matrix = [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w), 0,
                  2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w), 0,
                  2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y), 0, 0, 0, 0, 1]
    for row in range(3):
        for col in range(3):
            matrix[row * 4 + col] *= scale[col]
        matrix[row * 4 + 3] = position[row]
    return matrix


def material_settings(data):
    """The supplied MATB layout: fixed names, typed float arrays, texture slots."""
    r = Reader(data)
    if r.unpack('<HH', 0) != (2, 1):
        raise AssetError('Unsupported MATB material layout.')
    count = r.number('I', 4)
    if count > 256:
        raise AssetError('Too many material definitions.')
    cursor, result = 8, {}

    def text(at, size):
        return r.span(at, size).split(b'\0', 1)[0].decode('utf8')

    for _ in range(count):
        name, shader, variant = text(cursor, 32), text(cursor + 32, 16), text(cursor + 48, 32)
        params, textures, unknown_a, unknown_b = r.unpack('<4I', cursor + 80)
        if params > 1024 or textures > 64 or unknown_a or unknown_b:
            raise AssetError('Unsupported MATB material section.')
        cursor += 96
        values = {}
        for _ in range(params):
            key = text(cursor, 32)
            width = r.number('I', cursor + 32)
            if not 1 <= width <= 16:
                raise AssetError('Unsupported material parameter width.')
            values[key] = list(finite(r.unpack('<' + 'f' * width, cursor + 36)))
            cursor += 36 + width * 4
        slots = []
        for _ in range(textures):
            slots.append({'name': text(cursor + 4, 40), 'source': text(cursor + 52, 76)})
            cursor += 128
        result[name] = {'shader': shader, 'variant': variant, 'values': values, 'textures': slots}
    return result


class ModelReader:
    def __init__(self, data):
        self.r = Reader(data)
        r = self.r
        if r.span(0, 4) != b'FRES' or r.span(12, 2) != b'\xff\xfe':
            raise AssetError('Expected a little-endian BFRES model.')
        self.version = r.number('I', 8)
        if (self.version >> 16) & 255 != 9:
            raise AssetError('3D preview currently supports BFRES 9.x; this model uses another version.')
        buffer_info = r.pointer(0xb0)
        self.gpu = r.pointer(buffer_info + 8) if buffer_info else 0
        self.warnings = []

    def skeleton(self, offset):
        r = self.r
        if r.span(offset, 4) != b'FSKL':
            raise AssetError('Missing model skeleton.')
        array = r.pointer(offset + 16)
        count, smooth, rigid = r.unpack('<3H', offset + 56)
        if count > 4096 or smooth + rigid > 8192:
            raise AssetError('Skeleton exceeds the preview limit.')
        palette = r.unpack('<' + 'H' * (smooth + rigid), r.pointer(offset + 24)) if smooth + rigid else ()
        bones, matrices = [], []
        for i in range(count):
            at = array + i * 96
            name = r.string(r.pointer(at))
            parent = r.number('h', at + 42)
            if parent >= i or parent < -1:
                raise AssetError('Invalid skeleton hierarchy.')
            flags = r.number('I', at + 52)
            scale = finite(r.unpack('<3f', at + 56))
            rotation = finite(r.unpack('<4f', at + 68))
            position = finite(r.unpack('<3f', at + 84))
            matrix = bone_matrix(scale, rotation, position, flags)
            if parent >= 0:
                matrix = multiply(matrices[parent], matrix)
            matrices.append(matrix)
            bones.append({'name': name, 'parent': parent, 'position': transform(matrix, (0, 0, 0))})
        return bones, matrices, palette

    def vertex_buffer(self, offset):
        r = self.r
        if r.span(offset, 4) != b'FVTX':
            raise AssetError('Missing vertex buffer.')
        attrs = r.pointer(offset + 8)
        sizes, strides = r.pointer(offset + 48), r.pointer(offset + 56)
        delta = r.number('i', offset + 72)
        attr_count, buffer_count, index, vertex_count, skin = r.unpack('<BBHIH', offset + 76)
        if vertex_count > 500000 or buffer_count > 16 or attr_count > 64:
            raise AssetError('Vertex buffer exceeds the preview limit.')
        buffers, cursor = [], self.gpu + delta
        for i in range(buffer_count):
            cursor = (cursor + 7) & ~7
            size, stride = r.number('I', sizes + i * 16), r.number('I', strides + i * 16)
            if not 1 <= stride <= 1024 or vertex_count * stride > size:
                raise AssetError('Invalid vertex buffer stride or size.')
            r.span(cursor, size)
            buffers.append((cursor, stride))
            cursor += size
        attributes = {}
        for i in range(attr_count):
            at = attrs + i * 16
            name = r.string(r.pointer(at))
            fmt = r.unpack('>H', at + 8)[0]
            delta, buffer = r.unpack('<HH', at + 12)
            if buffer >= len(buffers):
                raise AssetError('Vertex attribute references a missing buffer.')
            attributes[name] = (fmt, delta, *buffers[buffer])
        return vertex_count, skin, attributes

    def attribute(self, spec, count, dimensions):
        fmt, delta, base, stride = spec
        r = self.r
        floats = {0x0516: ('f', 1), 0x0517: ('f', 2), 0x0518: ('f', 3), 0x0519: ('f', 4),
                  0x050a: ('e', 1), 0x0512: ('e', 2), 0x0515: ('e', 4)}
        integers = {0x02: ('B', 1), 0x09: ('B', 2), 0x0b: ('B', 4),
                    0x0a: ('H', 1), 0x12: ('H', 2), 0x15: ('H', 4),
                    0x16: ('I', 1), 0x17: ('I', 2), 0x18: ('I', 3), 0x19: ('I', 4)}
        result = []
        for i in range(count):
            at = base + i * stride + delta
            if fmt in floats:
                kind, width = floats[fmt]
                if delta + struct.calcsize('<' + kind * width) > stride:
                    raise AssetError('Attribute is outside its vertex stride.')
                values = list(finite(r.unpack('<' + kind * width, at)))
            elif fmt == 0x020e:
                word = r.number('I', at)
                values = []
                for shift in (0, 10, 20):
                    n = (word >> shift) & 1023
                    values.append(max(-1, (n - 1024 if n >= 512 else n) / 511))
            elif (fmt & 255) in integers and fmt >> 8 in (1, 2, 3, 4):
                kind, width = integers[fmt & 255]
                signed = fmt >> 8 in (2, 4)
                if signed:
                    kind = kind.lower()
                if delta + struct.calcsize('<' + kind * width) > stride:
                    raise AssetError('Attribute is outside its vertex stride.')
                values = list(r.unpack('<' + kind * width, at))
                if fmt >> 8 in (1, 2):
                    divisor = (1 << (struct.calcsize(kind) * 8 - int(signed))) - 1
                    values = [max(-1, n / divisor) for n in values]
            else:
                raise AssetError(f'Unsupported vertex attribute format 0x{fmt:04X}.')
            result.extend((values + [0] * dimensions)[:dimensions])
        return result

    def read(self, settings=None):
        r = self.r
        model_array, model_dict = r.pointer(0x28), r.pointer(0x30)
        model_names = r.names(model_dict, 64)
        meshes, all_bones, embedded = [], [], {}
        for model_index, model_name in enumerate(model_names):
            at = model_array + model_index * 120
            if r.span(at, 4) != b'FMDL':
                raise AssetError('Missing BFRES model definition.')
            bones, matrices, palette = self.skeleton(r.pointer(at + 24))
            all_bones.extend(bones)
            shape_names = r.names(r.pointer(at + 48), 2048)
            material_names = r.names(r.pointer(at + 72), 1024)
            shape_array = r.pointer(at + 40)
            for j, shape_name in enumerate(shape_names):
                shape = shape_array + j * 96
                if r.span(shape, 4) != b'FSHP':
                    raise AssetError('Missing BFRES shape definition.')
                material, bone_index, vb_index, bone_count, skin, lod_count = r.unpack('<4HBB', shape + 82)
                if not lod_count:
                    continue
                count, _, attrs = self.vertex_buffer(r.pointer(shape + 16))
                if '_p0' not in attrs:
                    self.warnings.append(shape_name + ': no position attribute')
                    continue
                try:
                    positions = self.attribute(attrs['_p0'], count, 3)
                    normals = self.attribute(attrs['_n0'], count, 3) if '_n0' in attrs else [0.0, 1.0, 0.0] * count
                    uv = self.attribute(attrs['_u0'], count, 2) if '_u0' in attrs else [0.0, 0.0] * count
                except AssetError as exc:
                    self.warnings.append(shape_name + ': ' + str(exc))
                    continue
                if skin <= 1:
                    indices = self.attribute(attrs['_i0'], count, 4) if skin == 1 and '_i0' in attrs else None
                    for vertex in range(count):
                        bone = int(indices[vertex * 4]) if indices is not None else -1
                        bone = palette[bone] if 0 <= bone < len(palette) else bone_index
                        if not 0 <= bone < len(matrices):
                            raise AssetError('Rigid vertex refers to a missing bone.')
                        begin = vertex * 3
                        positions[begin:begin + 3] = transform(matrices[bone], positions[begin:begin + 3])
                        normals[begin:begin + 3] = transform(matrices[bone], normals[begin:begin + 3], True)
                mesh = r.pointer(shape + 24)
                face_delta, primitive, index_format, index_count, first_vertex = r.unpack('<5I', mesh + 32)
                if primitive not in (3, 4) or index_format not in (0, 1, 2):
                    self.warnings.append(shape_name + ': unsupported primitive / index format')
                    continue
                if index_count > 3000000:
                    raise AssetError('Mesh exceeds the triangle preview limit.')
                indices = list(r.unpack('<' + {0: 'B', 1: 'H', 2: 'I'}[index_format] * index_count, self.gpu + face_delta))
                if primitive == 4:
                    converted = []
                    restart = (1 << (8 * {0: 1, 1: 2, 2: 4}[index_format])) - 1
                    strip = []
                    for index in indices:
                        if index == restart:
                            strip = []
                            continue
                        strip.append(index)
                        if len(strip) >= 3:
                            a, b, c = strip[-3:]
                            if len({a, b, c}) == 3:
                                converted.extend((a, b, c) if len(strip) % 2 else (b, a, c))
                    indices = converted
                if len(indices) % 3 or any(index + first_vertex >= count for index in indices):
                    raise AssetError('Triangle indices are outside their vertex buffer.')
                indices = [index + first_vertex for index in indices]
                name = material_names[material] if material < len(material_names) else ''
                info = (settings or {}).get(name, {})
                values = info.get('values', {})
                color = values.get('BaseColorMultiplier0', values.get('ChangeColorR0', [0.65, 0.65, 0.7]))[:3]
                albedo = next((t['name'] for t in info.get('textures', []) if t['name'].endswith(('_BC', '_BY', '_EY'))), '')
                meshes.append({'name': shape_name, 'model': model_name, 'material': name,
                               'positions': positions, 'normals': normals, 'uv': uv, 'indices': indices,
                               'color': color, 'tint': values.get('BaseColorMultiplier0', [1, 1, 1])[:3],
                               'texture': albedo, 'material_info': info,
                               'visible': 'shadow' not in shape_name.lower(), 'skin_count': skin})
        names = r.names(r.pointer(0xc0), 256)
        array = r.pointer(0xb8)
        for i, name in enumerate(names):
            offset, size = r.unpack('<QQ', array + i * 16)
            if name.lower().endswith('.bntx'):
                embedded[name] = r.span(offset, size)
        if not meshes:
            raise AssetError('No supported triangle meshes were found in this model.')
        return {'name': r.string(r.pointer(0x20)), 'meshes': meshes, 'bones': all_bones,
                'textures': embedded, 'warnings': self.warnings, 'version': self.version}
