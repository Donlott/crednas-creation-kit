"""Synthetic relocated groups and pre-modded workspaces. No game files."""
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fixture import person_fixture
from fw_editor import (DataError, Person, export_suite, is_choreless,
                       load_suite_project, suite_project)
from script_data import load_with_scripts
from test_tutorials import fixture
import tutorial_data as tutorials


def moved_people():
    # Place the descriptor between the schema and records. Leave the old
    # compact descriptor unrecognizable so there is only one matching group.
    old = Person(person_fixture())
    start = old.records[0].offset - 32
    body = bytearray(old.raw[32:32 + old.size])
    meta = len(body) - 32
    descriptor = body[meta:] + bytes(48)
    body[meta:] = bytes(32)
    body[start:start] = descriptor
    struct.pack_into('<HH', body, start + 48, 0, 2)
    pointers = {}
    for slot in old.pointers:
        value = struct.unpack_from('<Q', old.raw, slot + 32)[0]
        if slot >= meta:
            slot = start + slot - meta
        elif slot >= start:
            slot += 80
        if value >= old.pool:
            value += 80 + 3 * 8
        elif value >= start:
            value += 80
        pointers[slot] = value
    pointers[start + 40] = pointers[start + 8]
    pointers[start + 64] = start
    pointers[start + 72] = start + 80
    for slot, target in pointers.items():
        struct.pack_into('<Q', body, slot, target)
    labels = b''.join(struct.pack('<II', at + 80, name)
                      for at, name in struct.iter_unpack('<II', old.label_bytes))
    data = body + struct.pack(f'<{len(pointers)}Q', *pointers) + labels + old.raw[32 + old.pool:]
    header = struct.pack('<4I', len(data) + 32, len(body), len(pointers), 2) + bytes(16)
    return header + data


class ChorelessTests(unittest.TestCase):
    def test_move_export_and_reopen(self):
        raw = moved_people()
        doc = Person(raw)
        self.assertEqual(len(doc.records), 2)
        row = doc.records[1]
        field = doc.by_offset[0x1c2]
        doc.set(row, field, 24)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'Person.bin'
            src.write_bytes(raw)
            out = Path(tmp) / 'out'
            export_suite({'Characters': doc}, {'Characters': src}, out)
            edited = (out / 'romfs/GameData/Person.bin').read_bytes()
            self.assertEqual(src.read_bytes(), raw)
        expected = bytearray(raw)
        struct.pack_into('<h', expected, row.offset + field.offset, 24)
        self.assertEqual(expected, edited)
        other = Person(edited)
        self.assertEqual(other.value(other.by_pid[row.pid], field), 24)

    def test_bad_pointer_and_count_fail_closed(self):
        raw = moved_people()
        pos = raw.index(b'\x01\x12\x25\x20')
        for offset, fmt, value in [(72, '<Q', 0), (64, '<Q', 1), (50, '<H', 65535)]:
            bad = bytearray(raw)
            struct.pack_into(fmt, bad, pos + offset, value)
            with self.assertRaises(DataError):
                Person(bad)

    def test_sources_and_import_guards(self):
        people = Person(moved_people())
        docs = {'Characters': people}
        self.assertFalse(is_choreless(docs))
        people.labels['PID_MOD_SK66_DN_test'] = 1
        self.assertFalse(is_choreless(docs))
        docs['Skills'] = SimpleNamespace(filename='Skill.bin', labels={'SID_MOD_Gamble2': 1})
        self.assertTrue(is_choreless(docs))
        with self.assertRaises(tutorials.TutorialError):
            tutorials.apply_choices(docs, {})
        for name, info in [('CCK/Buyable-mounts.json', {}), ('CCK/Buyable-battalions.json', {}),
                           ('Script/hub/Test.bin.zst', {'tutorial_programs': ['test']})]:
            with self.assertRaisesRegex(DataError, 'Choreless'):
                load_with_scripts(docs, {}, Path('.'), {'documents': {name: info}})

    def test_changed_native_timeline_and_script_guard(self):
        docs, recipe = fixture()
        with patch('fw_editor.is_choreless', return_value=True):
            tutorials.validate_export(docs)
            project = suite_project(docs)
            load_suite_project(docs, project)
            docs['Script'].tutorial_programs.add(recipe.key)
            with self.assertRaisesRegex(DataError, 'Choreless'):
                tutorials.validate_export(docs)
