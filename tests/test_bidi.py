import unittest

from tarjam import bidi


class ClassTests(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(bidi.char_class("م"), "R")
        self.assertEqual(bidi.char_class("W"), "L")
        self.assertEqual(bidi.char_class("7"), "L")
        self.assertEqual(bidi.char_class(" "), "N")


class VisualOrderTests(unittest.TestCase):
    def test_latin_at_the_end_moves_to_the_left(self):
        self.assertEqual(
            bidi.to_visual("التطبيق موجود على App Store"),
            "App Store التطبيق موجود على",
        )

    def test_latin_at_the_start_moves_to_the_right(self):
        self.assertEqual(
            bidi.to_visual("WhatsApp بقى أهم من الكلام"),
            "بقى أهم من الكلام WhatsApp",
        )

    def test_latin_in_the_middle(self):
        self.assertEqual(
            bidi.to_visual("بقى WhatsApp أهم من الكلام"),
            "أهم من الكلام WhatsApp بقى",
        )

    def test_latin_pair_stays_together(self):
        self.assertEqual(
            bidi.to_visual("App Store فيه التطبيق"), "فيه التطبيق App Store"
        )

    def test_numbers_are_moved_with_their_run(self):
        self.assertEqual(
            bidi.to_visual("2026 هي السنة اللي اتغيرت"),
            "هي السنة اللي اتغيرت 2026",
        )

    def test_pure_arabic_is_untouched(self):
        text = "مش هينفع، خلاص!"
        self.assertEqual(bidi.to_visual(text), text)

    def test_pure_latin_is_untouched(self):
        self.assertEqual(bidi.to_visual("Hello world"), "Hello world")

    def test_trailing_period_goes_to_the_far_left(self):
        self.assertEqual(
            bidi.to_visual("قال لي مرحبا WhatsApp."), ".WhatsApp قال لي مرحبا"
        )


if __name__ == "__main__":
    unittest.main()
