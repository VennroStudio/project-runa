from pathlib import Path
import tempfile
import unittest

from model_selection import ModelSelection


class Host:
    def __init__(self):
        self.prefs = {'model_file': 'avatar-previous.vrm'}
        self.preferences = None
        self.ready = True
        self.commands = []

    def js(self, *args):
        self.commands.append(args)

    def set_preference(self, key, value):
        self.prefs[key] = value


class ModelSelectionTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.host = Host()
        self.models = ModelSelection(self.host, self.directory)
        self.previous = self.directory / self.models.saved
        self.previous.touch()
        self.models.begin()  # A user requested restoration of the bundled Runa.
        self.ticket = {'serial': self.models.serial}

    def test_saves_only_after_activation(self):
        self.models.message('modelPrepared', self.ticket)
        self.assertEqual(self.host.commands[-1], ('activateModel', self.models.serial))
        self.assertEqual(self.models.saved, self.previous.name)
        self.assertTrue(self.previous.exists())
        self.models.message('modelActivated', self.ticket)
        self.assertEqual(self.host.commands[-1], ('commitModel', self.models.serial))
        self.assertIsNone(self.models.saved)
        self.assertFalse(self.previous.exists())

    def test_storage_failure_keeps_previous_model_and_releases_candidate(self):
        def read_only(key, value):
            raise OSError('read-only filesystem')
        self.host.set_preference = read_only
        self.models.message('modelActivated', self.ticket)
        self.assertEqual(self.host.commands[-1], ('discardModel', self.models.serial))
        self.assertEqual(self.models.saved, self.previous.name)
        self.assertTrue(self.previous.exists())
        self.assertIsNone(self.models.pending)
        self.assertIn('read-only', self.models.note)

    def test_late_confirmation_cannot_overwrite_a_newer_request(self):
        self.models.message('modelFailed', {**self.ticket, 'error': 'bad rig'})
        self.models.begin()
        self.models.message('modelActivated', self.ticket)
        self.assertEqual(self.models.saved, self.previous.name)
        self.assertEqual(self.models.pending['serial'], self.ticket['serial'] + 1)


if __name__ == '__main__':
    unittest.main()
