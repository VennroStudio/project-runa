import json
from pathlib import Path
import struct
import tempfile
import unittest

from model_files import import_model, read_model_name, retained_model


class ModelFilesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.store = self.directory / 'models'
        self.source = self.directory / 'selected.vrm'
        self.bundled = Path(__file__).resolve().parents[1] / 'assets' / 'runa.vrm'

    def test_import_survives_removing_original_and_keeps_builtin(self):
        self.source.write_bytes(self.bundled.read_bytes())
        filename, name = import_model(self.source, self.store)
        self.source.unlink()
        self.assertEqual(name, 'Runa')
        self.assertEqual(read_model_name(retained_model(self.store, filename)), name)
        self.assertEqual(read_model_name(self.bundled), name)

    def test_rejects_truncation_and_allows_retry(self):
        self.source.write_bytes(self.bundled.read_bytes()[:512])
        with self.assertRaises(ValueError):
            import_model(self.source, self.store)
        self.assertEqual(list(self.store.iterdir()), [])
        self.source.write_bytes(self.bundled.read_bytes())
        self.assertEqual(import_model(self.source, self.store)[1], 'Runa')

    def test_rejects_external_resources(self):
        data = self.bundled.read_bytes()
        n = struct.unpack_from('<I', data, 12)[0]
        doc = json.loads(data[20:20+n])
        doc['images'][0]['uri'] = 'file:///unrelated.png'
        chunk = json.dumps(doc).encode()
        chunk += b' ' * (-len(chunk) % 4)
        blob = struct.pack('<I4s', len(chunk), b'JSON') + chunk + data[20+n:]
        self.source.write_bytes(struct.pack('<4sII', b'glTF', 2, 12+len(blob)) + blob)
        with self.assertRaisesRegex(ValueError, 'external'):
            import_model(self.source, self.store)

    def test_only_managed_names_can_be_restored(self):
        with self.assertRaises(ValueError):
            retained_model(self.store, '../other.vrm')


if __name__ == '__main__':
    unittest.main()
