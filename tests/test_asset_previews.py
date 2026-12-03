"""Synthetic format, preview isolation and malformed-input regressions."""
import base64
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from aid_media import AssetSource, choices, find_romfs, make_payload, suggested
from audio_preview import nintendo_opus, ogg_crc, packet_samples
from media_binary import AssetError, Reader
from model_preview import ModelReader, material_settings
from portrait_preview import ATLAS_MASK, SpineSetup, atlas_regions, portrait_geometry
from texture_preview import TextureArchive, linear_blocks
from visual_viewer import viewer_html


def model_fixture():
    d = bytearray(4096)
    def put(at, fmt, *values):struct.pack_into('<' + fmt, d, at, *values)
    cursor = 0xa00
    def text(value):
        nonlocal cursor
        encoded = value.encode();at = cursor
        put(at, 'H', len(encoded));d[at+2:at+2+len(encoded)] = encoded
        cursor += len(encoded) + 3
        return at
    def dictionary(at, names):
        put(at+4, 'I', len(names))
        for i, name in enumerate(names):put(at+32+i*16, 'Q', text(name))
    d[:4] = b'FRES';d[12:14] = b'\xff\xfe';put(8, 'I', 0x00090100)
    put(0x20, 'Q', text('Synthetic'));put(0x28, 'Q', 0x100);put(0x30, 'Q', 0x850)
    put(0xb0, 'Q', 0x580);put(0x588, 'Q', 0x600)
    dictionary(0x850, ['Synthetic']);dictionary(0x890, ['Triangle']);dictionary(0x8d0, ['Material'])
    d[0x100:0x104] = b'FMDL'
    for delta, ptr in ((24,0x200),(32,0x380),(40,0x300),(48,0x890),(72,0x8d0)):
        put(0x100+delta, 'Q', ptr)
    d[0x200:0x204] = b'FSKL';put(0x210, 'Q', 0x280);put(0x238, '3H', 1,0,0)
    put(0x280, 'Q', text('Root'));put(0x2aa, 'h', -1);put(0x2b4, 'I', 0x1000)
    put(0x2b8, '3f', 1,1,1);put(0x2c4, '4f', 0,0,0,1);put(0x2d4, '3f', 0,2,0)
    d[0x300:0x304] = b'FSHP';put(0x310, 'Q', 0x380);put(0x318, 'Q', 0x400)
    put(0x352, '4HBB', 0,0,0,0,0,1)
    d[0x380:0x384] = b'FVTX';put(0x388,'Q',0x440)
    put(0x3b0, 'Q', 0x500);put(0x3b8,'Q',0x510)
    put(0x3cc, 'BBHIH', 2,1,0,3,0)
    put(0x500,'I',48);put(0x510,'I',16)
    for at,name,fmt,delta in ((0x440,'_p0',0x0518,0),(0x450,'_u0',0x0512,12)):
        put(at,'Q',text(name));struct.pack_into('>H',d,at+8,fmt);put(at+12,'HH',delta,0)
    put(0x420,'5I',0x100,3,1,3,0)
    for i,vertex in enumerate(((0,0,0,0,0),(1,0,0,1,0),(0,1,0,0,1))):
        put(0x600+i*16,'3f2e',*vertex)
    put(0x700,'3H',0,1,2)
    return bytes(d)


def texture_fixture():
    d = bytearray(0x440)
    d[:4] = b'BNTX';d[12:14] = b'\xff\xfe';d[0x20:0x24] = b'Ounc'
    def put(at, fmt, *values):struct.pack_into('<'+fmt,d,at,*values)
    put(0x24,'I',1);put(0x28,'Q',0x100);put(0x100,'Q',0x200)
    d[0x200:0x204] = b'BRTI';put(0x212,'H',1);put(0x21c,'I',0x0b01)
    put(0x224,'5I',2,2,1,1,0);put(0x250,'I',64)
    d[0x258:0x25c] = bytes([2,3,4,5]);put(0x260,'Q',0x180);put(0x270,'Q',0x300)
    put(0x180,'H',4);d[0x182:0x186] = b'Test';put(0x300,'Q',0x400)
    d[0x400:0x408] = bytes([255,0,0,255,0,255,0,255])
    d[0x420:0x428] = bytes([0,0,255,255,255,255,255,255])
    return bytes(d)


def vint(n):
    result = bytearray()
    while n >= 128:result.append((n & 127)|128);n >>= 7
    result.append(n);return bytes(result)


def string(value):
    value=value.encode();return vint(len(value)+1)+value


def opus_fixture():
    packet=b'\xf8\xff\xfe'
    body=struct.pack('>II',len(packet),0)+packet
    return (struct.pack('<IIBBHI4I',0x80000001,24,0,1,0,48000,32,0,0,120)
            +struct.pack('<II',0x80000004,len(body))+body)


