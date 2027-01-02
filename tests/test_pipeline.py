"""Run with: python -m unittest discover tests. Uses local stand-ins for Gemini, Wikipedia and YouTube; nothing leaves the machine."""
import copy
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

os.environ["CURI_BACKOFF"] = "0.001"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline import audio, board, compose, db, llm, main, research, util, validate, writer, youtube  # noqa: E402

DEMO = json.loads((util.ROOT / "boards/demo_heart.json").read_text())
V = validate.vocabulary()


class Server:
    """Answers with a scripted list of (status, headers, body) and records requests."""

    def __init__(self, fn):
        seen = self.seen = []

        class H(BaseHTTPRequestHandler):
            def go(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                seen.append((self.command, self.path, dict(self.headers), body))
                st, hd, b = fn(len(seen), self.command, self.path, dict(self.headers), body)
                b = b if isinstance(b, bytes) else json.dumps(b).encode()
                self.send_response(st)
                for k, v in hd.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            do_GET = do_POST = do_PUT = go

            def log_message(self, *a):
                pass

        self.s = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.s.server_port}"
        threading.Thread(target=self.s.serve_forever, daemon=True).start()

    def close(self):
        self.s.shutdown()
        self.s.server_close()


class Boards(unittest.TestCase):
    words = [{"w": "Then,", "t0": .1, "t1": .3}, {"w": "it", "t0": .4, "t1": .5}, {"w": "stops.", "t0": .6, "t1": .9}, {"w": "it", "t0": 1.0, "t1": 1.1}]

    def test_anchors(self):
        w = lambda v: board.when(v, self.words, 2.0)
        self.assertEqual(w("@stops"), .6)
        self.assertAlmostEqual(w("@stops+0.2"), .8)
        self.assertEqual(w("@it#2"), 1.0)
        self.assertEqual(w("50%"), 1.0)
        self.assertEqual(w(1.5), 1.5)
        with self.assertRaises(board.BoardError):
            w("@heart")

    def test_demo_is_valid(self):
        self.assertEqual(validate.check(DEMO, V), [])

    def test_validator_catches(self):
        def bad(fn):
            b = copy.deepcopy(DEMO)
            fn(b["scenes"])
            return " ".join(validate.check(b, V))

        self.assertIn("not available", bad(lambda s: s[0]["actors"][0]["poses"].append({"t": 0, "pose": "backflip"})))
        self.assertIn("not a word", bad(lambda s: s[0]["sfx"].append({"t": "@banana", "name": "pop"})))
        self.assertIn("not an actor", bad(lambda s: s[0]["camera"][0].update(target="ghost.head")))
        self.assertIn("numbers as words", bad(lambda s: s[0].update(narration="What if your heart stopped beating for 10 seconds?")))
        self.assertIn("nothing to look at", bad(lambda s: s[2].update(props=[])))
        self.assertIn("three numbers", bad(lambda s: s[2]["props"][0].update(loc=[0, 1])))

    def test_nulls_and_hyphens_are_tolerated(self):
        b = copy.deepcopy(DEMO)
        b["scenes"][2]["actors"] = None
        self.assertTrue(validate.check(b, V))      # reported, not a crash
        self.assertEqual(validate.check(board.prune(b), V), [])
        w = [{"w": "thirty-eight", "t0": 1.0, "t1": 1.5}]
        self.assertAlmostEqual(board.when("@thirty-eight-0.2", w, 3), .8)

    def test_daily_quota_moves_on_to_the_next_model(self):
        calls = []

        class R:
            elapsed = __import__("datetime").timedelta(seconds=1)

            def __init__(self, code, text):
                self.status_code, self.text = code, text

            def json(self):
                return json.loads(self.text)

            def raise_for_status(self):
                pass

        def post(url, **k):
            calls.append(url)
            if len(calls) == 1:
                return R(429, '{"error": {"details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}')
            return R(200, json.dumps({"candidates": [{"content": {"parts": [{"text": '{"ok": 1}'}]}}]}))

        with mock.patch.dict(os.environ, GEMINI_API_KEY="k"), mock.patch.object(llm.requests, "post", post):
            self.assertEqual(llm.ask("x"), {"ok": 1})
        self.assertEqual(len(calls), 2)

    def test_shards_cover_every_frame_once(self):
        tb = {"fps": 30, "scenes": [{"duration": d} for d in (3.1, 4.7, 2.0)]}
        for n in (1, 7, 16):
            got = [(i, f) for sh in main.shards(tb, n) for i, a, b in sh for f in range(a, b)]
            want = [(i, f) for i, s in enumerate(tb["scenes"]) for f in range(round(s["duration"] * 30))]
            self.assertEqual(got, want)
            parts = [(i, f) for sh in main.shards(tb, n) for p in main.split(sh, 2) for i, a, b in p for f in range(a, b)]
            self.assertEqual(parts, want)


