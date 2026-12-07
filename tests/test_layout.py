import unittest

from tarjam import layout
from tarjam.srt import Cue


class WrapTests(unittest.TestCase):
    def test_two_balanced_lines(self):
        text = "في الصباح يمر ضوء الشمس الدافئ على العشب الأخضر في الغابة"
        lines = layout.wrap_lines(text, 42, 2)
        self.assertEqual(len(lines), 2)
        self.assertEqual(" ".join(lines), text)
        for line in lines:
            self.assertLessEqual(len(line), 42)

    def test_keeps_latin_pairs_together(self):
        text = "التطبيق موجود على App Store وفي Google Play كمان"
        lines = layout.wrap_lines(text, 30, 2)
        for line in lines:
            self.assertNotEqual(line.rstrip(), "App")
            self.assertNotEqual(line.lstrip(), "Store")

    def test_short_text_is_left_alone(self):
        self.assertEqual(layout.wrap_lines("مرحبا", 42, 2), ["مرحبا"])

    def test_single_line_mode(self):
        lines = layout.wrap_lines("مرحبا بالعالم", 42, 1)
        self.assertEqual(lines, ["مرحبا بالعالم"])


class TextTests(unittest.TestCase):
    def test_cleans_markup_and_spacing(self):
        self.assertEqual(layout.clean_text("<i>مرحبا</i>   بالعالم"), "مرحبا بالعالم")
        self.assertEqual(layout.clean_text("مرحبا , بالعالم"), "مرحبا, بالعالم")

    def test_arabic_punctuation(self):
        self.assertEqual(layout.apply_arabic_punctuation("مش هينفع, خلاص?"), "مش هينفع، خلاص؟")
        self.assertEqual(layout.apply_arabic_punctuation("App Store, ok?"), "App Store, ok?")

    def test_digits(self):
        self.assertEqual(layout.convert_digits("2026", "arabic"), "٢٠٢٦")
        self.assertEqual(layout.convert_digits("٢٠٢٦", "western"), "2026")
        self.assertEqual(layout.convert_digits("2026", "asis"), "2026")

    def test_detects_arabic(self):
        self.assertTrue(layout.has_arabic("مرحبا"))
        self.assertFalse(layout.has_arabic("hello"))


class ChunkTests(unittest.TestCase):
    def test_splits_on_sentence_boundary(self):
        text = "الجملة الأولى هنا. والجملة الثانية هنا أيضا."
        chunks = layout.split_chunks(text, 25)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 25)
        self.assertEqual(" ".join(chunks), text)


class ReflowTests(unittest.TestCase):
    def _cue(self, text, start=0.0, end=2.0):
        return Cue(1, start, end, [text])

    def test_long_cue_is_split_without_overlap(self):
        text = "هذه جملة طويلة جدا ستحتاج إلى أكثر من سطرين على الشاشة. وهذا جزء ثان منها."
        cues, _ = layout.reflow(
            [self._cue(text, 0.0, 4.0)], layout.LayoutOptions(max_chars=20)
        )
        self.assertGreater(len(cues), 1)
        for position, cue in enumerate(cues):
            self.assertLessEqual(len(cue.lines), 2)
            if position + 1 < len(cues):
                self.assertLessEqual(cue.end, cues[position + 1].start + 1e-6)

    def test_reading_speed_is_respected_when_there_is_room(self):
        cues, _ = layout.reflow(
            [self._cue("مرحبا بالعالم", 0.0, 0.5), Cue(2, 9.0, 10.0, ["انتهى"])],
            layout.LayoutOptions(),
        )
        self.assertGreaterEqual(cues[0].duration, 1.0)

    def test_empty_cues_are_dropped(self):
        cues, _ = layout.reflow([self._cue("   "), self._cue("مرحبا")])
        self.assertEqual(len(cues), 1)

    def test_punctuation_and_digits(self):
        cues, _ = layout.reflow(
            [self._cue("سنة 2026 كانت غريبة, مش كده?")],
            layout.LayoutOptions(digits="arabic"),
        )
        self.assertIn("٢٠٢٦", cues[0].text)
        self.assertIn("،", cues[0].text)
        self.assertIn("؟", cues[0].text)


if __name__ == "__main__":
    unittest.main()
