"""Resolve local AID assets and prepare a read-only visual preview payload."""
import base64
import json
import os
from pathlib import Path
import re

from audio_preview import nintendo_opus
from media_binary import AssetError, load_asset
from model_preview import ModelReader, material_settings
from portrait_preview import SpineSetup, atlas_regions, portrait_geometry
from texture_preview import TextureArchive
from visual_viewer import pack_mesh
from asset_index import aid_tokens, flatten

MODEL_ID = re.compile(r'^(CD|HD|HR)_[A-Za-z0-9_-]+')
COMPONENTS = {'body': '体モデル', 'head': '頭モデル', 'hair': '髪モデル'}


def find_romfs(path):
    path = Path(path).expanduser().resolve()
    if path.is_file():
        path = path.parent
    candidates = [path, path / 'romfs', path.parent] if path.name == 'GameData' else [path, path / 'romfs']
    for candidate in candidates:
        if any((candidate / folder).is_dir() for folder in ('Character', 'UI', 'Sound')):
            return candidate
    raise AssetError('Choose the extracted romfs folder, or its parent, containing Character, UI or Sound assets.')


def choices(index, aid):
    result = {key: set() for key in (*COMPONENTS, 'portrait', 'voice')}
    rows = []
    for row in index.rows_by_aid.get(aid, []):
        if (aid, False) in index.mentions_by_row.get(row.key, ()):
            rows.append(row)
    rows.extend(index.linked_rows(aid))
    references, seen = [], set()
    for row in rows:
        if row.key in seen:
            continue
        seen.add(row.key)
        values = {field.name: row.values[field.offset] for field in row.fields}
        model_values = {}
        for key, name in COMPONENTS.items():
            value = values.get(name, '')
            if isinstance(value, str) and MODEL_ID.match(value):
                result[key].add(value)
                model_values[key] = value
        if row.group == '容姿情報':
            for key, name in (('portrait', 'フェイス'), ('voice', 'ボイス')):
                value = values.get(name, '')
                if isinstance(value, str) and value:
                    result[key].add(value)
        if model_values or row.group == '容姿情報':
            condition = values.get('条件', [])
            matching = [group for group in condition if any((aid, False) in aid_tokens(text) for text in flatten(group))]
            if matching:
                condition = matching
            media = {'portrait': values.get('フェイス', ''), 'voice': values.get('ボイス', '')}
            references.append({'source': row.source, 'row': row.index, 'label': row.label,
                               'models': model_values, 'media': media, 'conditions': condition})
    result = {key: sorted(values, key=str.casefold) for key, values in result.items()}
    result['references'] = references
    return result


def suggested(available):
    result = {key: values[0] if values else '' for key, values in available.items() if key != 'references'}
    portrait = result.get('portrait', '')
    code = re.match(r'\d+', portrait)
    if code:
        for key in COMPONENTS:
            matching = [value for value in available[key] if value.split('_', 1)[-1].startswith(code.group())]
            if matching:
                result[key] = matching[0]
    return result


