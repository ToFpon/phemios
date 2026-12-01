"""Moteur de Phémios contre un faux yt-dlp (tests/fake_ytdlp.py) et un faux serveur de mises à jour."""

import hashlib
import http.server
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from phemios.backend import jobs, updater, ytdlp  # noqa: E402

FAKE = os.path.join(HERE, "fake_ytdlp.py")


def wait(pred, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.env = {k: os.environ.get(k) for k in ("PHEMIOS_YTDLP", "XDG_DATA_HOME", "FAKE_YTDLP_LOG")}
        os.chmod(FAKE, 0o755)
        os.environ["PHEMIOS_YTDLP"] = FAKE
        os.environ["XDG_DATA_HOME"] = os.path.join(self.d, "data")
        os.environ["FAKE_YTDLP_LOG"] = os.path.join(self.d, "calls.log")
        self.dest = os.path.join(self.d, "Vidéos")

    def tearDown(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.d, ignore_errors=True)

    def calls(self):
        with open(os.environ["FAKE_YTDLP_LOG"], encoding="utf-8") as fh:
            return [json.loads(ln) for ln in fh]


class ProbeTest(Base):
    def test_video(self):
        info = ytdlp.probe("https://example.test/watch?v=aurore")
        self.assertFalse(info.playlist)
        self.assertEqual((info.title, info.uploader, info.duration), ("L'aurore aux doigts de rose",
                                                                       "Aède d'Ithaque", 245))
        self.assertIn("--ignore-config", self.calls()[0])

    def test_live_and_upcoming(self):
        info = ytdlp.probe("https://example.test/watch?v=live")
        self.assertTrue(info.live and not info.upcoming)
        info = ytdlp.probe("https://example.test/watch?v=upcoming")
        self.assertTrue(info.upcoming and not info.live)
        a = ytdlp.download_args(ytdlp.Options(live=True, quality="720"), "https://x.test/v", "/w")
        self.assertIn("--hls-use-mpegts", a)
        self.assertEqual(a[a.index("-f") + 1], "b/bv*+ba/bv*/ba/best")
        self.assertIn("res:720", a)
        self.assertNotIn("-x", a)

    def test_playlist(self):
        info = ytdlp.probe("https://example.test/playlist")
        self.assertTrue(info.playlist)
        self.assertEqual(info.title, "Chants de l'Odyssée")
        self.assertEqual([e.url for e in info.entries], [f"https://example.test/watch?v={k}"
                                                         for k in ("aurore", "chant", "mer")])

    def test_error(self):
        with self.assertRaises(ytdlp.YtdlpError) as cm:
            ytdlp.probe("https://example.test/broken")
        self.assertIn("Unsupported URL", str(cm.exception))

    def test_missing(self):
        os.environ["PHEMIOS_YTDLP"] = ""
        old = os.environ.get("PATH")
        os.environ["PATH"] = self.d
        try:
            self.assertIsNone(ytdlp.program())
            with self.assertRaises(ytdlp.YtdlpError):
                ytdlp.probe("https://example.test/watch?v=x")
        finally:
            os.environ["PATH"] = old

    def test_scheme(self):
        self.assertEqual(ytdlp.from_scheme(
            "phemios://download?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3Dabc%26t%3D5"),
            "https://www.youtube.com/watch?v=abc&t=5")
        self.assertEqual(ytdlp.from_scheme("phemios:https://x.test/v"), "https://x.test/v")
        for bad in ("phemios://download?url=file%3A%2F%2F%2Fetc%2Fpasswd", "phemios://download", "https://x.test",
                    "phemios://download?url=javascript%3Aalert(1)"):
            self.assertEqual(ytdlp.from_scheme(bad), "", bad)
        b = ytdlp.bookmarklet()
        self.assertTrue(b.startswith("javascript:") and "phemios://download?url=" in b and "encodeURIComponent" in b)

    def test_url(self):
        self.assertTrue(ytdlp.looks_like_url(" https://www.youtube.com/watch?v=abc "))
        self.assertFalse(ytdlp.looks_like_url("bonjour"))
        self.assertFalse(ytdlp.looks_like_url("file:///etc/passwd"))


class ArgsTest(unittest.TestCase):
    def test_video_args(self):
        a = ytdlp.download_args(ytdlp.Options(kind="video", quality="720", subtitles=True, sub_langs="fr.*,en.*"),
                                "https://x.test/v", "/tmp/w")
        self.assertIn("res:720", a)
        self.assertIn("--embed-subs", a)
        self.assertEqual(a[-2:], ["--", "https://x.test/v"])
        self.assertNotIn("-x", a)

    def test_audio_args(self):
        a = ytdlp.download_args(ytdlp.Options(kind="audio", audio_format="opus"), "https://x.test/v", "/tmp/w")
        self.assertEqual(a[a.index("--audio-format") + 1], "opus")
        self.assertNotIn("--embed-thumbnail", a)                # opus : demanderait mutagen
        a = ytdlp.download_args(ytdlp.Options(kind="audio", audio_format="mp3"), "https://x.test/v", "/tmp/w")
        self.assertIn("--embed-thumbnail", a)

    def test_cookies(self):
        a = ytdlp.download_args(ytdlp.Options(cookies="firefox"), "u", "/w")
        self.assertEqual(a[a.index("--cookies-from-browser") + 1], "firefox")

    def test_progress(self):
        p = ytdlp.parse_progress("PHEMIOS downloading 500 NA 1000 123.5 4")
        self.assertEqual((p.fraction, p.speed, p.eta), (0.5, 123.5, 4.0))
        self.assertIsNone(ytdlp.parse_progress("[download] 50%"))


class JobTest(Base):
    def run_job(self, url, **opts):
        done = threading.Event()
        job = jobs.Job(url, "x", self.dest, ytdlp.Options(**opts))
        job.on_done = lambda j: done.set()
        job.start()
        self.assertTrue(done.wait(15))
        return job

    def test_video_download(self):
        job = self.run_job("https://example.test/watch?v=aurore")
        self.assertEqual(job.state, jobs.DONE, job.error)
        self.assertEqual([os.path.basename(f) for f in job.files], ["L'aurore aux doigts de rose.mp4"])
        self.assertEqual(sorted(os.listdir(self.dest)), ["L'aurore aux doigts de rose.mp4"])  # rien d'autre
        self.assertEqual(job.stream, 2)

    def test_never_overwrites(self):
        os.makedirs(self.dest)
        with open(os.path.join(self.dest, "L'aurore aux doigts de rose.mp3"), "w") as fh:
            fh.write("mien")
        job = self.run_job("https://example.test/watch?v=aurore", kind="audio", audio_format="mp3")
        self.assertEqual(os.path.basename(job.files[0]), "L'aurore aux doigts de rose (2).mp3")
        with open(os.path.join(self.dest, "L'aurore aux doigts de rose.mp3")) as fh:
            self.assertEqual(fh.read(), "mien")

    def run_named(self, name, replace="", **opts):
        done = threading.Event()
        job = jobs.Job("https://example.test/watch?v=aurore", "x", self.dest, ytdlp.Options(**opts),
                       name=name, replace=replace)
        job.on_done = lambda j: done.set()
        job.start()
        self.assertTrue(done.wait(15))
        return job

    def test_chosen_name(self):
        """« Enregistrer sous » : le nom choisi, l'extension du fichier fait ; jamais d'écrasement non confirmé."""
        os.makedirs(self.dest)
        mine = os.path.join(self.dest, "Matin.mp4")
        with open(mine, "w") as fh:
            fh.write("mien")
        job = self.run_named("Matin")
        self.assertEqual(os.path.basename(job.files[0]), "Matin (2).mp4")
        with open(mine) as fh:
            self.assertEqual(fh.read(), "mien")
        job = self.run_named("Matin", replace=mine)            # remplacement confirmé dans la fenêtre
        self.assertEqual(job.files, [mine])
        self.assertGreater(os.path.getsize(mine), 4)
        job = self.run_named("Chant", replace=os.path.join(self.dest, "Chant.mp3"), kind="audio",
                             audio_format="opus")              # autre extension : pas un remplacement
        self.assertEqual(os.path.basename(job.files[0]), "Chant.opus")
        self.assertEqual(sorted(os.listdir(self.dest)), ["Chant.opus", "Matin (2).mp4", "Matin.mp4"])

    def test_failure_leaves_nothing(self):
        job = self.run_job("https://example.test/watch?v=fail")
        self.assertEqual(job.state, jobs.ERROR)
        self.assertIn("403", job.error)
        self.assertEqual(os.listdir(self.dest), [])

    def test_cancel_and_pause(self):
        done = threading.Event()
        job = jobs.Job("https://example.test/watch?v=slow", "x", self.dest, ytdlp.Options())
        job.on_done = lambda j: done.set()
        job.start()
        self.assertTrue(wait(lambda: job.progress.downloaded > 0))
        job.pause()
        self.assertEqual(job.state, jobs.PAUSED)
        before = job.progress.downloaded
        time.sleep(1.0)
        self.assertEqual(job.progress.downloaded, before)        # vraiment arrêté
        job.resume()
        self.assertTrue(wait(lambda: job.progress.downloaded > before))
        job.cancel()
        self.assertTrue(done.wait(10))
        self.assertEqual(job.state, jobs.CANCELLED)
        self.assertEqual(os.listdir(self.dest), [])

    def test_queue_parallel(self):
        q = jobs.Queue(parallel=lambda: 1)
        finished = []
        q.on_finished = finished.append
        for k in ("aurore", "chant", "mer"):
            q.add(jobs.Job(f"https://example.test/watch?v={k}", k, self.dest, ytdlp.Options(kind="audio")))
        self.assertEqual(len([j for j in q.jobs if j.state in jobs.ACTIVE]), 1)
        self.assertTrue(wait(lambda: len(finished) == 3, 20))
        self.assertEqual(len(os.listdir(self.dest)), 3)

    def ffprobe(self, path):
        import subprocess
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name",
                            "-of", "json", path], capture_output=True, text=True)
        return json.loads(r.stdout)

    def live_job(self, url, wait_s=2.5, **opts):
        done = threading.Event()
        job = jobs.Job(url, "x", self.dest, ytdlp.Options(live=True, **opts))
        job.on_done = lambda j: done.set()
        job.start()
        time.sleep(wait_s)
        return job, done

    def test_live_stop_builds_mp4(self):
        job, done = self.live_job("https://example.test/watch?v=live")
        self.assertTrue(job.progress.downloaded > 0 and job.recorded > 1)
        job.stop_recording()
        self.assertTrue(done.wait(30))
        self.assertEqual(job.state, jobs.DONE, job.error)
        self.assertEqual([os.path.basename(f) for f in job.files], ["Chant en direct 2026-11-29 10:00.mp4"])
        info = self.ffprobe(job.files[0])
        self.assertGreater(float(info["format"]["duration"]), 1.0)
        self.assertEqual(sorted(s["codec_type"] for s in info["streams"]), ["audio", "video"])
        self.assertEqual(os.listdir(self.dest), [os.path.basename(job.files[0])])     # dossier caché retiré

    def test_live_stop_audio_mp3(self):
        job, done = self.live_job("https://example.test/watch?v=live", kind="audio", audio_format="mp3")
        job.stop_recording()
        self.assertTrue(done.wait(30))
        self.assertEqual(job.state, jobs.DONE, job.error)
        self.assertTrue(job.files[0].endswith(".mp3"))
        info = self.ffprobe(job.files[0])
        self.assertEqual([s["codec_name"] for s in info["streams"]], ["mp3"])

    def test_live_that_ends_alone(self):
        job, done = self.live_job("https://example.test/watch?v=liveend", wait_s=0, kind="audio", audio_format="m4a")
        self.assertTrue(done.wait(30))
        self.assertEqual(job.state, jobs.DONE, job.error)
        self.assertTrue(job.files[0].endswith(".m4a"))

    def test_live_cancel_keeps_nothing(self):
        job, done = self.live_job("https://example.test/watch?v=live", wait_s=1.5)
        job.cancel()
        self.assertTrue(done.wait(30))
        self.assertEqual(job.state, jobs.CANCELLED)
        self.assertEqual(os.listdir(self.dest), [])

    def test_sweep(self):
        os.makedirs(os.path.join(self.dest, ".phemios-old"))
        os.utime(os.path.join(self.dest, ".phemios-old"), (0, 0))
        os.makedirs(os.path.join(self.dest, ".phemios-new"))
        jobs.sweep_workdirs([self.dest])
        self.assertEqual(os.listdir(self.dest), [".phemios-new"])