def spine_fixture():
    floats=lambda *v:struct.pack('>'+len(v)*'f',*v)
    d=b'\0'*8+string('4.1.24')+floats(0,0,10,10)+b'\0'
    d+=vint(1)+string('Tile')
    d+=vint(1)+string('Root')+floats(0,0,0,1,1,0,0,0)+b'\0\0'
    d+=vint(1)+string('Slot')+b'\0'+b'\xff'*8+b'\x01\0'
    d+=b'\0\0\0'  # no IK / transform / path constraints
    d+=b'\x01\0\x01\x01'  # one default-skin slot, one attachment
    d+=b'\0\0\x01'+floats(0,0,0,1,1,10,10)+b'\xff'*4+b'\0'
    return d


class PreviewFormatTests(unittest.TestCase):
    def test_model_geometry_rigid_transform_and_material_metadata(self):
        raw=model_fixture();model=ModelReader(raw).read()
        self.assertEqual(len(model['meshes']),1)
        mesh=model['meshes'][0]
        self.assertEqual(mesh['positions'],[0,2,0,1,2,0,0,3,0])
        self.assertEqual(mesh['indices'],[0,1,2]);self.assertEqual(mesh['uv'],[0,0,1,0,0,1])
        self.assertEqual(model['bones'][0]['name'],'Root')
        self.assertEqual(ModelReader(raw).r.data,raw)
        # MATB names include hash fields, not just fixed-width plain strings.
        fixed=lambda s,n:s.encode().ljust(n,b'\0')
        mat=struct.pack('<HHI',2,1,1)+fixed('Material',32)+fixed('Chara',16)+fixed('Skin',32)
        mat+=struct.pack('<4I',1,1,0,0)+fixed('BaseColorMultiplier0',32)+struct.pack('<I3f',3,.5,.5,.5)
        mat+=b'\x12\x34\x56\x78'+fixed('Test_BC',40)+b'\0'*8+fixed('Textures/Test',76)
        settings=material_settings(mat)
        self.assertEqual(settings['Material']['textures'][0]['name'],'Test_BC')
        self.assertEqual(ModelReader(raw).read(settings)['meshes'][0]['tint'],[.5,.5,.5])

    def test_invalid_models_never_render_out_of_bounds_geometry(self):
        for at,fmt,value in ((0x28,'Q',999999),(8,'I',0xa0000),(0x700,'H',300),
                             (0x600,'f',float('nan')),(0x2aa,'h',0)):
            data=bytearray(model_fixture());struct.pack_into('<'+fmt,data,at,value)
            with self.subTest(offset=at),self.assertRaises(AssetError):ModelReader(data).read()

    def test_switch2_gob_order_is_distinct_from_switch1(self):
        # Hand-labelled 16-byte GOB pieces: X4 and Y1 exchange address bits.
        gob=b''.join(bytes([n])*16 for n in range(32))
        old=linear_blocks(gob,8,16,4,4,16,0,False)
        new=linear_blocks(gob,8,16,4,4,16,0,True)
        self.assertEqual(old[16],2);self.assertEqual(new[16],4)
        self.assertEqual(old[64],4);self.assertEqual(new[64],2)
        self.assertEqual(old[32],1);self.assertEqual(new[32],1)

    def test_bntx_rgba_channels_and_png_integrity_without_optional_decoder(self):
        raw=texture_fixture();archive=TextureArchive(raw)
        expected=bytes([255,0,0,255,0,255,0,255,0,0,255,255,255,255,255,255])
        self.assertEqual(archive.decode('Test')['rgba'],expected)
        image=archive.png('Test');self.assertTrue(image.startswith(b'\x89PNG\r\n\x1a\n'))
        cursor=8;compressed=b''
        while cursor<len(image):
            n=struct.unpack_from('>I',image,cursor)[0];kind=image[cursor+4:cursor+8];data=image[cursor+8:cursor+8+n]
            self.assertEqual(struct.unpack_from('>I',image,cursor+8+n)[0],zlib.crc32(kind+data))
            if kind==b'IDAT':compressed+=data
            cursor+=12+n
        self.assertEqual(zlib.decompress(compressed),b'\0'+expected[:8]+b'\0'+expected[8:])
        broken=bytearray(raw);struct.pack_into('<I',broken,0x224,100000)
        with self.assertRaises(AssetError):TextureArchive(broken)
        # Optional decoder absence must have an actionable error, not break the
        # normal editor or silently present compressed blocks as an image.
        from unittest.mock import patch
        import sys
        compressed=bytearray(raw);struct.pack_into('<I',compressed,0x21c,0x1a01)
        with patch.dict(sys.modules,{'texture2ddecoder':None}),self.assertRaisesRegex(AssetError,'texture2ddecoder'):
            TextureArchive(compressed).decode('Test')

    def test_portrait_atlas_mask_setup_pose_and_rotated_uvs(self):
        atlas=b't.png\nsize:10,10\npma:true\nTile\nbounds:0,0,10,10\n'
        encoded=bytes(v^ATLAS_MASK[i%len(ATLAS_MASK)] for i,v in enumerate(atlas))
        regions=atlas_regions(encoded)
        setup=SpineSetup(spine_fixture()).read()
        portrait=portrait_geometry(setup,regions,10,10)
        self.assertEqual(len(portrait['layers']),1)
        layer=portrait['layers'][0]
        self.assertAlmostEqual(min(layer['positions']),-5)
        self.assertAlmostEqual(max(layer['positions']),5)
        self.assertEqual(layer['uv'],[0,1,1,1,1,0,0,0])
        with self.assertRaises(AssetError):atlas_regions(b'not an atlas')
        with self.assertRaises(AssetError):SpineSetup(spine_fixture()[:25]).read()

    def test_nintendo_opus_rewrap_duration_lacing_and_crc(self):
        self.assertEqual(ogg_crc(b'123456789'),0x89a1897f)
        packet=b'\xf8\xff\xfe'  # standard 20 ms Opus silence packet
        body=struct.pack('>II',len(packet),0)+packet
        raw=struct.pack('<IIBBHI4I',0x80000001,24,0,1,0,48000,32,0,0,120)
        raw+=struct.pack('<II',0x80000004,len(body))+body
        audio=nintendo_opus(raw)
        self.assertAlmostEqual(audio['duration'],.0175)
        ogg=audio['ogg'];cursor=0;packets=[]
        while cursor<len(ogg):
            self.assertEqual(ogg[cursor:cursor+4],b'OggS')
            n=ogg[cursor+26];size=27+n+sum(ogg[cursor+27:cursor+27+n])
            page=bytearray(ogg[cursor:cursor+size]);crc=struct.unpack_from('<I',page,22)[0]
            struct.pack_into('<I',page,22,0);self.assertEqual(crc,ogg_crc(page))
            packets.append(bytes(page[27+n:]));cursor+=size
        self.assertEqual(packets[-1],packet)
        self.assertTrue(packets[0].startswith(b'OpusHead'))
        for bad in (raw[:-1],b'not opus'):
            with self.assertRaises(AssetError):nintendo_opus(bad)
        with self.assertRaises(AssetError):packet_samples(b'\x03\x3f')

    def test_generated_viewer_cannot_inject_asset_names_as_script_or_markup(self):
        malicious='</script><script>alert(1)</script>'
        page=viewer_html({'title':malicious,'metadata':[malicious]})
        self.assertNotIn('<title>'+malicious,page)
        payload=page.split('<script id="payload" type="application/json">',1)[1].split('</script>',1)[0]
        self.assertNotIn('<',payload)
        self.assertEqual(json.loads(payload)['title'],malicious)
        self.assertNotIn('<script src=',page)


