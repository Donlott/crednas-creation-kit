"""Bounded BNTX base-mip decoding for local previews (NX and Ounce layouts)."""
import struct
import zlib

from media_binary import AssetError, Reader

ASTC_BLOCKS = {0x2d: (4, 4), 0x2e: (5, 4), 0x2f: (5, 5), 0x30: (6, 5),
               0x31: (6, 6), 0x32: (8, 5), 0x33: (8, 6), 0x34: (8, 8),
               0x35: (10, 5), 0x36: (10, 6), 0x37: (10, 8), 0x38: (10, 10),
               0x39: (12, 10), 0x3a: (12, 12)}


def png(width, height, rgba):
    if not 0 < width <= 8192 or not 0 < height <= 8192 or len(rgba) != width * height * 4:
        raise AssetError('Invalid RGBA preview image.')

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    rows = b''.join(b'\0' + rgba[y * width * 4:(y + 1) * width * 4] for y in range(height))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', width, height, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows, 6)) + chunk(b'IEND', b''))


def linear_blocks(data, width, height, block_width, block_height, block_bytes, gob_height_log2, ounce=False):
    """Undo NVIDIA block-linear GOB addressing, keeping compressed blocks intact."""
    if not 0 <= gob_height_log2 <= 5:
        raise AssetError('Unsupported BNTX block height.')
    width = (width + block_width - 1) // block_width
    height = (height + block_height - 1) // block_height
    gob_height = 1 << gob_height_log2
    width_gobs = (width * block_bytes + 63) // 64
    output = bytearray(width * height * block_bytes)
    for y in range(height):
        row = (y // (8 * gob_height)) * 512 * gob_height * width_gobs
        row += ((y % (8 * gob_height)) // 8) * 512 + ((y % 8) // 2) * 64 + (y % 2) * 16
        for x in range(width):
            byte_x = x * block_bytes
            start = row + (byte_x // 64) * 512 * gob_height + ((byte_x % 64) // 32) * 256
            start += ((byte_x % 32) // 16) * 32 + byte_x % 16
            if ounce:
                # Ounce swaps the X4/Y1 address bits inside each 512-byte GOB.
                start = (start & ~0x60) | ((start & 0x20) << 1) | ((start & 0x40) >> 1)
            end = start + block_bytes
            if end > len(data):
                raise AssetError('BNTX block data is truncated.')
            target = (y * width + x) * block_bytes
            output[target:target + block_bytes] = data[start:end]
    return bytes(output)


class TextureArchive:
    def __init__(self, data):
        self.r = Reader(data)
        r = self.r
        if r.span(0, 4) != b'BNTX' or r.span(12, 2) != b'\xff\xfe':
            raise AssetError('Expected a little-endian BNTX texture archive.')
        count = r.number('I', 0x24)
        if count > 256:
            raise AssetError('Too many textures in BNTX archive.')
        table = r.pointer(0x28)
        self.textures = {}
        self.ounce = r.span(0x20, 4) == b'Ounc'
        for i in range(count):
            at = r.pointer(table + i * 8)
            if r.span(at, 4) != b'BRTI':
                raise AssetError('Missing BNTX texture information.')
            name = r.string(r.pointer(at + 0x60))
            fmt = r.number('I', at + 0x1c)
            width, height, depth, layers, gob = r.unpack('<5I', at + 0x24)
            if not 0 < width <= 8192 or not 0 < height <= 8192 or width * height > 16777216:
                raise AssetError('Texture exceeds the preview pixel limit.')
            pointers = r.pointer(at + 0x70)
            self.textures[name] = {'name': name, 'width': width, 'height': height, 'depth': depth,
                                   'layers': layers, 'format': fmt, 'gob': gob,
                                   'tile': r.number('H', at + 0x12),
                                   'channels': list(r.span(at + 0x58, 4)),
                                   'offset': r.pointer(pointers), 'size': r.number('I', at + 0x50)}

    def decode(self, name):
        t = self.textures[name]
        if t['depth'] != 1 or t['layers'] != 1:
            raise AssetError('Preview currently supports single-layer 2D textures.')
        fmt = t['format'] >> 8
        width, height = t['width'], t['height']
        if fmt in ASTC_BLOCKS:
            block_width, block_height = ASTC_BLOCKS[fmt]
            block_bytes = 16
        elif fmt in (0x1a, 0x1b, 0x1c, 0x1d, 0x1e, 0x1f, 0x20):
            block_width = block_height = 4
            block_bytes = 8 if fmt in (0x1a, 0x1d) else 16
        elif fmt == 0x0b:
            block_width = block_height = 1
            block_bytes = 4
        else:
            raise AssetError(f'Unsupported BNTX texture format 0x{t["format"]:04X}.')
        raw = self.r.span(t['offset'], t['size'])
        if t['tile'] == 0:
            blocks = linear_blocks(raw, width, height, block_width, block_height, block_bytes, t['gob'], self.ounce)
        elif t['tile'] == 1:
            stride = ((width + block_width - 1) // block_width) * block_bytes
            aligned = (stride + 31) & ~31
            rows = (height + block_height - 1) // block_height
            if aligned * rows > len(raw):
                raise AssetError('Linear texture data is truncated.')
            blocks = b''.join(raw[y * aligned:y * aligned + stride] for y in range(rows))
        else:
            raise AssetError('Unsupported BNTX tiling mode.')
        if fmt == 0x0b:
            rgba = blocks
        else:
            try:
                import texture2ddecoder as decoder
            except ImportError as exc:
                raise AssetError('Texture previews need texture2ddecoder. See the asset-preview setup instructions; untextured 3D and voice previews still work.') from exc
            if fmt in ASTC_BLOCKS:
                bgra = decoder.decode_astc(blocks, width, height, block_width, block_height)
            else:
                method = {0x1a: 'decode_bc1', 0x1b: 'decode_bc2', 0x1c: 'decode_bc3',
                          0x1d: 'decode_bc4', 0x1e: 'decode_bc5', 0x1f: 'decode_bc6', 0x20: 'decode_bc7'}[fmt]
                decode = getattr(decoder, method, None)
                if decode is None:
                    raise AssetError('This texture compression is not supported by the installed decoder.')
                bgra = decode(blocks, width, height)
            if len(bgra) != width * height * 4:
                raise AssetError('Texture decoder returned an invalid image size.')
            rgba = bytearray(bgra)
            rgba[0::4], rgba[2::4] = bgra[2::4], bgra[0::4]
            rgba = bytes(rgba)
        channels = t['channels']
        if channels != [2, 3, 4, 5]:
            original = rgba
            mapped = bytearray(rgba)
            for channel, selector in enumerate(channels):
                if selector == 0:
                    mapped[channel::4] = b'\0' * (width * height)
                elif selector == 1:
                    mapped[channel::4] = b'\xff' * (width * height)
                elif 2 <= selector <= 5:
                    mapped[channel::4] = original[selector - 2::4]
                else:
                    raise AssetError('Unsupported texture channel selector.')
            rgba = bytes(mapped)
        return {'name': name, 'width': width, 'height': height, 'rgba': rgba}

    def png(self, name):
        image = self.decode(name)
        return png(image['width'], image['height'], image['rgba'])