class Register(unittest.TestCase):
    def setUp(self):
        self.d = db.DB(":memory:")

    def test_duplicates(self):
        self.d.put("a", topic="What would happen if your heart stopped beating for 10 seconds?")
        self.assertTrue(self.d.duplicate_of("What happens if your heart stops beating for ten seconds?"))
        self.assertTrue(self.d.duplicate_of("Your heart stopped for 10 seconds"))
        self.assertFalse(self.d.duplicate_of("Why were Roman soldiers so powerful?"))
        self.assertFalse(self.d.duplicate_of("What would happen if Earth stopped spinning?"))

    def test_failed_topic_is_free_again(self):
        self.d.put("a", topic="Could a human survive without gravity?")
        self.d.put("a", status="failed", error="x")
        self.assertIsNone(self.d.duplicate_of("Could a human survive without gravity?"))

    def test_queue_skips_used(self):
        with tempfile.TemporaryDirectory() as t:
            q = Path(t) / "topics.txt"
            q.write_text("# note\nWhy were Roman soldiers so powerful?\nWhat happens when lightning strikes a person?\n")
            self.d.put("a", topic="Why were Roman soldiers so powerful?")
            with mock.patch.object(writer, "QUEUE", q):
                self.assertEqual(writer.queued_topic(self.d), "What happens when lightning strikes a person?")


