"""Bounded read-only helpers for user-supplied visual/audio assets."""
import math
import struct
from pathlib import Path

MAX_ASSET = 128 * 1024 * 1024


class AssetError(ValueError):
    pass


class Reader:
    def __init__(self, data):
        if len(data) > MAX_ASSET:
            raise AssetError('Asset exceeds the 128 MiB preview limit.')
        self.data = bytes(data)

    def span(self, offset, size):
        if offset < 0 or size < 0 or offset + size > len(self.data):
            raise AssetError('Asset contains an out-of-range data reference.')
        return self.data[offset:offset + size]

    def unpack(self, fmt, offset):
        return struct.unpack(fmt, self.span(offset, struct.calcsize(fmt)))

    def number(self, fmt, offset):
        return self.unpack('<' + fmt, offset)[0]

    def pointer(self, offset):
        value = self.number('Q', offset)
        if value > len(self.data):
            raise AssetError('Asset pointer is outside its file.')
        return value

    def string(self, offset):
        if not offset:
            return ''
        size = self.number('H', offset)
        if size > 4096:
            raise AssetError('Asset string exceeds the preview limit.')
        try:
            return self.span(offset + 2, size).decode('utf8')
        except UnicodeError as exc:
            raise AssetError('Invalid UTF-8 asset name.') from exc

    def names(self, offset, limit=4096):
        if not offset:
            return []
        count = self.number('I', offset + 4)
        if count > limit:
            raise AssetError('Asset dictionary exceeds the preview limit.')
        self.span(offset, 24 + count * 16)
        return [self.string(self.pointer(offset + 32 + i * 16)) for i in range(count)]


def load_asset(path):
    path = Path(path)
    if path.stat().st_size > MAX_ASSET:
        raise AssetError('Asset exceeds the 128 MiB preview limit.')
    raw = path.read_bytes()
    if path.suffix.lower() == '.zst':
        from fw_editor import decompress
        raw = decompress(raw)
    return Reader(raw).data


def finite(values):
    if any(not math.isfinite(x) or abs(x) > 1e8 for x in values):
        raise AssetError('Asset contains invalid coordinates.')
    return values
