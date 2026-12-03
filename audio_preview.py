"""Rewrap Nintendo Opus packets as standard Ogg Opus; never transcode audio.

Container layout cross-checked against vgmstream's Nintendo Opus reader.
Packet durations follow the Opus TOC in RFC 6716 section 3.1.
"""
import struct
import zlib

from media_binary import AssetError, Reader


def packet_samples(packet):
    if not packet:
        raise AssetError('Empty Opus packet.')
    config, code = packet[0] >> 3, packet[0] & 3
    if config >= 16:
        samples = 120 << (config & 3)
    elif config >= 12:
        samples = 480 << (config & 1)
    else:
        samples = 2880 if config & 3 == 3 else 480 << (config & 3)
    if code == 0:
        frames = 1
    elif code in (1, 2):
        frames = 2
    else:
        if len(packet) < 2:
            raise AssetError('Truncated Opus frame count.')
        frames = packet[1] & 63
    if not frames or samples * frames > 5760:
        raise AssetError('Invalid Opus packet duration.')
    return samples * frames


def _crc_table():
    result = []
    for byte in range(256):
        crc = byte << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04c11db7 if crc & 0x80000000 else 0)) & 0xffffffff
        result.append(crc)
    return tuple(result)


CRC_TABLE = _crc_table()


def ogg_crc(data):
    crc = 0
    for byte in data:
        crc = ((crc << 8) & 0xffffffff) ^ CRC_TABLE[(crc >> 24) ^ byte]
    return crc


def ogg_page(packet, serial, sequence, samples=0, flags=0):
    if len(packet) >= 65025:
        raise AssetError('Opus packet exceeds the preview page limit.')
    segments = bytes([255] * (len(packet) // 255) + [len(packet) % 255])
    page = bytearray(b'OggS' + struct.pack('<BBQIIIB', 0, flags, samples, serial, sequence, 0, len(segments))
                     + segments + packet)
    struct.pack_into('<I', page, 22, ogg_crc(page))
    return bytes(page)


def nintendo_opus(raw):
    r = Reader(raw)
    if r.number('I', 0) != 0x80000001:
        if raw.startswith(b'OggS'):
            return {'ogg': raw, 'channels': None, 'duration': None, 'packets': None}
        raise AssetError('Unsupported voice container; expected Nintendo Opus.')
    if r.number('I', 4) != 24:
        raise AssetError('Unsupported Nintendo Opus information header.')
    version, channels = r.unpack('<BB', 8)
    if version != 0 or channels not in (1, 2):
        raise AssetError('Preview supports Nintendo mono/stereo Opus only.')
    rate = r.number('I', 12)
    offset, context = r.unpack('<II', 16)
    skip = r.number('H', 28)
    if r.number('I', offset) != 0x80000004:
        raise AssetError('Missing Nintendo Opus packet-data chunk.')
    size = r.number('I', offset + 4)
    r.span(offset + 8, size)
    cursor, end, samples, packets = offset + 8, offset + 8 + size, 0, []
    while cursor < end:
        if len(packets) >= 65535:
            raise AssetError('Voice clip exceeds the preview packet limit.')
        length = r.unpack('>I', cursor)[0]
        if not 0 < length < 65025 or cursor + 8 + length > end:
            raise AssetError('Invalid Nintendo Opus packet length.')
        packet = r.span(cursor + 8, length)  # skip the four-byte final-range value
        samples += packet_samples(packet)
        packets.append((packet, samples))
        cursor += 8 + length
    if not packets or skip > samples:
        raise AssetError('Voice clip has no playable Opus samples.')
    serial = zlib.crc32(raw)
    head = b'OpusHead' + struct.pack('<BBHIhB', 1, channels, skip, rate, 0, 0)
    vendor = b"Credna's Creation Kit"
    tags = b'OpusTags' + struct.pack('<I', len(vendor)) + vendor + struct.pack('<I', 0)
    pages = [ogg_page(head, serial, 0, flags=2), ogg_page(tags, serial, 1)]
    for i, (packet, granule) in enumerate(packets):
        pages.append(ogg_page(packet, serial, i + 2, granule, 4 if i == len(packets) - 1 else 0))
    return {'ogg': b''.join(pages), 'channels': channels, 'duration': (samples - skip) / 48000,
            'packets': len(packets)}
