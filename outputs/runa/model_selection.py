"""Coordinate the GTK settings, private VRM copy and WebGL preview."""
from pathlib import Path
import threading
from gi.repository import GLib

from model_files import import_model, read_model_name, retained_model


class ModelSelection:
    def __init__(self, app, directory):
        self.app = app
        self.directory = directory
        self.name = 'Runa'
        self.note = ''
        self.serial = 0
        self.pending = None

    def open_store(self):
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            files = list(self.directory.glob('avatar-*.vrm'))
        except OSError as error:
            self.note = 'Model folder unavailable. ' + str(error)
            return False
        for file in files:
            if file.name == self.saved:
                continue
            try:
                retained_model(self.directory, file.name).unlink(missing_ok=True)
            except (ValueError, OSError):
                pass
        return True

    @property
    def saved(self):
        return self.app.prefs.get('model_file')

    def refresh(self):
        if self.app.preferences:
            self.app.preferences.refresh_model()

    def restore(self):
        if self.saved:
            self.begin(restoring=True)
        else:
            self.refresh()

    def begin(self, source=None, restoring=False):
        if self.pending or not self.app.ready:
            return
        self.serial += 1
        self.pending = {'serial': self.serial, 'previous': self.saved,
                        'restoring': restoring, 'filename': None, 'name': 'Runa'}
        self.note = 'Preparing model…'
        self.refresh()
        if source is None and not restoring:
            self.app.js('prepareModel', self.serial, 'assets/runa.vrm')
            return
        serial, saved = self.serial, self.saved

        def copy_and_check():
            try:
                if restoring:
                    filename = saved
                    name = read_model_name(retained_model(self.directory, saved))
                else:
                    filename, name = import_model(Path(source), self.directory)
                GLib.idle_add(self.validated, serial, filename, name)
            except (ValueError, OSError) as error:
                GLib.idle_add(self.failed, serial, str(error))

        threading.Thread(target=copy_and_check, daemon=True).start()

    def validated(self, serial, filename, name):
        if self.pending and self.pending['serial'] == serial:
            self.pending.update(filename=filename, name=name)
            self.app.js('prepareModel', serial, retained_model(self.directory, filename).as_uri())
        return False

    def forget(self, filename):
        if filename:
            try:
                retained_model(self.directory, filename).unlink(missing_ok=True)
            except (ValueError, OSError):
                pass

    def message(self, kind, data):
        if not self.pending or self.pending['serial'] != data.get('serial'):
            return
        pending = self.pending
        if kind == 'modelPrepared':
            self.app.js('activateModel', pending['serial'])
        elif kind == 'modelActivated':
            try:
                if not pending['restoring']:
                    self.app.set_preference('model_file', pending['filename'])
            except OSError as error:
                self.app.js('discardModel', pending['serial'])
                self.failed(pending['serial'], str(error))
                return
            self.app.js('commitModel', pending['serial'])
            self.name = pending['name']
            if pending['previous'] != pending['filename']:
                self.forget(pending['previous'])
            self.pending = None
            self.note = ''
            self.refresh()
        elif kind == 'modelFailed':
            print('VRM:', data.get('error', ''), flush=True)
            self.failed(pending['serial'], 'Could not render the model. Check its skeleton, mesh and textures in a VRM editor.')

    def failed(self, serial, message):
        if self.pending and self.pending['serial'] == serial:
            pending = self.pending
            if not pending['restoring'] and pending['filename'] != self.saved:
                self.forget(pending['filename'])
            self.pending = None
            self.note = 'Could not select the model. ' + message
            self.refresh()
        return False