class AssetSource:
    def __init__(self, path):
        self.root = find_romfs(path)
        self._models = None
        self._voice_files = {}

    def safe(self, relative):
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise AssetError('Asset reference is outside the selected asset folder.')
        return path

    def existing(self, relative):
        for suffix in ('.zst', ''):
            path = self.safe(str(relative) + suffix)
            if path.is_file():
                return path
        return None

    def model(self, reference):
        match = MODEL_ID.match(reference)
        if not match:
            raise AssetError('Enter an existing CD_, HD_ or HR_ model ID.')
        name = match.group()
        if self._models is None:
            self._models = {}
            for kind in ('CD', 'HD', 'HR'):
                folder = self.root / 'Character' / kind
                if not folder.is_dir():
                    continue
                scanned = 0
                for base, directories, files in os.walk(folder, followlinks=False):
                    directories.sort()
                    for filename in sorted(files):
                        scanned += 1
                        if scanned > 100000:
                            raise AssetError('Character asset index exceeds the preview limit.')
                        if filename.endswith(('.bfres', '.bfres.zst')):
                            key = filename.split('.bfres', 1)[0].casefold()
                            path = self.safe(Path(base).relative_to(self.root) / filename)
                            self._models.setdefault(key, []).append(path)
        matches = self._models.get(name.casefold(), [])
        if not matches:
            raise AssetError('Model asset not found: ' + name)
        if len(matches) > 1:
            # Prefer compressed/uncompressed versions only when their base path
            # agrees; otherwise a name is ambiguous and must not silently win.
            stems = {str(path).removesuffix('.zst') for path in matches}
            if len(stems) > 1:
                raise AssetError('More than one asset has the model name ' + name)
        path = sorted(matches, key=lambda p: p.suffix != '.zst')[0]
        material = self.existing(Path(str(path.relative_to(self.root)).removesuffix('.zst')).with_suffix('.matb'))
        return path, material, reference[len(name):]

    def portrait(self, portrait_id):
        if not re.fullmatch(r'[A-Za-z0-9_-]+', portrait_id):
            raise AssetError('Enter an existing portrait ID without path separators.')
        base = Path('UI/Face') / portrait_id / portrait_id
        return {kind: self.existing(str(base) + '.' + kind) for kind in ('bntx', 'atlas', 'skel')}

    def voices(self, voice_id, language='EN'):
        if not re.fullmatch(r'[A-Za-z0-9_-]+', voice_id) or language not in ('EN', 'JP'):
            raise AssetError('Choose a voice ID and English or Japanese language.')
        if language not in self._voice_files:
            folder = self.root / 'Sound/stream' / ('V_' + language)
            files, scanned = [], 0
            if folder.is_dir():
                for base, directories, names in os.walk(folder, followlinks=False):
                    directories.sort()
                    for name in sorted(names):
                        scanned += 1
                        if scanned > 200000:
                            raise AssetError('Voice asset index exceeds the preview limit.')
                        if name.lower().endswith('.opus'):
                            path = self.safe(Path(base).relative_to(self.root) / name)
                            files.append(path)
            self._voice_files[language] = files
        pattern = re.compile(r'(?:^|[/_])' + re.escape(voice_id) + r'(?:[/_.]|$)', re.I)
        return sorted((p for p in self._voice_files[language] if pattern.search(p.relative_to(self.root).as_posix())),
                      key=lambda p: p.relative_to(self.root).as_posix().casefold())


