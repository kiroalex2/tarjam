import unittest

from tarjam import ass
from tarjam.srt import Cue


class ColourTests(unittest.TestCase):
    def test_named_colours(self):
        self.assertEqual(ass.parse_color("white"), (255, 255, 255))
        self.assertEqual(ass.parse_color("black"), (0, 0, 0))

    def test_hex_colours(self):
        self.assertEqual(ass.parse_color("#ff0000"), (255, 0, 0))
        self.assertEqual(ass.parse_color("00ff00"), (0, 255, 0))

    def test_bad_colour(self):
        with self.assertRaises(ValueError):
            ass.parse_color("not a colour")

    def test_ass_order_is_bgr(self):
        self.assertEqual(ass.ass_color("#ff0000"), "&H000000FF")
        self.assertEqual(ass.ass_color("white"), "&H00FFFFFF")


class ScriptTests(unittest.TestCase):
    def test_header_and_events(self):
        cues = [Cue(1, 0.0, 2.5, ["سطر أول", "سطر ثاني"])]
        style = ass.Style(font="Almarai", size=46, outline=3.8, shadow=2.0, margin_v=36)
        script = ass.build(cues, 1280, 720, style)
        self.assertIn("PlayResX: 1280", script)
        self.assertIn("PlayResY: 720", script)
        self.assertIn("WrapStyle: 2", script)
        self.assertIn("Style: Arabic,Almarai,46,", script)
        self.assertIn("Dialogue: 0,0:00:00.00,0:00:02.50,Arabic,,0,0,0,,", script)
        self.assertIn("سطر أول\\Nسطر ثاني", script)

    def test_blur_is_only_emitted_when_asked(self):
        cues = [Cue(1, 0.0, 1.0, ["مرحبا"])]
        plain = ass.build(cues, 640, 360, ass.Style(size=30))
        soft = ass.build(cues, 640, 360, ass.Style(size=30, blur=1.5))
        self.assertNotIn("\\blur", plain)
        self.assertIn("{\\blur1.5}", soft)


if __name__ == "__main__":
    unittest.main()