class AssetSourceTests(unittest.TestCase):
    def test_only_positive_candidates_and_matching_condition_groups_are_suggested(self):
        from types import SimpleNamespace
        from asset_index import AssetField, AssetRow
        fields=tuple(AssetField(name,'string',8,i*8) for i,name in enumerate(('条件','体モデル','頭モデル','髪モデル')))
        positive=AssetRow('AssetTable.bin','アセットテーブル',1,0,'',fields,
                          {0:[['AID_ALPHA','JID_A'],['AID_OTHER','JID_B']],8:'CD_001',16:'HD_001',24:'HR_001'})
        negative=AssetRow('AssetTable.bin','アセットテーブル',2,0,'',fields,
                          {0:[['!AID_ALPHA']],8:'CD_999',16:'',24:''})
        voice_fields=(AssetField('ボイス','string',8,0),AssetField('フェイス','string',8,8))
        fid=AssetRow('AssetTable.bin','容姿情報',3,0,'FID_Alpha',voice_fields,{0:'Test0',8:'001'})
        index=SimpleNamespace(rows_by_aid={'AID_ALPHA':[positive,negative]},
                              mentions_by_row={positive.key:[('AID_ALPHA',False)],negative.key:[('AID_ALPHA',True)]},
                              linked_rows=lambda aid:[fid])
        available=choices(index,'AID_ALPHA')
        self.assertEqual(available['body'],['CD_001'])
        self.assertEqual(available['portrait'],['001']);self.assertEqual(available['voice'],['Test0'])
        self.assertEqual(available['references'][0]['conditions'],[['AID_ALPHA','JID_A']])
        self.assertEqual(suggested(available)['head'],'HD_001')

    def test_folder_discovery_exact_voice_matching_and_path_boundaries(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'romfs';(root/'Character/CD/Test').mkdir(parents=True)
            (root/'GameData').mkdir();model=root/'Character/CD/Test/CD_Test.bfres';model.write_bytes(b'local sample')
            self.assertEqual(find_romfs(Path(temp)),root.resolve())
            self.assertEqual(find_romfs(root/'GameData'),root.resolve())
            source=AssetSource(root)
            self.assertEqual(source.model('CD_Test#(-A)')[0],model.resolve())
            self.assertEqual(source.model('CD_Test#(-A)')[2],'#(-A)')
            with self.assertRaises(AssetError):source.safe('../outside')
            with self.assertRaises(AssetError):source.portrait('../outside')
            for name in ('V_EN_AV_Test0_Damage.opus','V_EN_MID_LevelUp_Test0_01.opus','V_EN_AV_Test01_Damage.opus'):
                path=root/'Sound/stream/V_EN'/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(opus_fixture())
            self.assertEqual([p.name for p in source.voices('Test0')],['V_EN_AV_Test0_Damage.opus','V_EN_MID_LevelUp_Test0_01.opus'])
            before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
            payload=make_payload(source,{'voice':'Test0'},'Filtered voices',voice_filter='levelup')
            self.assertEqual([v['name'] for v in payload['voices']],['V_EN_MID_LevelUp_Test0_01'])
            with self.assertRaisesRegex(AssetError,'No previewable'):
                make_payload(source,{},'Empty')
            with self.assertRaisesRegex(AssetError,'cancelled'):
                make_payload(source,{},'Cancelled',cancelled=lambda:True)
            self.assertEqual(before,{p:p.read_bytes() for p in root.rglob('*') if p.is_file()})

    @unittest.skipIf(os.name=='nt','The desktop shortcut installer is Linux-only.')
    def test_installer_uses_the_local_viewer_environment_and_quotes_spaces(self):
        from unittest.mock import patch
        import subprocess
        import sys
        script=(Path(__file__).resolve().parents[1]/'install.sh').read_text()
        embedded=script.split("<<'PY'\n",1)[1].rsplit('\nPY',1)[0]
        with tempfile.TemporaryDirectory() as temp:
            project=Path(temp)/'CCK folder';project.mkdir();(project/'fw_editor.py').write_text('# editor')
            interpreter=project/'.venv/bin/python';interpreter.parent.mkdir(parents=True);interpreter.write_text('')
            user=Path(temp)/'user';desktop=user/'Desktop'
            def run(args,**kwargs):
                return subprocess.CompletedProcess(args,0,stdout=str(desktop)+'\n' if args[0]=='xdg-user-dir' else '')
            with patch.object(Path,'home',return_value=user),patch('subprocess.run',side_effect=run),patch.object(sys,'argv',['install',str(project)]):
                exec(compile(embedded,'install.sh','exec'),{})
            entry=(desktop/'fw-character-editor.desktop').read_text()
            self.assertIn(f'Exec="{interpreter}" "{project / "fw_editor.py"}"',entry)


ASSETS=Path(os.environ.get('FW_PREVIEW_ASSETS','/nonexistent/preview-assets'))
@unittest.skipUnless((ASSETS/'Character/CD/095/CD_095.bfres.zst').is_file(),
                     'Set FW_PREVIEW_ASSETS for optional user-supplied asset checks.')
class RealPreviewTests(unittest.TestCase):
    def test_supplied_models_materials_portrait_and_audio(self):
        from media_binary import load_asset
        for code in ('095','019'):
            for kind in ('CD','HD','HR'):
                folder=ASSETS/'Character'/kind/code
                path=folder/f'{kind}_{code}.bfres.zst'
                if not path.is_file():continue
                original=path.read_bytes()
                settings=material_settings(load_asset(folder/f'{kind}_{code}.matb.zst'))
                model=ModelReader(load_asset(path)).read(settings)
                self.assertTrue(model['meshes']);self.assertFalse(model['warnings'])
                self.assertEqual(path.read_bytes(),original)
            folder=ASSETS/'UI/Face'/code
            if not (folder/f'{code}.skel.zst').is_file():continue
            setup=SpineSetup(load_asset(folder/f'{code}.skel.zst')).read()
            regions=atlas_regions(load_asset(folder/f'{code}.atlas.zst'))
            archive=TextureArchive(load_asset(folder/f'{code}.bntx.zst'))
            tex=archive.textures[code]
            self.assertTrue(portrait_geometry(setup,regions,tex['width'],tex['height'])['layers'])
        for path in (ASSETS/'Sound').rglob('*.opus'):
            self.assertGreater(nintendo_opus(path.read_bytes())['duration'],0)


if __name__=='__main__':unittest.main()