class Gemini(unittest.TestCase):
    def run_with(self, fn):
        s = Server(fn)
        self.addCleanup(s.close)
        with mock.patch.object(llm, "BASE", s.url), mock.patch.dict(os.environ, GEMINI_API_KEY="k"):
            return llm.ask("hi"), s

    ok = (200, {}, {"candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]})

    def test_retries_when_busy(self):
        r, s = self.run_with(lambda n, *a: (503, {}, {}) if n < 3 else self.ok)
        self.assertEqual((r, len(s.seen)), ({"a": 1}, 3))
        self.assertNotIn("k", s.seen[0][1].split("?")[-1].split("key=")[1:])

    def test_next_model_when_missing(self):
        r, s = self.run_with(lambda n, m, path, *a: (404, {}, {}) if util.config()["llm"]["models"][0] in path else self.ok)
        self.assertEqual(r, {"a": 1})
        self.assertIn(util.config()["llm"]["models"][1], s.seen[-1][1])

    def test_bad_key_stops_at_once(self):
        with self.assertRaises(util.Fatal):
            self.run_with(lambda *a: (403, {}, {}))


class YouTube(unittest.TestCase):
    env = dict(YT_CLIENT_ID="i", YT_CLIENT_SECRET="s", YT_REFRESH_TOKEN="r")

    def go(self, fn, size=3000, chunk=1000):
        s = Server(lambda n, m, p, h, b: fn(s, n, m, p, h, b))
        self.addCleanup(s.close)
        f = tempfile.NamedTemporaryFile(suffix=".mp4")
        f.write(os.urandom(size))
        f.flush()
        with mock.patch.multiple(youtube, TOKEN=s.url + "/token", UPLOAD=s.url + "/up", CHUNK=chunk), mock.patch.dict(os.environ, self.env):
            return youtube.upload(f.name, "A <b>title</b>", "d", ["x"]), s

    def test_interrupted_upload_resumes_without_a_duplicate(self):
        st = {"have": 0, "broke": False}

        def fn(s, n, m, p, h, b):
            if p == "/token":
                return 200, {}, {"access_token": "t"}
            if m == "POST":
                return 200, {"Location": s.url + "/session"}, {}
            if h["Content-Range"].startswith("bytes */"):
                return 308, {"Range": f"bytes=0-{st['have'] - 1}"}, b""
            a, z = map(int, h["Content-Range"].split()[1].split("/")[0].split("-"))
            self.assertEqual(a, st["have"])
            if a == 1000 and not st["broke"]:
                st["broke"] = True
                return 503, {}, b""
            st["have"] = z + 1
            return (200, {}, {"id": "VID"}) if st["have"] == 3000 else (308, {"Range": f"bytes=0-{z}"}, b"")

        vid, s = self.go(fn)
        self.assertEqual(vid, "VID")
        self.assertEqual(sum(m == "POST" and p.startswith("/up") for m, p, *_ in s.seen), 1)
        body = json.loads(next(b for m, p, h, b in s.seen if m == "POST" and p.startswith("/up")))
        self.assertEqual(body["status"]["privacyStatus"], "private")
        self.assertNotIn("<", body["snippet"]["title"])

    def test_expired_sign_in_is_clear(self):
        with self.assertRaisesRegex(util.Fatal, "refresh token"):
            self.go(lambda *a: (400, {}, {"error": "invalid_grant"}))


SRC = [{"id": "S1", "title": "Heart", "url": "https://en.wikipedia.org/wiki/Heart", "text": "The heart pumps blood through the blood vessels of the circulatory system. It beats around 72 times per minute at rest."}]
Q = "The heart pumps blood through the blood vessels"


class Writing(unittest.TestCase):
    def test_quotes_must_be_real(self):
        self.assertTrue(research.quote_found(Q, SRC))
        self.assertFalse(research.quote_found("The heart pumps wine through the blood vessels", SRC))
        self.assertFalse(research.quote_found("the heart", SRC))

    def test_invented_quote_and_checker_objection_force_a_rewrite(self):
        mk = lambda q: {"title": "T", "scenes": [{"narration": "It pumps."}], "claims": [{"claim": "c", "quote": x} for x in (Q, Q, q)], "description": "d", "hashtags": ["#shorts"]}
        answers = [mk("this quote does not exist in there"), mk(Q), {"problems": [{"scene": 1, "why": "exaggerated"}]}, mk(Q), {"problems": []}]
        asked = []
        with mock.patch.object(research, "gather", return_value=SRC), mock.patch.object(writer, "ask", side_effect=lambda p, *a, **k: (asked.append(p), answers.pop(0))[1]):
            r = writer.write_script({"question": "q", "queries": ["heart"]})
        self.assertEqual(r["sources"][0]["url"], SRC[0]["url"])
        self.assertIn("NOT found word for word", asked[1])
        self.assertIn("exaggerated", asked[3])

    def test_only_ideas_answered_by_their_sources_survive(self):
        ideas = [{"question": "a", "queries": ["x"]}, {"question": "b", "queries": ["x"]}, {"question": "c", "queries": ["x"]}]
        r = {"ideas": [{"idea": 1, "answered": True, "answer": "A", "quote": "this quote does not exist in there", "surprise": 10},
                       {"idea": 2, "answered": True, "answer": "B", "quote": Q, "surprise": 6}, {"idea": 3, "answered": False, "quote": None, "surprise": 9}]}
        with mock.patch.object(research, "gather", return_value=SRC), mock.patch.object(writer, "ask", return_value=r):
            self.assertEqual(writer.supported(ideas)["angle"], "B")
        with mock.patch.object(research, "gather", return_value=[]):
            self.assertIsNone(writer.supported([{"question": "a", "queries": ["x"]}]))

    def test_storyboard_is_repaired(self):
        script = {"scenes": [{"narration": s["narration"]} for s in DEMO["scenes"]]}
        broken = copy.deepcopy(DEMO)
        broken["scenes"][1]["set"]["type"] = "volcano"
        answers, asked = [broken, copy.deepcopy(DEMO)], []
        with mock.patch.object(writer, "ask", side_effect=lambda p, *a, **k: (asked.append(p), answers.pop(0))[1]):
            b = writer.storyboard({"question": "q"}, script, V)
        self.assertEqual(b["scenes"][1]["set"]["type"], "dark")
        self.assertIn("volcano", asked[1])


class Sound(unittest.TestCase):
    def test_every_named_effect_exists(self):
        self.assertEqual(set(validate.SFX), set(audio.SFX))
        self.assertEqual(set(validate.MOODS), set(audio.MOODS))

    def test_captions_cover_all_words_in_order(self):
        w = [{"w": x, "t0": i * .2, "t1": i * .2 + .18} for i, x in enumerate("Right now, it pushes about five liters of blood around.".split())]
        g = compose.caption_groups(w)
        self.assertEqual(" ".join(x[0] for x in g), "Right now, it pushes about five liters of blood around.")
        self.assertTrue(all(a[2] <= b[1] + 1e-6 for a, b in zip(g, g[1:])))


class FactCheckEnds(unittest.TestCase):
    def run_with(self, serious):
        q = "one two three four five six seven"
        script = {"title": "t", "scenes": [{"narration": "a"}], "claims": [{"claim": "c", "quote": q, "scene": 1}] * 3}
        seen = []
        with mock.patch.object(writer, "ask", side_effect=lambda p, *a, **k: (seen.append(p), copy.deepcopy(script))[1]), \
                mock.patch.object(writer, "fact_check", return_value=[{"why": "wording", "serious": serious}]):
            r = writer.write_script({"question": "q", "src": [{"id": "S1", "title": "T", "url": "u", "text": q}]})
        return r, seen

    def test_wording_alone_does_not_block(self):
        r, seen = self.run_with(False)
        self.assertEqual((len(seen), r["sources"][0]["url"]), (3, "u"))
        self.assertIn("YOUR PREVIOUS DRAFT", seen[1])

    def test_false_statements_block(self):
        with self.assertRaises(RuntimeError):
            self.run_with(True)


class Agenda(unittest.TestCase):
    def test_lists_only_what_is_still_to_come(self):
        from datetime import datetime, timezone
        from pipeline import agenda
        d = db.DB(":memory:")
        d.put("1", status="published", topic="Why is the sky blue?", title="Blue", youtube_id="abc")
        t = agenda.page(d, ["Why is the sky blue?", "How does a virus get inside your cells?"], datetime(2026, 12, 31, 12, tzinfo=timezone.utc))
        self.assertIn("1. How does a virus get inside your cells? (quinta, 31/12)", t)
        self.assertIn("[Blue](https://www.youtube.com/shorts/abc)", t)
        self.assertNotIn("sky", t)


class FinishedVideo(unittest.TestCase):
    def test_checks_upload_and_refuses_a_repeat(self):
        import subprocess
        from datetime import datetime, timezone
        from pipeline import agenda, publish_file as pf
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)

            def make(name, size, *extra):
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=red:s={size}:d=4", *extra, "-shortest", str(d / name)], check=True)
                return d / name

            good, wide = make("a.mp4", "90x160", "-f", "lavfi", "-i", "sine=d=4"), make("b.mp4", "160x90")
            src = [good]
            copy_file = lambda url, out: Path(out).write_bytes(src[0].read_bytes())
            with mock.patch.object(pf, "LIST", d / "external.json"), mock.patch.object(pf, "download", copy_file), \
                    mock.patch.object(pf.youtube, "upload", return_value="xyz") as up:
                self.assertEqual(pf.publish("https://x/a.mp4", "Chiclete", "d", ["shorts"], "public"), "xyz")
                self.assertEqual(up.call_args.args[4:7], ("public", "27", True))
                with self.assertRaisesRegex(util.Fatal, "already on the channel"):
                    pf.publish("https://x/a.mp4", "Chiclete", "d", [], "public")
                src[0] = wide
                with self.assertRaisesRegex(util.Fatal, "not vertical.*no sound"):
                    pf.publish("https://x/b.mp4", "Outro", "d", [], "public")
                self.assertEqual(up.call_count, 1)
                locked = d / "c.enc"
                fresh = make("c.mp4", "90x160", "-f", "lavfi", "-i", "sine=f=900:d=4")
                subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-pass", "pass:k1", "-in", str(fresh), "-out", str(locked)], check=True)
                src[0] = locked
                with self.assertRaises(util.Fatal):
                    pf.publish("https://x/c", "Outro", "d", [], "private", key="wrong")
                pf.publish("https://x/c", "Outro", "d", [], "private", key="k1")
                self.assertEqual(up.call_count, 2)
                page = agenda.page(db.DB(":memory:"), [], datetime(2027, 1, 1, tzinfo=timezone.utc), pf.entries())
                self.assertIn("[Chiclete](https://www.youtube.com/shorts/xyz)", page)
                self.assertNotIn("Outro", page)


class Portuguese(unittest.TestCase):
    def test_accents_in_anchors_captions_and_topics(self):
        w = [{"w": x, "t0": i * .3, "t1": i * .3 + .3} for i, x in enumerate("O coração não para.".split())]
        self.assertAlmostEqual(board.when("@coração+0.1", w, 5), .4)
        self.assertEqual(compose.caption_groups(w, small=compose.lang.PT_BR["small"])[0][0], "O coração")
        self.assertIn("coracao", compose.hot_words({"language": "pt-br", "keywords": ["Coração"]}))
        self.assertLess(db.similarity("O que acontece ao seu corpo no frio extremo?", "O que acontece quando um raio atinge uma pessoa?"), .62)

    def test_description_follows_the_language(self):
        _, d, _ = main.text({"title": "t", "description": "d", "hashtags": ["coração"], "sources": [{"url": "u"}]}, compose.lang.PT_BR)
        self.assertIn("Fontes:", d)
        self.assertIn("#coração", d)


class PictureGate(unittest.TestCase):
    """Videos go live unattended, so bad pictures must stop a topic."""

    def run_with(self, reviews):
        from pipeline import main, util, writer
        reviews = list(reviews)
        board = {"scenes": [{}] * 8}
        with mock.patch.object(writer, "write_script", return_value={"title": "t"}), mock.patch.object(writer, "storyboard", return_value=dict(board)), \
                mock.patch.object(main, "timed", return_value=({"seconds": 40}, [])), mock.patch.object(main, "stills", return_value=[]), \
                mock.patch.object(writer, "review", side_effect=lambda b, V, f: (b, *reviews.pop(0))):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(main, "DRAFT", Path(d) / "draft.json"):
                main.develop({"question": "q"}, {}, util.config())
                self.assertEqual(main.draft(None)["done"]["script"]["title"], "t")
                self.assertIn("board", main.draft(None)["done"])
                with mock.patch.object(writer, "write_script", side_effect=AssertionError), mock.patch.object(writer, "storyboard", side_effect=AssertionError), \
                        mock.patch.object(writer, "review", return_value=(board, [], [])):
                    main.develop(main.draft(None), {}, util.config())   # goes on without asking the writer again
        return len(reviews)

    def test_repaired_pictures_pass(self):
        self.assertEqual(self.run_with([([1, 2], [{"problem": "dark"}] * 2), ([], [])]), 0)

    def test_small_flaws_do_not_drop_the_topic(self):
        small = [{"problem": "edge", "serious": False}] * 3
        self.assertEqual(self.run_with([([1], small), ([1], small), ([1], small)]), 1)

    def test_bad_pictures_drop_the_topic(self):
        with self.assertRaises(RuntimeError):
            self.run_with([([1, 2], [{"problem": "dark"}] * 2)] * 5)

    def test_crude_storyboard_is_refused(self):
        from pipeline import validate
        b = copy.deepcopy(DEMO)
        for s in b["scenes"][:5]:
            s.update(actors=[], set={"type": "ocean"}, props=[{"id": "x", "type": "custom", "parts": [{"shape": "box"}]}])
        self.assertTrue(any("crude" in m for m in validate.check(b, validate.vocabulary())))

    def test_topic_prompt_lists_what_can_be_shown(self):
        from pipeline import validate, writer
        seen = []
        db = mock.Mock(used=lambda: [], recent_categories=lambda: [], duplicate_of=lambda q: None)
        with mock.patch.object(writer, "queued_topic", return_value=None), mock.patch.object(writer, "supported", return_value={"question": "q"}), \
                mock.patch.object(writer, "ask", side_effect=lambda p, *a, **k: (seen.append(p), {"topics": []})[1]):
            writer.pick_topic(db, validate.vocabulary())
        self.assertIn("heart", seen[0])


if __name__ == "__main__":
    unittest.main()
