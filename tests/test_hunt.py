"""Chasse aux défauts de décembre 2026 : chaque cas échouait sur la 0.4.0."""

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_backend import Base, jobs, wait, ytdlp  # noqa: E402

LIVE = "https://example.test/watch?v=live"


class LiveHuntTest(Base):
    def live_job(self, wait_s=2.5, **opts):
        done = threading.Event()
        job = jobs.Job(LIVE, "x", self.dest, ytdlp.Options(live=True, **opts))
        job.on_done = lambda j: done.set()
        job.start()
        time.sleep(wait_s)
        return job, done

    def test_network_error_keeps_the_recording(self):
        """Direct coupé par une erreur (réseau) : tout ce qui était enregistré était effacé."""
        job, done = self.live_job()
        os.killpg(job.proc.pid, signal.SIGINT)              # ffmpeg s'arrête, yt-dlp finit en erreur
        self.assertTrue(done.wait(30))
        self.assertEqual(job.state, jobs.DONE, job.error)
        self.assertTrue(job.files[0].endswith(".mp4"))

    def test_full_disk_keeps_the_raw_recording(self):
        """MP4 impossible à construire (disque plein : il faut deux fois la place) : l'enregistrement était jeté."""
        job, done = self.live_job()
        real = ytdlp.build_recording

        def full(*_a):
            raise ytdlp.YtdlpError("No space left on device")
        ytdlp.build_recording = full
        try:
            job.stop_recording()
            self.assertTrue(done.wait(30))
        finally:
            ytdlp.build_recording = real
        self.assertEqual(job.state, jobs.DONE, job.error)
        self.assertTrue(job.files[0].endswith(".ts"))
        self.assertGreater(os.path.getsize(job.files[0]), 1000)
        self.assertEqual(os.listdir(self.dest), [os.path.basename(job.files[0])])


class HuntTest(Base):
    def test_single_webm_is_remuxed(self):
        """Vidéo d'un seul fichier WebM avec miniature : « Supported filetypes for thumbnail embedding », jetée."""
        a = ytdlp.download_args(ytdlp.Options(), "https://x.test/v", "/w")
        self.assertIn("webm>mkv", a[a.index("--remux-video") + 1] if "--remux-video" in a else "")

    def test_channel_is_flattened(self):
        """Chaîne YouTube : une liste par onglet ; chaque onglet passait pour un élément."""
        def tab(name, ids):
            return {"_type": "playlist", "title": name, "webpage_url": "https://x.test/" + name,
                    "entries": [{"_type": "url", "id": i, "title": i, "url": "https://x.test/" + i} for i in ids]}
        d = {"_type": "playlist", "title": "Chaîne", "entries": [tab("Vidéos", "ab"), tab("Shorts", "c")]}
        self.assertEqual([e.title for e in ytdlp.parse_probe(json.dumps(d), "https://x.test").entries],
                         ["a", "b", "c"])
        with self.assertRaises(ytdlp.YtdlpError):
            ytdlp.parse_probe("null", "https://x.test")

    def test_cancel_while_starting(self):
        """Annulé pendant le lancement de yt-dlp : le signal se perdait, tout était téléchargé avant « Annulé »."""
        job = jobs.Job("https://example.test/watch?v=slow", "x", self.dest, ytdlp.Options())
        real = ytdlp.download_args

        def late(*a):
            job.state = jobs.RUNNING                        # réservé par la file
            job.cancel()
            return real(*a)
        ytdlp.download_args = late
        try:
            job.start()
        finally:
            ytdlp.download_args = real
        self.assertTrue(wait(lambda: job.state == jobs.CANCELLED, 4))

    def test_sweep_playlist_folder(self):
        old = os.path.join(self.dest, "Ma liste", ".phemios-old")
        os.makedirs(old)
        os.utime(old, (0, 0))
        jobs.sweep_workdirs([self.dest])
        self.assertEqual(os.listdir(os.path.join(self.dest, "Ma liste")), [])


QUIT = """
import os, signal, sys
sys.path[:0] = [%r, %r]
from phemios.app import PhemiosApp
from phemios.backend import jobs, ytdlp
from gi.repository import GLib
app = PhemiosApp()
def go():
    app.queue.add(jobs.Job(%r, "x", %r, ytdlp.Options(live=True)))
    app.queue.add(jobs.Job("https://example.test/watch?v=slow", "y", %r, ytdlp.Options()))
    GLib.timeout_add(2500, lambda: (os.kill(os.getpid(), signal.SIGTERM), False)[1])
    return False
GLib.timeout_add(500, go)
app.run(["phemios"])
"""


@unittest.skipUnless(os.environ.get("DISPLAY") or shutil.which("xvfb-run"), "pas d'écran")
class QuitTest(Base):
    def test_end_of_session_keeps_the_live(self):
        """Fin de session, Ctrl+C : le direct en cours était perdu, les dossiers cachés restaient dans Vidéos."""
        script = os.path.join(self.d, "q.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write(QUIT % (os.path.dirname(HERE), HERE, LIVE, self.dest, self.dest))
        cmd = ([] if os.environ.get("DISPLAY") else ["xvfb-run", "-a"]) + [sys.executable, script]
        env = dict(os.environ, XDG_CONFIG_HOME=self.d + "/c", XDG_CACHE_HOME=self.d + "/k", HOME=self.d)
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual([f[-4:] for f in os.listdir(self.dest)], [".mp4"], r.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
