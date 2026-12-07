import unittest

from tarjam import srt


SIMPLE = """1
00:00:01,000 --> 00:00:03,500
مرحبا بالعالم

2
00:00:04,000 --> 00:00:06,000
سطر أول
سطر ثاني
"""


class ParseTests(unittest.TestCase):
    def test_reads_cues_and_lines(self):
        cues = srt.parse(SIMPLE)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0].start, 1.0)
        self.assertEqual(cues[0].end, 3.5)
        self.assertEqual(cues[0].lines, ["مرحبا بالعالم"])
        self.assertEqual(cues[1].lines, ["سطر أول", "سطر ثاني"])

    def test_tolerates_bom_crlf_and_dot_decimals(self):
        raw = "\ufeff1\r\n00:00:01.250 --> 00:00:02.750\r\nمرحبا\r\n"
        cues = srt.parse(raw)
        self.assertEqual(len(cues), 1)
        self.assertAlmostEqual(cues[0].start, 1.25)
        self.assertAlmostEqual(cues[0].end, 2.75)

    def test_tolerates_missing_sequence_number(self):
        raw = "00:00:01,000 --> 00:00:02,000\nمرحبا\n"
        cues = srt.parse(raw)
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0].lines, ["مرحبا"])

    def test_ignores_junk_blocks(self):
        raw = "not a cue\n\n1\n00:00:01,000 --> 00:00:02,000\nمرحبا\n"
        cues = srt.parse(raw)
        self.assertEqual(len(cues), 1)

    def test_fixes_backwards_timing(self):
        raw = "1\n00:00:05,000 --> 00:00:04,000\nمرحبا\n"
        cues = srt.parse(raw)
        self.assertGreater(cues[0].end, cues[0].start)


class WriteTests(unittest.TestCase):
    def test_roundtrip(self):
        cues = srt.parse(SIMPLE)
        again = srt.parse(srt.dumps(cues))
        self.assertEqual(len(again), len(cues))
        self.assertEqual([cue.lines for cue in again], [cue.lines for cue in cues])
        self.assertAlmostEqual(again[0].start, cues[0].start, places=3)

    def test_timestamp_format(self):
        self.assertEqual(srt.format_timestamp(0), "00:00:00,000")
        self.assertEqual(srt.format_timestamp(3661.5), "01:01:01,500")
        self.assertEqual(srt.format_timestamp(-3), "00:00:00,000")


if __name__ == "__main__":
    unittest.main()