class _Server(http.server.ThreadingHTTPServer):
    files: dict = {}


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        data = self.server.files.get(self.path)
        if data is None:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class UpdaterTest(Base):
    def setUp(self):
        super().setUp()
        self.srv = _Server(("127.0.0.1", 0), _Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_port}/r"
        os.environ.pop("PHEMIOS_YTDLP")
        self.proxy = {k: os.environ.pop(k, None) for k in ("http_proxy", "HTTP_PROXY")}

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for k, v in self.proxy.items():
            if v is not None:
                os.environ[k] = v
        super().tearDown()

    def zipapp(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("__main__.py", "print('2099.12.31')\n")
        return b"#!/usr/bin/env python3\n" + buf.getvalue()

    def test_install_ytdlp(self):
        data = self.zipapp()
        self.srv.files = {"/r/download/yt-dlp": data,
                          "/r/download/SHA2-256SUMS": f"{hashlib.sha256(data).hexdigest()}  yt-dlp\n".encode()}
        lines = []
        self.assertEqual(updater.install_ytdlp(base=self.base, log=lines.append), "2099.12.31")
        self.assertEqual(ytdlp.source(), "own")
        text = "".join(lines)
        digest = hashlib.sha256(data).hexdigest()
        self.assertIn(f"GET {self.base}/download/yt-dlp\n", text)
        self.assertEqual(text.count(digest), 2)          # attendue et obtenue
        self.assertIn(ytdlp.own_ytdlp(), text)
        self.assertTrue(text.endswith("2099.12.31\n"))

    def test_bad_checksum_installs_nothing(self):
        data = self.zipapp()
        self.srv.files = {"/r/download/yt-dlp": data, "/r/download/SHA2-256SUMS": ("0" * 64 + "  yt-dlp\n").encode()}
        with self.assertRaises(updater.UpdateError):
            updater.install_ytdlp(base=self.base)
        self.assertIsNone(ytdlp.own_ytdlp())
        self.assertFalse(os.path.isdir(ytdlp.bin_dir()) and [f for f in os.listdir(ytdlp.bin_dir())
                                                              if f.startswith(".")])

    def test_install_deno(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("deno", "#!/bin/sh\necho deno 2.9\n")
        data = buf.getvalue()
        asset = updater.deno_asset()
        self.srv.files = {f"/r/download/{asset}": data,
                          f"/r/download/{asset}.sha256sum": f"{hashlib.sha256(data).hexdigest()}  {asset}\n".encode()}
        path = updater.install_deno(base=self.base)
        self.assertEqual(ytdlp.own_deno(), path)
        self.assertEqual(ytdlp.js_runtime()[0], "deno")
        self.assertIn(f"deno:{path}", ytdlp.js_args())

    def test_unreachable(self):
        with self.assertRaises(updater.UpdateError):
            updater.install_ytdlp(base="http://127.0.0.1:9/r")


if __name__ == "__main__":
    unittest.main()
