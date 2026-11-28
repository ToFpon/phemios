"""Téléchargements de Phémios (sans GTK) : un `Job` par élément, une `Queue` qui en lance `parallel` à la fois.

yt-dlp écrit dans un dossier CACHÉ du dossier de destination (`.phemios-*` : même disque, morceaux et fichiers
intermédiaires invisibles), puis Phémios range les fichiers finis sous leur nom, JAMAIS par-dessus un fichier
existant (« Titre (2).mp4 », `place_new`). Annulé ou en échec : le dossier caché est retiré, rien ne reste.
Pause = SIGSTOP au groupe de processus (yt-dlp et ffmpeg), reprise = SIGCONT.

Les rappels (`on_change`) arrivent du fil de lecture : l'interface les repasse dans la boucle GLib.
"""

from __future__ import annotations

import itertools
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from typing import Callable, Optional

from . import ytdlp

WAITING, RUNNING, PROCESSING, PAUSED, DONE, ERROR, CANCELLED = (
    "waiting", "running", "processing", "paused", "done", "error", "cancelled")
ACTIVE = (RUNNING, PROCESSING, PAUSED)
FINISHED = (DONE, ERROR, CANCELLED)
WORK_PREFIX = ".phemios-"
_ids = itertools.count(1)


def place_new(src: str, folder: str) -> str:
    """Pose `src` dans `folder` sous son nom, ou « nom (2).ext » s'il est pris ; jamais d'écrasement (lien dur
    puis retrait de l'original ; repli renommage là où les liens durs n'existent pas : FAT, exFAT)."""
    name = os.path.basename(src)
    stem, ext = os.path.splitext(name)
    for n in range(1, 1000):
        target = os.path.join(folder, name if n == 1 else f"{stem} ({n}){ext}")
        try:
            os.link(src, target)
            os.unlink(src)
            return target
        except FileExistsError:
            continue
        except OSError:
            if os.path.lexists(target):
                continue
            os.rename(src, target)
            return target
    raise OSError("no free name")


def sweep_workdirs(folders: list[str], older_than: float = 86400):
    """Dossiers de travail laissés par un arrêt brutal (> 1 jour) : retirés au démarrage."""
    now = time.time()
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for n in names:
            p = os.path.join(folder, n)
            if n.startswith(WORK_PREFIX) and os.path.isdir(p) and not os.path.islink(p):
                try:
                    if now - os.stat(p).st_mtime > older_than:
                        shutil.rmtree(p, ignore_errors=True)
                except OSError:
                    pass


