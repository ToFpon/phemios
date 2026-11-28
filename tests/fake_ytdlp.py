#!/usr/bin/env python3
"""Faux yt-dlp (tests, captures) : mêmes sorties que le vrai pour ce que Phémios lit — `--version`, `-J` (vidéo ou
liste de lecture), téléchargement (lignes de progression du modèle « PHEMIOS … », « [Merger] », chemin final par
« PHEMIOS-FILE … »). Liens : https://example.test/watch?v=ID (vidéo), …/playlist (3 vidéos), …/broken (erreur) ;
un ID contenant « slow » avance lentement (pause, annulation), « fail » échoue en route.
FAKE_YTDLP_LOG : fichier où chaque appel est noté (une ligne JSON)."""

import json
import os
import re
import sys
import time

TITLES = {"aurore": "L'aurore aux doigts de rose", "chant": "Le chant de Phémios", "mer": "La mer vineuse",
          "slow2": "Le chant de Phémios", "slow": "Une très longue épopée", "fail": "Un chant interrompu"}


def log(args):
    path = os.environ.get("FAKE_YTDLP_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(args) + "\n")


def vid(url):
    m = re.search(r"[?&]v=([^&]+)", url)
    return m.group(1) if m else "x"


def title_of(i):
    for k, t in TITLES.items():
        if k in i:
            return t
    return f"Vidéo {i}"


def video_json(url):
    i = vid(url)
    return {"_type": "video", "id": i, "title": title_of(i), "uploader": "Aède d'Ithaque", "duration": 245,
            "webpage_url": url, "extractor_key": "Example", "thumbnail": thumb(i)}


def thumb(i):
    base = os.environ.get("FAKE_THUMB_BASE")
    if not base:
        return ""
    return f"{base}/{next((k for k in TITLES if k in i), 'aurore')}.jpg"


def main(argv):
    log(argv)
    if "--version" in argv:
        print("2026.11.23")
        return 0
    url = argv[argv.index("--") + 1] if "--" in argv else argv[-1]
    if "broken" in url:
        print("ERROR: [generic] Unsupported URL: " + url, file=sys.stderr)
        return 1
    if "-J" in argv:
        if "playlist" in url:
            entries = [{"_type": "url", "ie_key": "Example", "id": k, "title": title_of(k),
                        "url": f"https://example.test/watch?v={k}", "duration": 120 + n,
                        "thumbnails": [{"url": thumb(k)}] if thumb(k) else []}
                       for n, k in enumerate(("aurore", "chant", "mer"))]
            print(json.dumps({"_type": "playlist", "id": "pl", "title": "Chants de l'Odyssée",
                              "uploader": "Aède d'Ithaque", "entries": entries, "webpage_url": url}))
        else:
            print(json.dumps(video_json(url)))
        return 0
    work = argv[argv.index("-P") + 1]
    i = vid(url)
    audio = "-x" in argv
    ext = argv[argv.index("--audio-format") + 1] if audio else "mp4"
    delay = 0.4 if "slow" in i else float(os.environ.get("FAKE_YTDLP_DELAY", "0.02"))
    streams = 1 if audio else 2
    total = 1_000_000
    for s in range(streams):
        for k in range(1, 11):
            time.sleep(delay)
            done = total * k // 10
            status = "finished" if k == 10 else "downloading"
            print(f"PHEMIOS {status} {done} {total} NA {250000.5} {10 - k}", flush=True)
            if "fail" in i and k == 5:
                print("ERROR: [download] Got error: HTTP Error 403: Forbidden", flush=True)
                return 1
    print("PHEMIOS-STAGE", flush=True)
    name = re.sub(r"[/]", "_", title_of(i))[:180] + "." + ext
    path = os.path.join(work, name)
    with open(path, "wb") as fh:
        fh.write(b"\x00" * 1024)
    with open(os.path.join(work, "reste.webp"), "wb") as fh:          # fichier intermédiaire, jamais rangé
        fh.write(b"x")
    print("PHEMIOS-FILE " + path, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
