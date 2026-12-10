import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from work_displays import placements


class DisplayPlacement(unittest.TestCase):
    area = (1080, 525, 1920, 1080)
    anchor = (154, 145, 78, 45)

    def layout(self, pos=(1850, 800), kinds=('research', 'inspect_image'), area=None, center=False):
        return placements(kinds, (386, 520), pos, area or self.area, center, self.anchor)

    def test_sides_face_inward_and_leave_projected_terminal_clear(self):
        l, r = self.layout()
        self.assertLessEqual(l[0] + l[2], 1850 + self.anchor[0])
        self.assertGreaterEqual(r[0], 1850 + self.anchor[0] + self.anchor[2])
        self.assertEqual((l[4], r[4]), (-1, 1))
        self.assertEqual(self.layout(kinds=('paint',))[0], r)

    def test_stack_on_free_side_at_right_monitor_boundary(self):
        l, r = self.layout(pos=(930, 800))
        self.assertGreaterEqual(l[0], 1080)
        self.assertEqual(l[0], r[0])
        self.assertLessEqual(l[1] + l[3], r[1])
        self.assertEqual((l[4], r[4]), (1, 1))

    def test_single_center_below_face(self):
        (c,) = self.layout(kinds=('research',), center=True)
        self.assertEqual(c[4], 0)
        self.assertAlmostEqual(c[0] + c[2]/2, 1850 + self.anchor[0] + self.anchor[2]/2, delta=1)
        self.assertGreaterEqual(c[1], 800 + self.anchor[1])

    def test_single_image_uses_center_until_code_occupies_it(self):
        for kind in ('paint', 'inspect_image'):
            self.assertEqual(self.layout(kinds=(kind,), center=True)[0][-1], 0)
            self.assertEqual(self.layout(kinds=(kind,), center=False)[0][-1], 1)

    def test_narrow_display_leaves_terminal_clear(self):
        area = (1080, 525, 220, 520)
        for x, y, w, h, _ in self.layout(pos=(1000, 525), area=area):
            self.assertGreaterEqual(x, area[0])
            self.assertLessEqual(x + w, area[0] + area[2])
            self.assertGreaterEqual(y, 525 + self.anchor[1] + self.anchor[3])
            self.assertLessEqual(y + h, area[1] + area[3])

    def test_two_standalone_cards_share_the_sides(self):
        self.assertEqual(self.layout(center=True), self.layout())

    def test_visible_paint_keeps_evolving_and_unknown_images_stay_still(self):
        from work_displays import render_screen

        def pixels(kind, age):
            return render_screen(150, 98, 1, kind, {}, age=age).get_pixels()

        self.assertNotEqual(pixels('paint', 60), pixels('paint', 67))
        self.assertEqual(pixels('inspect_image', 60), pixels('inspect_image', 67))

    def test_viewed_photo_fills_same_glass_as_generated_image(self):
        import base64
        from io import BytesIO
        from PIL import Image
        from work_displays import face_texture
        for size in [(48, 96), (182, 96), (240, 50)]:
            with self.subTest(size=size):
                source = Image.new("RGB", size, (203, 54, 41))
                encoded = BytesIO()
                source.save(encoded, format="PNG")
                thumb = base64.b64encode(encoded.getvalue()).decode()
                viewed = face_texture("inspect_image", {}, thumb).convert("RGBA")
                self.assertEqual(viewed.tobytes(), face_texture("paint", {}, thumb).convert("RGBA").tobytes())
                for xy in [(7, 85), (292, 85), (150, 7), (150, 164), (246, 40)]:
                    self.assertGreater(viewed.getpixel(xy)[0], 185)
                self.assertEqual(viewed.getpixel((0, 0))[3], 0)

    def test_literal_search_content_renders_even_with_markup_and_control_characters(self):
        from work_displays import render_screen
        detail = {'query': '<&\x00' + 'Поиск ' * 25, 'titles': ['A & B', '<path>']}
        p = render_screen(150, 98, -1, 'research', detail)
        self.assertEqual((p.get_width(), p.get_height()), (150, 98))


