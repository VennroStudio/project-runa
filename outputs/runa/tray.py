"""Desktop tray entry and companion preferences."""
import ctypes
from gi.repository import Gtk


class Tray:
    def __init__(self, app):
        # The desktop supplies libayatana even when its optional GI typelib
        # isn't installed. Let the native library publish the GTK menu.
        self.lib = ctypes.CDLL("libayatana-appindicator3.so.1")
        pointer = ctypes.c_void_p
        self.lib.app_indicator_new.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        self.lib.app_indicator_new.restype = pointer
        self.lib.app_indicator_set_title.argtypes = [pointer, ctypes.c_char_p]
        self.lib.app_indicator_set_status.argtypes = [pointer, ctypes.c_int]
        self.lib.app_indicator_set_menu.argtypes = [pointer, pointer]
        self.indicator = self.lib.app_indicator_new(b"runa-companion", b"face-smile-symbolic", 0)
        self.lib.app_indicator_set_title(self.indicator, b"Runa")
        self.menu = Gtk.Menu()
        dances=Gtk.Menu()
        dance=Gtk.MenuItem(label="Dances")
        dance.set_submenu(dances)
        self.menu.append(dance)
        for label,mode in [("Spin Dance","dance"),("Swing","dance_swing")]:
            item=Gtk.MenuItem(label=label)
            item.connect("activate",lambda _,name=mode:app.leisure.request(name))
            dances.append(item)
        for title, action in [("Stop Dance or Movie Mode",app.leisure.stop),
                              ("Runa Settings…", app.show_preferences), ("Quit", app.quit)]:
            item = Gtk.MenuItem(label=title)
            item.connect("activate", lambda _, callback=action: callback())
            self.menu.append(item)
        self.menu.show_all()
        self.lib.app_indicator_set_menu(self.indicator, hash(self.menu))
        self.lib.app_indicator_set_status(self.indicator, 1)

    def close(self):
        self.lib.app_indicator_set_status(self.indicator, 0)
        lib = ctypes.CDLL("libgobject-2.0.so.0")
        lib.g_object_unref(ctypes.c_void_p(self.indicator))


def preferences_window(app):
    win = Gtk.ApplicationWindow(application=app, title="Runa Settings")
    win.set_resizable(False)
    win.set_position(Gtk.WindowPosition.CENTER)
    grid = Gtk.Grid(column_spacing=16, row_spacing=15, margin=20)
    win.add(grid)
    grid.attach(Gtk.Label(label="Resting corner", xalign=0), 0, 0, 1, 1)
    corner = Gtk.ComboBoxText()
    corner.append("top-left", "Top left")
    corner.append("top-right", "Top right")
    corner.append("left", "Bottom left")
    corner.append("right", "Bottom right")
    corner.set_active_id(app.prefs.get("rest_corner", "right"))
    corner.connect("changed", lambda button: app.set_preference("rest_corner", button.get_active_id()))
    grid.attach(corner, 1, 0, 1, 1)
    gaze = Gtk.CheckButton(label="Follow the pointer with her eyes")
    gaze.set_active(app.prefs.get("gaze", True))
    gaze.connect("toggled", lambda button: app.set_preference("gaze", button.get_active()))
    grid.attach(gaze, 0, 1, 2, 1)
    grid.attach(Gtk.Label(label="Lip sync sensitivity", xalign=0), 0, 2, 1, 1)
    gain = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, .5, 3, .05)
    gain.set_size_request(155, -1)
    gain.set_value(app.prefs.get("mouth_gain", 1.55))
    gain.connect("format-value", lambda _, value: f"{value:.0%}")
    gain.connect("value-changed", lambda slider: app.set_preference("mouth_gain", round(slider.get_value(), 2)))
    grid.attach(gain, 1, 2, 1, 1)
    grid.attach(Gtk.Label(label="Character size", xalign=0), 0, 3, 1, 1)
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, .5, 2, .05)
    scale.set_value(app.prefs.get("avatar_scale", 1.0))
    scale.connect("format-value", lambda _, value: f"{value:.0%}")
    scale.connect("value-changed", lambda slider: app.set_preference("avatar_scale", round(slider.get_value(), 2)))
    grid.attach(scale, 1, 3, 1, 1)
    play = Gtk.CheckButton(label="Reach for the pointer")
    play.set_active(app.prefs.get("cursor_play", False))
    play.connect("toggled", lambda button: app.set_preference("cursor_play", button.get_active()))
    grid.attach(play, 0, 4, 2, 1)
    cinema=Gtk.CheckButton(label="Enter movie mode when a video plays")
    cinema.set_active(app.prefs.get("auto_cinema",True))
    cinema.connect("toggled",lambda button:app.set_preference("auto_cinema",button.get_active()))
    grid.attach(cinema,0,5,2,1)
    music=Gtk.CheckButton(label="Sway to music")
    music.set_active(app.prefs.get("auto_music",True))
    music.connect("toggled",lambda button:app.set_preference("auto_music",button.get_active()))
    grid.attach(music,0,6,2,1)
    model = Gtk.Label(xalign=0)
    model.set_line_wrap(True)
    model.set_max_width_chars(38)
    grid.attach(model, 0, 7, 2, 1)
    choose = Gtk.Button(label="Choose VRM 1.0 Model…")
    reset = Gtk.Button(label="Restore default model")
    grid.attach(choose, 0, 8, 1, 1)
    grid.attach(reset, 1, 8, 1, 1)

    def choose_model(_button):
        dialog = Gtk.FileChooserDialog(title="Choose a VRM 1.0 Model",
            transient_for=win, modal=True, action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.ACCEPT)
        formats = Gtk.FileFilter()
        formats.set_name("VRM models (*.vrm)")
        formats.add_custom(Gtk.FileFilterFlags.FILENAME,
            lambda info, _: bool(info.filename and info.filename.lower().endswith(".vrm")), None)
        dialog.add_filter(formats)
        def selected(chooser, response):
            filename = chooser.get_filename() if response == Gtk.ResponseType.ACCEPT else None
            chooser.destroy()
            if filename:
                app.models.begin(filename)
        dialog.connect("response", selected)
        dialog.show()

    def refresh_model():
        models = app.models
        text = f"Current model: {models.name}"
        model.set_text(text + ("\n" + models.note if models.note else ""))
        choose.set_sensitive(app.ready and models.pending is None)
        reset.set_sensitive(app.ready and models.pending is None and bool(models.saved))

    choose.connect("clicked", choose_model)
    reset.connect("clicked", lambda _: app.models.begin())
    win.refresh_model = refresh_model
    refresh_model()
    win.connect("delete-event", lambda w, _: w.hide_on_delete())
    win.show_all()
    return win
