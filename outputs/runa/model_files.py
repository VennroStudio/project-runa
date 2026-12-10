"""Private copies of self-contained VRM 1.0 models selected by the user."""
import json
from pathlib import Path
import re
import shutil
import struct
import tempfile


_REQUIRED_BONES = ('hips', 'spine', 'head') + tuple(
    side + bone for side in ('left', 'right')
    for bone in ('UpperLeg', 'LowerLeg', 'Foot', 'UpperArm', 'LowerArm', 'Hand')
)


def retained_model(directory, filename):
    if not isinstance(filename, str) or not re.fullmatch(r'avatar-[a-z0-9_]{8}\.vrm', filename):
        raise ValueError('Invalid saved model name.')
    return directory / filename


def read_model_name(path):
    size = path.stat().st_size
    with path.open('rb') as stream:
        header = stream.read(20)
        if len(header) != 20:
            raise ValueError('The VRM file is damaged or incomplete.')
        magic, version, length, json_size, chunk_type = struct.unpack('<4sIII4s', header)
        if (magic, version, chunk_type) != (b'glTF', 2, b'JSON'):
            raise ValueError('Choose a binary VRM 1.0 model file.')
        if length != size or json_size > size - 20 or json_size % 4:
            raise ValueError('The VRM file size does not match its header.')
        try:
            doc = json.loads(stream.read(json_size))
            vrm = doc['extensions']['VRMC_vrm']
            if doc['asset']['version'] != '2.0' or vrm['specVersion'] != '1.0':
                raise ValueError('Choose a VRM 1.0 humanoid model.')
            bones = vrm['humanoid']['humanBones']
            nodes = doc['nodes']
            for name in _REQUIRED_BONES:
                index = bones[name]['node']
                if type(index) is not int or not 0 <= index < len(nodes):
                    raise ValueError('The model contains invalid bone references.')
            resources = doc.get('buffers', []) + doc.get('images', [])
            if any('uri' in r and not str(r['uri']).lower().startswith('data:') for r in resources):
                raise ValueError('The file references external assets. Embed them when exporting the VRM.')
            name = vrm['meta'].get('name')
            if not isinstance(name, str) or not name.strip():
                raise ValueError('The VRM file is missing a model name.')
        except (KeyError, TypeError, AttributeError, UnicodeError, json.JSONDecodeError, RecursionError) as error:
            raise ValueError('Could not read the VRM 1.0 humanoid model data.') from error
        while stream.tell() < size:
            chunk = stream.read(8)
            if len(chunk) != 8:
                raise ValueError('Invalid VRM chunk header.')
            length, _ = struct.unpack('<I4s', chunk)
            if length % 4 or length > size - stream.tell():
                raise ValueError('Invalid VRM data chunk.')
            stream.seek(length, 1)
    return name.strip()[:160]


def import_model(source, directory):
    source = Path(source)
    if not source.is_file():
        raise ValueError('Choose a local VRM file.')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with source.open('rb') as original:
        with tempfile.NamedTemporaryFile(dir=directory, prefix='avatar-', suffix='.vrm', delete=False) as copy:
            path = Path(copy.name)
            try:
                shutil.copyfileobj(original, copy, length=1024 * 1024)
                copy.flush()
                return path.name, read_model_name(path)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
