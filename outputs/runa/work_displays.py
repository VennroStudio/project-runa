"""Click-through miniature search and image screens accompanying Runa's work."""

import base64
from io import BytesIO
import math
import os
import time
from xml.sax.saxutils import escape

import gi
from PIL import Image

gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo


def placements(kinds, avatar_size, origin, area, center=False, anchor=None):
    """Place each panel around a viewport-local terminal/chest on its own monitor."""
    ax, ay, aw, ah = area
    vw, vh = avatar_size
    x, y, w, h = anchor or (vw/2 - vh*.084, vh*.31, vh*.168, vh*.095)
    x, y = x + origin[0], y + origin[1]
    cx, cy = x + w/2, y + h/2
    gap = max(3, round(vh*.012))
    width = max(1, min(aw, max(82, min(186, round(vh*.285)))))
    height = max(1, min(ah, round(width*.656)))
    clamp = lambda value, low, high: round(max(low, min(value, high)))
    top = clamp(max(y, cy - height/2), ay, ay + ah - height)
    if center and len(kinds) == 1:
        return [(clamp(cx-width/2, ax, ax+aw-width), top, width, height, 0)]

    left, right = x-gap-width, x+w+gap
    fits = {-1: left >= ax, 1: right + width <= ax + aw}
    sides = [-1 if kind == 'research' else 1 for kind in kinds]
    free_side = next((s for s in (-1, 1) if fits[s]), 0)
    if free_side:
        sides = [s if fits[s] else free_side for s in sides]
    else:
        # On a very narrow display place the pair below the terminal.
        sides = [0] * len(kinds)
        top = max(top, round(y+h+gap))
    rectangles = []
    for i, side in enumerate(sides):
        n = sides.count(side)
        panel_h = min(height, max(1, (ah-gap*(n-1))//n))
        stack = n*panel_h + (n-1)*gap
        # When both fit on one side, place the first beside the terminal and
        # the second below it. Lift both together if they reach the floor.
        py = clamp(top, ay, ay+ah-stack) + sides[:i].count(side)*(panel_h+gap)
        px = {-1: left, 1: right, 0: cx-width/2}[side]
        rectangles.append((clamp(px, ax, ax+aw-width), py, width, panel_h, side))
    return rectangles


def signed_area(corners):
    return .5 * sum(x*y2 - y*x2 for (x,y), (x2,y2) in zip(corners, corners[1:]+corners[:1]))


def projected_geometry(quad, origin, area):
    if not quad or len(quad) != 4 or abs(signed_area(quad)) < .5:
        return None
    ax, ay, aw, ah = area
    ox, oy = origin
    xs, ys = zip(*quad)
    left = max(ax, ox+math.floor(min(xs)))
    top = max(ay, oy+math.floor(min(ys)))
    right = min(ax+aw, ox+math.ceil(max(xs)))
    bottom = min(ay+ah, oy+math.ceil(max(ys)))
    if right <= left or bottom <= top:
        return None
    # Clip only the native window's bounding box. Keep the four corners in
    # their original plane, including portions outside the monitor workarea.
    corners = tuple((x-(left-ox), y-(top-oy)) for x, y in quad)
    return left, top, right-left, bottom-top, corners


def warp_texture(texture, size, corners):
    """Inverse-map the popup's pixels into the projected unit square."""
    (x0,y0), (x1,y1), (x2,y2), (x3,y3) = corners
    dx1, dy1 = x1-x2, y1-y2
    dx2, dy2 = x3-x2, y3-y2
    sx, sy = x0-x1+x2-x3, y0-y1+y2-y3
    denominator = dx1*dy2 - dx2*dy1
    if abs(denominator) < 1e-8:
        return Image.new('RGBA', size)
    # Forward homography from the unit square to TL, TR, BR, BL.
    g = (sx*dy2 - dx2*sy)/denominator
    h = (dx1*sy - sx*dy1)/denominator
    a, b, c = x1-x0+g*x1, x3-x0+h*x3, x0
    d, e, f = y1-y0+g*y1, y3-y0+h*y3, y0
    normalizer = a*e-b*d
    if abs(normalizer) < 1e-8:
        return Image.new('RGBA', size)
    # Pillow samples using the inverse matrix, with texture units in pixels.
    tw, th = texture.size
    inverse = (tw*(e-f*h), tw*(c*h-b), tw*(b*f-c*e),
               th*(f*g-d), th*(a-c*g), th*(c*d-a*f), d*h-e*g, b*g-a*h)
    matrix = tuple(coefficient/normalizer for coefficient in inverse)
    return texture.transform(size, Image.Transform.PERSPECTIVE, matrix, Image.Resampling.BILINEAR).convert('RGBA')


def label(value, x, baseline, size, fill):
    # Render the user's string as text; tool data must never become SVG markup.
    value = ''.join(c for c in ' '.join(str(value).split())[:160] if c.isprintable())
    layout = Pango.Layout.new(PangoCairo.FontMap.get_default().create_context())
    font = Pango.FontDescription.from_string('sans-serif')
    font.set_absolute_size(round(size * Pango.SCALE))
    layout.set_font_description(font)
    layout.set_text(value, -1)
    width = 183-x
    if layout.get_pixel_size()[0] > width:
        # Pango supplies the UTF-8 byte offset of the first character outside
        # the available width. Reserve room for the visible ellipsis.
        _, index, _ = layout.xy_to_index(round((width-size)*Pango.SCALE), 0)
        value = value.encode('utf-8')[:index].decode('utf-8') + '…'
    return (f'<text x="{x}" y="{baseline}" font-family="sans-serif" font-size="{size}" '
            f'fill="{fill}" clip-path="url(#textArea)">{escape(value)}</text>')


def research_page(detail, age):
    stage = detail.get('stage') or ('results' if detail.get('titles') else 'query')
    selected = detail.get('selected')
    picking = stage == 'open' and selected is not None and age < .96
    article = stage in ('open', 'find') and not picking
    caption = detail.get('domain' if article else 'query') or ''
    if stage == 'query':
        caption = caption[:max(1, round(len(caption) * min(1, age/.85)))]
    parts = ['''<rect x="12" y="10" width="176" height="23" rx="11.5" fill="#19283A" fill-opacity=".72"
               stroke="#A0B4CA" stroke-opacity=".72"/>
               <g fill="none" stroke="#90E9D7" stroke-width="2"><circle cx="23" cy="20" r="4"/>
               <path d="m26 23 4 4"/></g>''', label(caption, 37, 26, 12, '#EFF6FF')]

    def bar(x, y, width, height=2.8, opacity=.84):
        return (f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{height/2}" '
                f'fill="#D9E5F0" opacity="{opacity}"/>')

    if article:
        parts.append('''<g transform="translate(15 44)">
            <rect width="43" height="33" rx="4" fill="#4B6778" fill-opacity=".75" stroke="#B0C7D3"/>
            <circle cx="12" cy="9" r="3" fill="#C5E7DA"/>
            <path d="m3 28 11-11 7 6 8-12 11 15" fill="none" stroke="#BDE8DF" stroke-width="2.2"/>
            </g>''')
        for idx, width in enumerate((99, 79, 105, 68)):
            parts.append(bar(68, 45+9*idx, width, 3.8 if idx == 0 else 2.8))
        parts.extend([bar(16, 86, 149), bar(16, 96, 116)])
        if stage == 'find':
            progress = min(1, max(0, age / 1.65))
            x = 81 + 52 * math.sin(progress * math.pi) + 22 * progress
            y = 52 + 39 * progress
            if detail.get('matched') and progress > .65:
                parts.append(f'<rect x="16" y="80" width="{(progress-.65)/.35*115:.1f}" height="12" rx="4" fill="#85E7C8" opacity=".58"/>')
            parts.append(f'<g transform="translate({x:.1f} {y:.1f})" stroke="#A7FFEA" stroke-width="2.7">'
                         '<circle r="8" fill="#23374A" fill-opacity=".65"/><path d="m6 6 6 6" stroke-linecap="round"/></g>')
    elif stage == 'query':
        for i in range(3):
            pulse = .5+.35*math.cos(4*age-i)
            parts.append(f'<circle cx="{21+i*9}" cy="51" r="2" fill="#9FEBD9" opacity="{pulse:.2f}"/>')
    else:
        rows = detail.get('rows', []) or [{'domain': t} for t in detail.get('titles', [])]
        for i, row in enumerate(rows[:3]):
            y = 39 + 23*i
            opacity = 1 if picking else max(0, min(1, (age-i*.12)/.22))
            parts.append(f'<g opacity="{opacity:.2f}">')
            if picking and i == selected:
                parts.append(f'<rect x="10" y="{y-1}" width="177" height="21" rx="5" '
                             f'fill="#90E9D7" opacity="{.30 if age > .48 else .12}"/>')
            parts.append(f'<circle cx="18" cy="{y+7}" r="2.4" fill="#90E9D7"/>')
            parts.append(label(row['domain'], 26, y+11, 12, '#EFF6FF'))
            parts.extend([bar(26, y+16, (106, 82, 91)[i], 2.2, .70), '</g>'])
        if picking:
            t = min(1, age/.48)
            t *= 2-t
            x, y = 175-40*t, 99+(45+23*selected-99)*t
            parts.append(f'<g transform="translate({x:.1f} {y:.1f})"><path d="m0 0 2 14 4-4 4 6 3-2-4-6 6-1z" fill="#EAFFF8" stroke="#223949" stroke-width="1.5" stroke-linejoin="round"/></g>')
    return ''.join(parts)


def image_page(kind, thumbnail, age):
    if thumbnail:
        return (f'<image x="2" y="2" width="196" height="111" preserveAspectRatio="xMidYMid slice" '
                f'clip-path="url(#imageArea)" xlink:href="data:image/png;base64,{thumbnail}"/>')
    if kind == 'paint':
        # Neighbouring clusters brighten in sequence across the glass.
        phase = math.tau * (age % 3) / 3
        dots = []
        for row in range(9):
            for col in range(16):
                pulse = max(0, .66*math.cos(phase-col*.41-row*.32)
                            + .34*math.cos(phase+row*.88-col*.20))
                if pulse > .03:
                    dots.append(f'<circle cx="{9+12*col+(row%2)*3}" cy="{9+12*row}" '
                                f'r="{1.15+1.9*pulse:.2f}" opacity="{.20+.80*pulse:.2f}"/>')
        return '<g clip-path="url(#imageArea)" fill="#E8EDFF">' + ''.join(dots) + '</g>'
    return ''


def render_screen(width, height, side, kind, detail, thumbnail=None, age=0):
    # Rasterise only on a content/size change. Moving a popup reuses the same
    # Gtk.Image, and SVG text uses librsvg's font fallback for original queries.
    viewbox, transform = '0 0 200 117', 'translate(0 0)'
    if side is not None:
        viewbox = '0 0 210 138'
        transform = f'translate(5 12) matrix(1,{-side*.083},{side*.028},1,{-side*1.6},{side*8.3})'
    page = research_page(detail, age) if kind == 'research' else image_page(kind, thumbnail, age)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
      width="{width}" height="{height}" viewBox="{viewbox}">
      <defs><clipPath id="textArea"><rect width="182" height="111"/></clipPath>
        <clipPath id="imageArea"><rect x="2" y="2" width="196" height="111" rx="9"/></clipPath>
        <linearGradient id="glass" gradientUnits="userSpaceOnUse" x1="0" y1="0"
          x2="70" y2="115">
          <stop stop-color="#3F495B" stop-opacity=".46"/>
          <stop offset=".52" stop-color="#1C2536" stop-opacity=".34"/>
          <stop offset="1" stop-color="#0E1625" stop-opacity=".42"/>
        </linearGradient></defs>
      <g transform="{transform}">
        <rect x="1" y="1" width="198" height="113" rx="10" fill="url(#glass)"
          stroke="#BACFEC" stroke-opacity=".68"/>
        <g opacity=".91">{page}</g>
      </g></svg>'''
    loader = GdkPixbuf.PixbufLoader.new_with_type('svg')
    loader.write(svg.encode('utf-8'))
    loader.close()
    return loader.get_pixbuf()


def face_texture(kind, detail, thumbnail=None, age=0):
    artwork = render_screen(300, 176, None, kind, detail, thumbnail, age)
    return Image.frombytes('RGBA', (300, 176), artwork.get_pixels(),
                           'raw', 'RGBA', artwork.get_rowstride()).convert('RGBa')


def png_url(texture):
    data = BytesIO()
    texture.convert('RGBA').save(data, format='PNG', compress_level=1)
    return 'data:image/png;base64,' + base64.b64encode(data.getvalue()).decode('ascii')


def viewport_overlap(geometry, viewport):
    if geometry is None or viewport is None:
        return None
    x, y, w, h = geometry[:4]
    vx, vy, vw, vh = viewport
    clipped = max(0, vx-x), max(0, vy-y), min(w, vx+vw-x), min(h, vy+vh-y)
    return clipped if clipped[2] > clipped[0] and clipped[3] > clipped[1] else None


class _Screen:
    def __init__(self, parent, ignore_pointer, key, set_texture):
        self.key = key
        self.set_texture = set_texture
        self.bay = self.sent_bay = self.hole = None
        self.popup = Gtk.Window(type=Gtk.WindowType.POPUP)
        self.popup.set_transient_for(parent)
        self.popup.set_accept_focus(False)
        self.popup.set_focus_on_map(False)
        self.popup.set_app_paintable(True)
        self.popup.set_skip_taskbar_hint(True)
        self.popup.set_skip_pager_hint(True)
        visual = parent.get_screen().get_rgba_visual()
        if visual:
            self.popup.set_visual(visual)
        self.popup.connect('realize', ignore_pointer)
        self.popup.connect_after('map', ignore_pointer)
        self.image = Gtk.Image()
        self.popup.add(self.image)
        self.card = None
        self.texture = None
        self.geometry = None
        self.path = None
        self.thumbnail = None
        self.pending = None
        self.timer = 0
        self.started = 0

    def _refresh(self, content_changed=True):
        if content_changed:
            self.texture = None
        if not self.card:
            return
        age = time.monotonic()-self.started
        # Both faces use the same physical UVs: legible from Runa's seat,
        # naturally mirrored through the glass from the opposite side.
        if self.texture is None:
            self.texture = face_texture(*self.card, self.thumbnail, age)
        if self.set_texture and (self.bay != self.sent_bay or (self.bay and content_changed)):
            if self.bay:
                url = png_url(self.texture)
                self.set_texture(self.key, self.bay, url, url)
            else:
                self.set_texture(self.key, None, None, None)
            self.sent_bay = self.bay
        if not self.geometry:
            return
        width, height, face = self.geometry[2:]
        if self.hole == (0, 0, width, height):
            return
        if not isinstance(face, tuple):
            pixbuf = render_screen(width, height, face, *self.card, self.thumbnail, age)
        else:
            warped = warp_texture(self.texture, (width, height), face)
            if self.hole:
                # WebGL renders this portion in its depth buffer with the avatar.
                warped.paste((0, 0, 0, 0), self.hole)
            data = GLib.Bytes.new(warped.tobytes())
            pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(data, GdkPixbuf.Colorspace.RGB, True, 8,
                                                    width, height, 4*width)
        self.image.set_from_pixbuf(pixbuf)

    def _clear_thumbnail(self):
        if self.pending:
            self.pending.cancel()
        self.pending = self.path = self.thumbnail = None

    def _load_thumbnail(self, path):
        self._clear_thumbnail()
        if not path or not os.path.isabs(path):
            return
        self.path = path
        pending = self.pending = Gio.Cancellable()

        def decoded(_source, result, stream):
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_stream_finish(result)
                if self.pending is pending and pixbuf:
                    pixbuf = pixbuf.apply_embedded_orientation()
                    _, data = pixbuf.save_to_bufferv('png', ['compression'], ['1'])
                    self.thumbnail = base64.b64encode(data).decode('ascii')
                    self._refresh()
                    self._place_popup(None)
            except GLib.Error:
                pass
            finally:
                stream.close_async(GLib.PRIORITY_LOW, None, None, None)
                if self.pending is pending:
                    self.pending = None

        def opened(source, result):
            try:
                stream = source.read_finish(result)
            except GLib.Error:
                if self.pending is pending:
                    self.pending = None
                return
            GdkPixbuf.Pixbuf.new_from_stream_at_scale_async(stream, 360, 240, True, pending, decoded, stream)

        def checked(source, result):
            try:
                info = source.query_info_finish(result)
                if self.pending is pending and info.get_file_type() == Gio.FileType.REGULAR:
                    source.read_async(GLib.PRIORITY_LOW, pending, opened)
                    return
            except GLib.Error:
                pass
            if self.pending is pending:
                self.pending = None

        Gio.File.new_for_path(path).query_info_async('standard::type', Gio.FileQueryInfoFlags.NONE,
                                                     GLib.PRIORITY_LOW, pending, checked)

    def _animation_active(self):
        if not self.card or not self.geometry:
            return False
        kind, detail = self.card
        if kind == 'research':
            duration = {'query': float('inf'), 'results': .7, 'open': 1.15, 'find': 1.8}
            return time.monotonic() - self.started < duration.get(detail.get('stage', 'query'), 0)
        return kind == 'paint' and not self.thumbnail

    def _animate(self):
        if self.card and self.geometry:
            self._refresh()
        if not self._animation_active():
            self.timer = 0
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def show(self, card, geometry, bay=None, viewport=None):
        previous = self.geometry
        hole = viewport_overlap(geometry, viewport) if self.set_texture and bay else None
        placement_changed = previous is None or geometry is None or previous[2:] != geometry[2:]
        changed = card != self.card
        refresh = changed or placement_changed or hole != self.hole or bay != self.bay
        self.geometry, self.hole, self.bay = geometry, hole, bay
        kind, detail = card
        if changed:
            if not self.card or self.card[0] != kind or kind == 'research':
                self.started = time.monotonic()
            self.card = card
            path = detail.get('path') if kind != 'research' else None
            if path != self.path:
                self._load_thumbnail(path)
        animate = self._animation_active()
        if animate and not self.timer:
            self.timer = GLib.timeout_add(125, self._animate)
        elif not animate and self.timer and (changed or not geometry or kind != 'research'):
            GLib.source_remove(self.timer)
            self.timer = 0
        # An inspection can arrive before its resolved path. Never upload a
        # blank glass rectangle while GIO is reading the file or if it fails.
        if kind == 'inspect_image' and not self.thumbnail:
            if self.sent_bay:
                self.set_texture(self.key, None, None, None)
                self.sent_bay = None
            self.popup.hide()
            self.image.clear()
            self.texture = None
            return
        if refresh:
            self._refresh(changed)
        self._place_popup(previous)

    def _place_popup(self, previous):
        geometry, hole = self.geometry, self.hole
        if geometry is None or hole == (0, 0, *geometry[2:4]):
            # Keep source textures through an edge-on turn or a fully in-viewport frame.
            if self.popup.get_visible():
                self.popup.hide()
                self.image.clear()
            return
        if not previous or geometry[:2] != previous[:2] or not self.popup.get_visible():
            self.popup.move(*geometry[:2])
        if not previous or geometry[2:4] != previous[2:4] or not self.popup.get_visible():
            self.popup.resize(*geometry[2:4])
        if not self.popup.get_visible():
            self.popup.show_all()

    def hide(self):
        if self.card is not None:
            if self.sent_bay:
                self.set_texture(self.key, None, None, None)
            self.bay = self.sent_bay = self.hole = self.geometry = None
            self.card = self.texture = None
            self._clear_thumbnail()
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = 0
            self.popup.hide()
            self.image.clear()


class WorkDisplays:
    def __init__(self, parent, ignore_pointer, set_texture=None):
        self.parent = parent
        self.screens = {key: _Screen(parent, ignore_pointer, key, set_texture) for key in ('search', 'image')}
        self.configured = parent.connect('configure-event', self._follow)
        self.last = self.position = None

    def _follow(self, *_):
        if self.last:
            self.draw(*self.last)
        return False

    def draw(self, cards, avatar_size, center=False, anchor=None, quads=None):
        if not cards:
            self.hide()
            return
        cards = tuple(cards)
        if anchor:
            anchor = tuple(round(v) for v in anchor)
            old = self.last[3] if self.last else None
            if old and all(abs(a-b) <= 2 for a, b in zip(anchor, old)):
                anchor = old
        data = (cards, avatar_size, center, anchor, quads)
        origin = tuple(self.parent.get_position())
        viewport = (*origin, *self.parent.get_size())
        if data == self.last and viewport == self.position:
            return
        self.last, self.position = data, viewport
        vw, vh = avatar_size
        x, y, w, h = anchor or (0, 0, vw, vh)
        monitor = self.parent.get_display().get_monitor_at_point(round(origin[0]+x+w/2), round(origin[1]+y+h/2))
        a = monitor.get_workarea()
        area = (a.x, a.y, a.width, a.height)
        kinds = [kind for kind, _ in cards]
        if quads is None:
            bays = [None] * len(cards)
            frames = placements(kinds, avatar_size, origin, area, center, anchor)
        else:
            bays = ['research' if kind == 'research' else 'image' for kind in kinds]
            if center and len(kinds) == 1:
                bays = ['center']
            frames = [projected_geometry(quads.get(bay), origin, area) for bay in bays]
        visible = set()
        for card, geometry, bay in zip(cards, frames, bays):
            key = 'search' if card[0] == 'research' else 'image'
            visible.add(key)
            # Match the fading WebGL portion when a card crosses the viewport.
            self.screens[key].popup.set_opacity((quads or {}).get('opacity', 1.0))
            self.screens[key].show(card, geometry, bay, viewport)
        for key in self.screens.keys() - visible:
            self.screens[key].hide()

    def hide(self):
        self.last = self.position = None
        for screen in self.screens.values():
            screen.hide()

    def close(self):
        self.parent.disconnect(self.configured)
        self.hide()
        for screen in self.screens.values():
            screen.popup.destroy()