def make_payload(source, selection, title, *, language='EN', include_voices=True,
                 voice_filter='', progress=lambda text: None, cancelled=lambda: False):
    result = {'title': title, 'meshes': [], 'textures': {}, 'voices': [], 'warnings': [],
              'metadata': [], 'modelMetadata': []}
    errors = []

    def check():
        if cancelled():
            raise AssetError('Preview cancelled.')

    for key in COMPONENTS:
        check()
        reference = selection.get(key, '').strip()
        if not reference:
            continue
        progress('Reading ' + key + ' model…')
        result['metadata'].append(key.title() + ': ' + reference)
        try:
            path, material_path, modifiers = source.model(reference)
            settings = material_settings(load_asset(material_path)) if material_path else {}
            model = ModelReader(load_asset(path)).read(settings)
            result['meshes'].extend(pack_mesh(mesh) for mesh in model['meshes'])
            result['modelMetadata'].append(f'{path.name}: {len(model["meshes"])} meshes · {len(model["bones"])} bones')
            result['modelMetadata'].append('Bones: ' + ', '.join(bone['name'] for bone in model['bones']))
            result['modelMetadata'].append('Materials: ' + ', '.join(settings))
            for name, info in settings.items():
                result['modelMetadata'].append(name + ' · ' + info['shader'] + ' / ' + info['variant'])
                result['modelMetadata'].append('  Parameters: ' + json.dumps(info['values'], ensure_ascii=False))
                result['modelMetadata'].append('  Textures: ' + ', '.join(t['name'] for t in info['textures']))
            result['warnings'].extend(model['warnings'])
            if modifiers:
                result['warnings'].append(reference + ': model-part modifiers are shown but not applied automatically; use Model parts to choose visibility.')
            needed = {mesh['texture'] for mesh in model['meshes'] if mesh['texture']}
            progress('Decoding ' + key + ' textures…')
            for raw in model['textures'].values():
                archive = TextureArchive(raw)
                for name in needed & set(archive.textures):
                    check()
                    try:
                        result['textures'][name] = base64.b64encode(archive.png(name)).decode('ascii')
                    except (AssetError, ValueError, RuntimeError) as exc:
                        result['warnings'].append(str(exc))
            external = set()
            for info in settings.values():
                for slot in info['textures']:
                    if slot['name'] in needed - set(result['textures']) and slot['source']:
                        external.add(slot['source'].replace('\\', '/'))
            for reference_path in sorted(external):
                check()
                try:
                    filename = reference_path if reference_path.endswith('.bntx') else reference_path + '.bntx'
                    path = source.existing(filename)
                    if path is None:
                        continue
                    archive = TextureArchive(load_asset(path))
                    for name in (needed - set(result['textures'])) & set(archive.textures):
                        check()
                        result['textures'][name] = base64.b64encode(archive.png(name)).decode('ascii')
                except (AssetError, OSError, ValueError, RuntimeError) as exc:
                    result['warnings'].append(str(exc))
            missing = needed - set(result['textures'])
            if missing:
                result['warnings'].append('Using fallback material colors for missing/unavailable textures: ' + ', '.join(sorted(missing)))
        except (AssetError, OSError, UnicodeError, ValueError) as exc:
            errors.append(key.title() + ': ' + str(exc))
    check()
    portrait_id = selection.get('portrait', '').strip()
    if portrait_id:
        result['metadata'].append('Portrait: ' + portrait_id)
        progress('Assembling portrait…')
        try:
            paths = source.portrait(portrait_id)
            if not all(paths.values()):
                raise AssetError('Portrait requires its BNTX, atlas and skeleton files.')
            archive = TextureArchive(load_asset(paths['bntx']))
            name = portrait_id if portrait_id in archive.textures else next(iter(archive.textures), None)
            if name is None:
                raise AssetError('Portrait texture archive is empty.')
            texture = archive.textures[name]
            skeleton = SpineSetup(load_asset(paths['skel'])).read()
            regions = atlas_regions(load_asset(paths['atlas']))
            if len({item['page'] for item in regions.values()}) != 1:
                raise AssetError('Multi-page portraits are not supported yet.')
            portrait = portrait_geometry(skeleton, regions, texture['width'], texture['height'])
            result['warnings'].extend(portrait.pop('warnings'))
            portrait['layers'] = [pack_mesh(layer) for layer in portrait['layers']]
            portrait.update(id=portrait_id, png=base64.b64encode(archive.png(name)).decode('ascii'))
            result['portrait'] = portrait
        except (AssetError, OSError, UnicodeError, ValueError, RuntimeError) as exc:
            errors.append('Portrait: ' + str(exc))
    check()
    voice_id = selection.get('voice', '').strip()
    if voice_id and include_voices:
        result['metadata'].append('Voice set: ' + voice_id + ' · ' + language)
        progress('Finding voice clips…')
        try:
            files = source.voices(voice_id, language)
            if voice_filter.strip():
                query = voice_filter.strip().casefold()
                files = [p for p in files if query in p.relative_to(source.root).as_posix().casefold()]
                result['metadata'].append('Voice clip filter: ' + voice_filter.strip())
            total = 0
            for i, path in enumerate(files[:100]):
                check()
                if total + path.stat().st_size > 32 * 1024 * 1024:
                    break
                progress(f'Preparing voice clips… {i + 1}/{min(len(files), 100)}')
                try:
                    audio = nintendo_opus(load_asset(path))
                    if total + len(audio['ogg']) > 32 * 1024 * 1024:
                        break
                    total += len(audio['ogg'])
                    result['voices'].append({'name': path.stem, 'duration': audio['duration'],
                                             'ogg': base64.b64encode(audio['ogg']).decode('ascii')})
                except (AssetError, OSError, ValueError) as exc:
                    errors.append(path.name + ': ' + str(exc))
            if len(files) > len(result['voices']):
                result['warnings'].append(f'Voice preview contains {len(result["voices"])} of {len(files)} matching clips (100-clip / 32 MiB limit). Use the clip filter in CCK to choose other clips.')
            if not files:
                result['warnings'].append('No exact voice-set matches found in the selected language assets.')
        except (AssetError, OSError, ValueError) as exc:
            errors.append('Voices: ' + str(exc))
    if not result['meshes'] and not result.get('portrait') and not result['voices']:
        raise AssetError('No previewable assets were found.\n\n' + '\n'.join(errors[:8]))
    result['warnings'] = sorted(set(result['warnings'] + errors))
    result['metadata'].append('Components are manually selected from referenced candidates; class, outfit and story conditions are not evaluated.')
    return result
