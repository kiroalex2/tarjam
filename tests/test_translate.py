import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from tarjam import translate
from tarjam.srt import Cue


class _Handler(BaseHTTPRequestHandler):
    requests = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        texts = json.loads(body["messages"][-1]["content"])
        _Handler.requests.append(texts)
        answer = json.dumps(["AR:" + text for text in texts], ensure_ascii=False)
        payload = json.dumps({"choices": [{"message": {"content": answer}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class OpenAITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = "http://127.0.0.1:%d/v1" % cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        _Handler.requests = []

    def provider(self, **kwargs):
        options = dict(
            api_key="test",
            base_url=self.base_url,
            model="test-model",
            source="en",
            target="ar",
        )
        options.update(kwargs)
        return translate.OpenAIProvider(**options)

    def test_translates_in_order(self):
        result = self.provider().translate(["one", "two", "three"])
        self.assertEqual(result, ["AR:one", "AR:two", "AR:three"])

    def test_batches_by_item_count(self):
        texts = ["a", "b", "c", "d", "e"]
        result = self.provider(batch_items=2).translate(texts)
        self.assertEqual(result, ["AR:" + text for text in texts])
        self.assertEqual(len(_Handler.requests), 3)

    def test_glossary_reaches_the_prompt(self):
        provider = self.provider(glossary={"grace": "النعمة"})
        provider.translate(["grace"])
        self.assertIn("النعمة", provider._system_prompt())

    def test_wrong_item_count_is_an_error(self):
        class Broken(_Handler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                self.rfile.read(length)
                payload = json.dumps(
                    {"choices": [{"message": {"content": '["only one"]'}}]}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        server = HTTPServer(("127.0.0.1", 0), Broken)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            provider = translate.OpenAIProvider(
                api_key="test",
                base_url="http://127.0.0.1:%d/v1" % server.server_address[1],
                model="test-model",
            )
            with self.assertRaises(translate.TranslationError):
                provider.translate(["a", "b"])
        finally:
            server.shutdown()
            server.server_close()


class CueTests(unittest.TestCase):
    def test_timings_are_preserved(self):
        cues = [Cue(1, 1.5, 3.0, ["hello"]), Cue(2, 4.0, 6.25, ["bye"])]

        class Echo:
            def translate(self, texts):
                return ["مرحبا" if text == "hello" else "وداعا" for text in texts]

        result = translate.translate_cues(cues, Echo())
        self.assertEqual([(c.start, c.end) for c in result], [(1.5, 3.0), (4.0, 6.25)])
        self.assertEqual([c.text for c in result], ["مرحبا", "وداعا"])

    def test_glossary_is_applied(self):
        cues = [Cue(1, 0.0, 1.0, ["Big Buck Bunny"])]

        class Echo:
            def translate(self, texts):
                return ["بيغ باك باني" for _ in texts]

        result = translate.translate_cues(cues, Echo(), {"بيغ باك باني": "Big Buck Bunny"})
        self.assertEqual(result[0].text, "Big Buck Bunny")


class GlossaryProtectionTests(unittest.TestCase):
    def test_terms_survive_a_machine_pass(self):
        cues = [Cue(1, 0.0, 1.0, ["Big Buck Bunny is here"])]

        class Machine:
            protect_glossary = True

            def translate(self, texts):
                return ["ترجمة " + text for text in texts]

        result = translate.translate_cues(
            cues, Machine(), {"Big Buck Bunny": "Big Buck Bunny"}
        )
        self.assertIn("Big Buck Bunny", result[0].text)
        self.assertNotIn("QZX", result[0].text)

    def test_providers_without_protection_keep_the_source_text(self):
        cues = [Cue(1, 0.0, 1.0, ["grace is here"])]

        class Model:
            def translate(self, texts):
                return list(texts)

        result = translate.translate_cues(cues, Model(), {"grace": "النعمة"})
        self.assertEqual(result[0].text, "النعمة is here")


class GlossaryFileTests(unittest.TestCase):
    def test_reads_term_pairs(self):
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as handle:
            handle.write("# comment\nBig Buck Bunny = Big Buck Bunny\ngrace = النعمة\n")
            path = handle.name
        glossary = translate.load_glossary(path)
        self.assertEqual(glossary["grace"], "النعمة")
        self.assertEqual(len(glossary), 2)

    def test_missing_file_is_empty(self):
        self.assertEqual(translate.load_glossary(None), {})


class ProviderFactoryTests(unittest.TestCase):
    def test_missing_key_is_reported(self):
        with self.assertRaises(translate.TranslationError):
            translate.make_provider("openai", api_key=None)

    def test_unknown_provider(self):
        with self.assertRaises(translate.TranslationError):
            translate.make_provider("nope")

    def test_mymemory_needs_no_key(self):
        provider = translate.make_provider("mymemory")
        self.assertEqual(provider.name, "mymemory")


if __name__ == "__main__":
    unittest.main()