class Job:
    def __init__(self, url: str, title: str, dest: str, opts: ytdlp.Options, thumbnail: str = "",
                 uploader: str = "", duration: float = 0.0):
        self.id = next(_ids)
        self.url, self.title, self.dest, self.opts = url, title, dest, opts
        self.thumbnail, self.uploader, self.duration = thumbnail, uploader, duration
        self.state = WAITING
        self.progress = ytdlp.Progress()
        self.stream = 0                 # flux en cours (vidéo puis audio : deux téléchargements à la suite)
        self.files: list[str] = []      # fichiers rangés
        self.error = ""
        self.proc: Optional[subprocess.Popen] = None
        self.workdir = ""
        self.on_change: Callable[["Job"], None] = lambda j: None
        self.on_done: Callable[["Job"], None] = lambda j: None
        self._lock = threading.Lock()
        self._cancel = False
        self._log: list[str] = []

    @property
    def fraction(self) -> float:
        if self.state == DONE:
            return 1.0
        return self.progress.fraction

    def start(self):
        cmd = ytdlp.program()
        if cmd is None:
            self._finish(ERROR, "missing")
            return
        try:
            os.makedirs(self.dest, exist_ok=True)
            self.workdir = tempfile.mkdtemp(prefix=WORK_PREFIX, dir=self.dest)
        except OSError as e:
            self._finish(ERROR, str(e))
            return
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        try:
            self.proc = subprocess.Popen(cmd + ytdlp.download_args(self.opts, self.url, self.workdir),
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         text=True, errors="replace", bufsize=1, env=env, cwd=self.workdir,
                                         start_new_session=True)
        except OSError as e:
            self._cleanup()
            self._finish(ERROR, str(e))
            return
        self.state = RUNNING
        self.on_change(self)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        printed: list[str] = []
        last = 0.0
        for line in self.proc.stdout:
            line = line.rstrip("\n")
            p = ytdlp.parse_progress(line)
            if p is not None:
                if p.status == "finished":
                    self.stream += 1
                self.progress = p
                now = time.monotonic()
                if now - last > 0.25 or p.status == "finished":
                    last = now
                    self.on_change(self)
                continue
            if line.startswith(ytdlp.FILE_MARK):
                printed.append(line[len(ytdlp.FILE_MARK):])
                continue
            if (line.startswith(ytdlp.STAGE_MARK) or ytdlp.is_postprocess(line)) and self.state == RUNNING:
                self.state = PROCESSING
                self.on_change(self)
            self._log.append(line)
            del self._log[:-40]
        code = self.proc.wait()
        self.proc.stdout.close()
        if self._cancel:
            self._cleanup()
            self._finish(CANCELLED)
            return
        if code != 0:
            self._cleanup()
            self._finish(ERROR, ytdlp.last_error("\n".join(self._log)) or f"yt-dlp: {code}")
            return
        try:
            for path in printed:
                if os.path.isfile(path) and os.path.dirname(os.path.abspath(path)) == os.path.abspath(self.workdir):
                    self.files.append(place_new(path, self.dest))
        except OSError as e:
            self._cleanup()
            self._finish(ERROR, str(e))
            return
        self._cleanup()
        if not self.files:
            self._finish(ERROR, ytdlp.last_error("\n".join(self._log)) or "no file")
            return
        self._finish(DONE)

    def _cleanup(self):
        if self.workdir and os.path.isdir(self.workdir):
            shutil.rmtree(self.workdir, ignore_errors=True)

    def _finish(self, state: str, error: str = ""):
        self.state, self.error = state, error
        self.proc = None
        self.on_change(self)
        self.on_done(self)

    def _signal(self, sig) -> bool:
        proc = self.proc
        if proc is None:
            return False
        try:
            os.killpg(proc.pid, sig)
            return True
        except (ProcessLookupError, PermissionError):
            return False

    def pause(self):
        if self.state in (RUNNING, PROCESSING) and self._signal(signal.SIGSTOP):
            self._before_pause = self.state
            self.state = PAUSED
            self.on_change(self)

    def resume(self):
        if self.state == PAUSED and self._signal(signal.SIGCONT):
            self.state = getattr(self, "_before_pause", RUNNING)
            self.on_change(self)

    def cancel(self):
        if self.state == WAITING:
            self._finish(CANCELLED)
            return
        if self.state not in ACTIVE:
            return
        self._cancel = True
        self._signal(signal.SIGCONT)
        self._signal(signal.SIGTERM)

        def kill_later(proc=self.proc):
            time.sleep(5)
            if proc is not None and proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
        threading.Thread(target=kill_later, daemon=True).start()


class Queue:
    """Lance les téléchargements en attente, `parallel()` à la fois, dans l'ordre d'arrivée."""

    def __init__(self, parallel: Callable[[], int] = lambda: 2):
        self.jobs: list[Job] = []
        self.parallel = parallel
        self.lock = threading.RLock()
        self.on_change: Callable[[Job], None] = lambda j: None
        self.on_finished: Callable[[Job], None] = lambda j: None

    def add(self, job: Job):
        job.on_change = lambda j: self.on_change(j)
        job.on_done = self._done
        with self.lock:
            self.jobs.append(job)
        self.on_change(job)
        self.schedule()

    def _done(self, job: Job):
        self.on_finished(job)
        self.schedule()

    def running(self) -> list[Job]:
        return [j for j in self.jobs if j.state in ACTIVE]

    def schedule(self):
        with self.lock:
            free = max(1, int(self.parallel())) - len([j for j in self.jobs if j.state in (RUNNING, PROCESSING)])
            starting = [j for j in self.jobs if j.state == WAITING][:max(0, free)]
            for j in starting:
                j.state = RUNNING           # réservé avant le démarrage (deux appels rapprochés)
        for j in starting:
            j.start()

    def remove_finished(self):
        with self.lock:
            self.jobs = [j for j in self.jobs if j.state not in FINISHED]

    def busy(self) -> bool:
        return any(j.state in (WAITING, RUNNING, PROCESSING) for j in self.jobs)

    def cancel_all(self):
        for j in list(self.jobs):
            j.cancel()