class ProjectedDisplay(unittest.TestCase):
    def test_inspection_uploads_only_after_file_decode(self):
        from unittest.mock import Mock
        from work_displays import _Screen, GLib
        from pathlib import Path
        import time
        screen = _Screen.__new__(_Screen)
        screen.popup, screen.image, screen.set_texture = Mock(), Mock(), Mock()
        screen.key = 'image'
        screen.bay = screen.sent_bay = screen.hole = screen.geometry = None
        screen.card = screen.texture = screen.path = screen.pending = screen.thumbnail = None
        screen.timer = screen.started = 0
        face = ((0,0),(50,0),(50,30),(0,30))
        args = ((100,15,50,30,face), 'image', (0,0,500,500))
        screen.show(('inspect_image', {}), *args)
        screen.set_texture.assert_not_called()
        import tempfile
        from PIL import Image
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        source = Path(folder.name)/'preview.png'
        Image.new('RGB', (48, 32), 'navy').save(source)
        screen.show(('inspect_image', {'path': str(source)}), *args)
        screen.set_texture.assert_not_called()
        until = time.monotonic()+2
        while screen.pending and time.monotonic()<until:
            GLib.MainContext.default().iteration(False)
            time.sleep(.003)
        self.assertTrue(screen.thumbnail)
        self.assertEqual(screen.set_texture.call_count, 1)
        self.assertEqual(screen.set_texture.call_args.args[:2], ('image','image'))
        screen.hide()

    def test_clipping_preserves_the_physical_corners(self):
        from work_displays import projected_geometry
        q = ((-20, 0), (80, 10), (77, 65), (-17, 74))
        area = (1080, 525, 1920, 1080)
        rectangle = projected_geometry(q, (1085, 550), area)
        self.assertEqual(rectangle[:4], (1080, 550, 85, 74))
        x, y = rectangle[:2]
        self.assertEqual([(px+x, py+y) for px, py in rectangle[4]],
                         [(px+1085, py+550) for px, py in q])

    def test_edge_on_and_offscreen_do_not_get_replaced_by_a_flat_card(self):
        from work_displays import projected_geometry
        self.assertIsNone(projected_geometry(((12,0),(12,0),(12,40),(12,40)), (0,0), (0,0,500,500)))
        self.assertIsNone(projected_geometry(((0,0),(40,0),(40,40),(0,40)), (-90,0), (0,0,500,500)))

    def test_oblique_front_maps_texture_corners_and_leaves_outside_clear(self):
        from PIL import Image, ImageDraw
        from work_displays import warp_texture
        img = Image.new('RGBA', (80, 60), 'red')
        d = ImageDraw.Draw(img)
        d.rectangle((40, 0, 79, 29), fill='blue')
        d.rectangle((0, 30, 39, 59), fill='yellow')
        d.rectangle((40, 30, 79, 59), fill='green')
        q = ((18, 12), (91, 28), (85, 68), (7, 86))
        warped = warp_texture(img, (100, 92), q)
        self.assertEqual([warped.getpixel(point) for point in [(22,18), (85,30), (81,65), (12,78), (0,0), (90,80)]],
                         [(255,0,0,255), (0,0,255,255), (0,128,0,255), (255,255,0,255), (0,0,0,0), (0,0,0,0)])

    def test_work_glass_reads_from_runas_side_and_mirrors_on_reverse(self):
        from PIL import ImageOps, ImageChops
        from work_displays import face_texture, warp_texture
        source = face_texture("research", {"query": "Moon"}, age=1)
        front = ((0,0),(140,0),(140,82),(0,82))
        back = (front[1],front[0],front[3],front[2])
        rear = warp_texture(source, (140,82), back)
        expected = ImageOps.mirror(warp_texture(source, (140,82), front))
        self.assertLessEqual(max(x[1] for x in ImageChops.difference(rear,expected).getextrema()), 4)
        self.assertTrue(80 <= rear.getpixel((70,50))[3] <= 125)

    def test_native_part_ends_exactly_at_viewport_and_texture_only_changes_with_content(self):
        from unittest.mock import Mock
        from work_displays import _Screen

        uploads = Mock()
        screen = _Screen.__new__(_Screen)
        screen.popup = Mock()
        screen.popup.get_visible.return_value = True
        screen.image = Mock()
        screen.key, screen.set_texture = 'search', uploads
        screen.bay = screen.sent_bay = screen.hole = screen.geometry = None
        screen.card = screen.texture = screen.path = screen.pending = screen.thumbnail = None
        screen.timer = screen.started = 0
        card = ('research', {'query':'Призма'})
        viewport = (120, 0, 100, 100)
        face = ((0,0),(50,0),(50,30),(0,30))
        screen.show(card, (100,15,50,30,face), 'research', viewport)
        first = screen.image.set_from_pixbuf.call_args.args[0]
        row = first.get_pixels()[15*first.get_rowstride():]
        self.assertTrue(70 <= row[19*4+3] <= 160)  # transparent glass right up to the seam
        self.assertEqual(row[20*4+3], 0)
        self.assertEqual(uploads.call_count, 1)
        self.assertEqual(uploads.call_args.args[2], uploads.call_args.args[3])
        self.assertEqual(uploads.call_args.args[:2], ('search','research'))
        self.assertTrue(all(url.startswith('data:image/png;base64,') for url in uploads.call_args.args[2:]))
        screen.show(card, (108,15,50,30,face), 'research', viewport)
        self.assertEqual(uploads.call_count, 1)
        screen.show(card, (130,15,50,30,face), 'center', viewport)
        self.assertEqual(uploads.call_args.args[:2], ('search','center'))
        self.assertTrue(screen.popup.hide.called)
        screen.hide()
        screen.hide()
        self.assertEqual(uploads.call_count, 3)
        uploads.assert_called_with('search',None,None,None)
