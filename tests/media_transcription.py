"""Offline transcription contracts. Model-dependent checks use the same public CLI separately."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import numpy as np
from media_analysis_advanced import MediaCase, SCRIPTS
import acquire
import diarize
from listen import subtitles, whisper_cues
import media_io
import run
import speaker_models
import speaker_turns
import speech_engine
import transcribe


VTT = """WEBVTT

00:00:00.000 --> 00:00:00.400
test

00:00:00.500 --> 00:00:00.750
2026

00:00:01.100 --> 00:00:01.300
test
"""

LOGIN_WARNING = b"WARNING: [BiliBili] Subtitles are only available when logged in. Use --cookies\n"


class Transcript(MediaCase):
    def setUp(self):
        super().setUp()
        self.track = self.root / "captions.vtt"
        self.track.write_text(VTT, encoding="utf-8")

    def test_sidecar_no_uv_and_exports(self):
        # No ASR or even uv needed for subtitles.
        result = subprocess.run([sys.executable, SCRIPTS / "run.py", "--offline", "transcribe",
                                 self.track, "--out", "out/t", "--progress-file", "status.json"],
                                cwd=self.root, env={**os.environ, "PATH": ""}, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = subtitles(self.track)
        self.assertEqual(self.data("out/t.json")["cues"], expected)
        self.assertEqual(self.data("status.json")["stage"], "done")
        for fmt in ("vtt", "srt"):
            self.assertEqual(subtitles(self.root / f"out/t.{fmt}"), expected)
        self.assertIn("2026", (self.root / "out/t.md").read_text(encoding="utf-8"))
        self.cli("transcribe", self.track, "--out", "captions", error="overwrite")
        self.assertEqual(self.track.read_text(encoding="utf-8"), VTT)

    def test_embedded_selection_and_video_identity(self):
        subprocess.run(["ffmpeg", "-v", "error", "-threads", "1", "-filter_threads", "1",
                        "-f", "lavfi", "-i", "testsrc2=size=96x64:r=10:d=2", "-i", self.track,
                        "-map", "0:v", "-map", "1:s", "-c:v", "ffv1", "-threads", "1", "-c:s", "srt",
                        "-metadata:s:s:0", "language=eng", "demo.mkv"], cwd=self.root, check=True)
        self.cli("transcribe", "demo.mkv", "--sub-langs", "en", "--out", "sub")
        data = self.data("sub.json")
        self.assertEqual((data["language"], data["origin"], data["subtitle_stream"]), ("en", "embedded", 1))
        self.assertEqual(data["cues"], subtitles(self.track))
        self.cli("transcribe", "demo.mkv", "--mode", "subtitle", "--sub-langs", "zh", "--out", "zh",
                 error="no usable embedded")
        self.cli("transcribe", "demo.mkv", "--subtitle-stream", "0", "--out", "bad", error="no subtitle")
        self.cli("review", "demo.mkv", "--annotations", "sub.json", "--out", "review")
        self.assertEqual(len(self.data("review.json")["cues"]), 3)
        self.assertEqual(self.data("review.json")["cues"][0]["origin"], "embedded")
        (self.root / "copy.mkv").write_bytes((self.root / "demo.mkv").read_bytes())
        self.cli("review", "copy.mkv", "--annotations", "sub.json", "--out", "bad", error="source mismatch")

    def test_remote_cookie_opt_in(self):
        cfg = self.root / "net.json"
        cfg.write_text(json.dumps(dict(cookiesFile="unused", allowCookies=True, proxy="proxy-value")))
        argv = ["https://example.invalid/v", "--out", str(self.root / "out"), "--network-config", str(cfg)]
        args = transcribe.parse_args(argv)
        self.assertIsNone(args.cookies)
        with patch("acquire.shutil.which", return_value="yt-dlp"), patch("acquire.run_child", return_value=0) as child:
            for options in (["--write-subs"], ["-f", "bestaudio/best"]):
                acquire.download(args, self.root, options)
                cmd = child.call_args.args[0]
                self.assertIn("--ignore-config", cmd)
                self.assertNotIn("--cookies", cmd)
                self.assertNotIn("--cookies-from-browser", cmd)
                self.assertEqual(cmd[cmd.index("--proxy") + 1], "proxy-value")
        with self.assertRaisesRegex(ValueError, "--allow-cookies"):
            transcribe.parse_args([*argv, "--cookies", "direct"])
        granted = transcribe.parse_args([*argv, "--allow-cookies", "--cookies", "direct"])
        self.assertEqual(granted.cookies, Path("direct"))
        self.assertIsNone(transcribe.parse_args(argv).cookies)

    def test_platform_priority_and_private_network_config(self):
        jar = self.root / "jar"
        jar.write_text("cookie")
        cfg = self.root / "net.json"
        cfg.write_text(json.dumps(dict(cookiesFile=str(jar), proxy="proxy-value", engine="ignored")))
        args = transcribe.parse_args(["https://example.invalid/a?token=private", "--out", str(self.root / "url"),
                                      "--allow-cookies", "--network-config", str(cfg)])
        def fake(cmd, **kwargs):
            self.assertTrue({"--skip-download", "--write-subs", "--write-auto-subs"}.issubset(cmd))
            self.assertEqual(cmd[cmd.index("--proxy")+1], "proxy-value")
            copied = Path(cmd[cmd.index("--cookies")+1])
            self.assertNotEqual(copied, jar)
            copied.write_text("changed")
            template = cmd[cmd.index("-o")+1]
            Path(template.replace("%(ext)s", "ai-zh.srt")).write_text(VTT)
            return 0
        with patch("acquire.shutil.which", return_value="yt-dlp"), patch("acquire.run_child", side_effect=fake):
            transcribe.execute(args, self.fail)
        data = self.data("url.json")
        self.assertEqual(data["origin"], "platform")
        self.assertNotIn("private", json.dumps(data))
        self.assertNotIn("proxy-value", json.dumps(data))
        self.assertEqual(jar.read_text(), "cookie")
        self.cli("run", "--offline", "transcribe", args.source, "--out", "bad", error="offline mode")
        args.out = str(self.root / "fallback")
        with patch("transcribe.platform", side_effect=acquire.Unavailable("none")), \
                patch("transcribe.speech", return_value=dict(kind="speech", origin="asr", cues=[], checks=[])) as asr:
            transcribe.execute(args, None)
            asr.assert_called_once()
            args.out = str(self.root / "missing")
            args.mode = "subtitle"
            with self.assertRaises(acquire.Unavailable):
                transcribe.execute(args, None)
            asr.assert_called_once()

    def test_subtitle_login_stops_before_asr_and_keeps_logs_private(self):
        for mode, code in (("auto", 0), ("subtitle", 1)):
            status = self.root / f"{mode}-status.json"
            argv = ["https://example.invalid/v?token=private", "--mode", mode, "--out", str(self.root / mode),
                    "--progress-file", str(status)]
            with self.subTest(mode=mode), patch("acquire.shutil.which", return_value="yt-dlp"), \
                    patch("acquire.subprocess.Popen") as launch, \
                    patch("transcribe.speech", side_effect=AssertionError("unexpected ASR")), \
                    patch("sys.stderr", new_callable=io.StringIO) as errors:
                proc = launch.return_value.__enter__.return_value
                proc.communicate.return_value = (None, b"private downloader log\n" + LOGIN_WARNING)
                proc.returncode = code
                self.assertEqual(transcribe.main(argv), 1)
                self.assertNotIn("--no-warnings", launch.call_args.args[0])
                self.assertEqual(launch.call_args.kwargs["stderr"], subprocess.PIPE)
                for hint in ("login", "--allow-cookies", "--cookies", "--network-config", "--mode asr"):
                    self.assertIn(hint, errors.getvalue())
                self.assertNotIn("private", errors.getvalue() + status.read_text())
                progress = self.data(status)
                self.assertEqual((progress["stage"], progress["note"]), ("failed", "subtitle_login_required"))
                self.assertFalse((self.root / f"{mode}.json").exists())

    def test_other_warnings_and_usable_tracks(self):
        args = transcribe.parse_args(["https://example.invalid/v", "--out", str(self.root / "out")])
        with patch("acquire.shutil.which", return_value="yt-dlp"), patch("acquire.subprocess.Popen") as launch:
            proc = launch.return_value.__enter__.return_value
            proc.returncode = 0
            proc.communicate.return_value = (None, b"WARNING: [BiliBili] Missing premium formats. Use --cookies\n")
            with patch("transcribe.speech", return_value={"origin": "asr"}) as speech:
                self.assertEqual(transcribe.collect(args, None, None, None)["origin"], "asr")
                speech.assert_called_once()
            proc.communicate.return_value = (None, LOGIN_WARNING)
            (self.root / "sub.zh.vtt").write_text(VTT, encoding="utf-8")
            self.assertEqual(acquire.platform(args, self.root)["origin"], "platform")

    def test_unusable_captions_and_partial_download(self):
        args = transcribe.parse_args(["https://example.invalid/video", "--out", str(self.root / "captions-out")])
        bad = self.root / "sub.zh.vtt"
        bad.write_text("WEBVTT\n\n00:00.000 -->\nbroken", encoding="utf-8")
        (self.root / "sub.zh-Hans.vtt").write_text(VTT.replace("test", "<c>�</c>").replace("2026", "&nbsp;\u200b"), encoding="utf-8")
        (self.root / "sub.en.vtt").write_text(VTT.replace("2026", " "), encoding="utf-8")
        with patch("acquire.download", side_effect=acquire.Unavailable("another track failed")):
            data = acquire.platform(args, self.root)
        self.assertEqual(data["language"], "en")
        self.assertEqual([r["text"] for r in data["cues"]], ["test", "test"])
        self.cli("transcribe", bad, "--out", "bad", error="malformed")

    def test_preserve_existing_files_and_report_failure(self):
        old = self.root / "old.md"
        old.write_text("keep")
        self.cli("transcribe", self.track, "--out", "old", error="exists")
        for option in ([], ["--resume"]):
            self.cli("transcribe", self.track, "--out", "new", "--progress-file", old, *option, error="exists")
        self.assertEqual(old.read_text(), "keep")
        self.assertFalse((self.root / "old.json").exists())
        self.cli("transcribe", self.track, "--out", "bad", "--progress-file", "bad.json/status.json",
                 error="parent directory")
        self.assertFalse((self.root / "bad.json").exists())
        status = self.root / "progress.json"
        for exc, stage in [(RuntimeError(), "failed"), (KeyboardInterrupt(), "cancelled")]:
            args = transcribe.parse_args(["https://example.invalid/v", "--out", str(self.root / "job"),
                                          "--progress-file", str(status), "--resume"])
            with patch("transcribe.platform", side_effect=exc), self.assertRaises(type(exc)):
                transcribe.execute(args, None)
            progress = self.data(status)
            self.assertEqual(progress["stage"], stage)
            self.assertEqual(progress["done"], progress["total"])
        self.cli("transcribe", self.track, "--out", "other", "--progress-file", status, "--resume", error="exists")

    def test_exclusive_publication_and_rollback(self):
        paths = {fmt: self.root / ("race." + fmt) for fmt in ("json", "md", "srt", "vtt")}
        paths["json"].write_text("earlier job")
        with self.assertRaises(FileExistsError):
            transcribe.export(dict(origin="sidecar", cues=subtitles(self.track)), paths)
        self.assertEqual(paths["json"].read_text(), "earlier job")
        self.assertFalse(any(paths[fmt].exists() for fmt in ("md", "srt", "vtt")))
        args = transcribe.parse_args([str(self.track), "--out", "new", "--progress-file", str(self.root / "p")])
        with patch("media_io.json.dump", side_effect=OSError("disk full")), self.assertRaises(OSError):
            transcribe.begin_progress(args)
        self.assertFalse(args.progress_file.exists())
        with patch("media_io.os.link", side_effect=OSError(1, "no links")):
            media_io.save_json(args.progress_file, {"ok": True}, exclusive=True)
            with self.assertRaises(FileExistsError):
                media_io.save_json(args.progress_file, {"ok": False}, exclusive=True)
        self.assertTrue(self.data(args.progress_file)["ok"])

    def test_untrusted_markdown(self):
        text = "![image](https://example.invalid/image) <img src=x>"
        self.track.write_text(VTT.replace("2026", text), encoding="utf-8")
        self.cli("transcribe", self.track, "--out", "text")
        self.assertEqual(self.data("text.json")["cues"][1]["text"], text)
        self.assertNotIn(text, (self.root / "text.md").read_text(encoding="utf-8"))

    def test_sensevoice_options(self):
        for flag, value in [("--device", "cuda"), ("--language", "fr")]:
            self.cli("transcribe", "a.wav", "--engine", "sensevoice", flag, value, "--out", "bad", error="SenseVoice")

    def test_asr_syncs_selected_extras_once_in_shared_environment(self):
        python = self.root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        python.parent.mkdir(parents=True)
        python.touch()

        def worker(cmd, payload, env):
            self.assertEqual(cmd[0], str(python))
            self.assertEqual(env["UV_PROJECT_ENVIRONMENT"], str(python.parent.parent))
            result = dict(source_id="sample", turns=[], speaker_count=0, requested_speakers=None,
                          min_speakers=None, cues=[], checks=[])
            Path(json.loads(payload)["result"]).write_text(json.dumps(result))
            return 0

        for engine, extra in (("whisper", "speech"), ("sensevoice", "sensevoice")):
            for diarize in (False, True):
                flags = ["--diarize"] if diarize else []
                args = transcribe.parse_args(["sample.wav", "--out", "out", "--engine", engine, "--offline", *flags])
                with self.subTest(engine=engine, diarize=diarize), \
                        patch.object(run, "ROOT", self.root), patch("run.shutil.which", return_value="uv"), \
                        patch("run.subprocess.run") as sync, patch("transcribe.Source"), \
                        patch("transcribe.model_path", return_value="model"), \
                        patch("transcribe.run_child", side_effect=worker) as child:
                    sync.return_value.returncode = 0
                    transcribe.speech(args, self.root, self.root / "checkpoint", run.prepare)
                    sync.assert_called_once()
                    cmd = sync.call_args.args[0]
                    self.assertEqual(cmd[cmd.index("--project") + 1], str(self.root))
                    self.assertIn("--offline", cmd)
                    self.assertIn("--inexact", cmd)
                    self.assertNotIn("--all-extras", cmd)
                    self.assertNotIn("--no-cache", cmd)
                    self.assertEqual("--no-build" in cmd, engine == "whisper")
                    self.assertEqual([cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--extra"],
                                     [extra, "diarization"] if diarize else [extra])
                    self.assertEqual(child.call_count, 2 if diarize else 1)

    def test_uv_cache_depends_on_install_location(self):
        python = self.root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        python.parent.mkdir(parents=True)
        python.touch()
        with patch.object(run, "ROOT", self.root), patch("run.shutil.which", return_value="uv"), \
                patch("run.subprocess.run") as sync:
            sync.return_value.returncode = 0
            run.prepare(())
            self.assertNotIn("--no-cache", sync.call_args.args[0])

        home = self.root / "home"
        root = home / ".agents" / "skills" / "media-analysis"
        python = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        python.parent.mkdir(parents=True)
        python.touch()
        with patch.dict(os.environ, HOME=str(home), USERPROFILE=str(home)), \
                patch.object(run, "ROOT", root), patch("run.shutil.which", return_value="uv"), \
                patch("run.subprocess.run") as sync:
            sync.return_value.returncode = 0
            run.prepare(())
            self.assertIn("--no-cache", sync.call_args.args[0])

    def test_model_root_depends_on_install_location(self):
        xdg = self.root / "xdg"
        home = self.root / "home"
        project = self.root / "proj" / ".agents" / "skills" / "media-analysis"
        global_root = home / ".agents" / "skills" / "media-analysis"
        env = {"HOME": str(home), "USERPROFILE": str(home), "XDG_CACHE_HOME": str(xdg),
               "MEDIA_ANALYSIS_MODELS": ""}
        shared = xdg / "media-analysis" / "models"
        with patch.dict(os.environ, env):
            self.assertEqual(media_io.model_root(project), shared)
            self.assertEqual(media_io.model_root(global_root), global_root / ".models")
            with patch.dict(os.environ, XDG_CACHE_HOME="relcache"):
                self.assertEqual(media_io.model_root(project), home / ".cache" / "media-analysis" / "models")
            override = self.root / "models"
            with patch.dict(os.environ, MEDIA_ANALYSIS_MODELS=str(override)):
                self.assertEqual(media_io.model_root(project), override.resolve())
        model = shared / "whisper"
        model.mkdir(parents=True)
        (model / "model.bin").write_text("x")
        with patch.dict(os.environ, env), patch.object(transcribe, "ROOT", project):
            self.assertEqual(Path(transcribe.model_path(None, "whisper", ["model.bin"])), model.resolve())
            args = transcribe.parse_args([str(self.track), "--out", str(shared / "whisper" / "tokenizer")])
            with self.assertRaisesRegex(ValueError, "outside model directories"):
                transcribe.execute(args, self.fail)
        with patch.dict(os.environ, env), patch.object(speaker_models, "ROOT", project):
            self.assertEqual(speaker_models.default_dir(), shared / "diarization")
        with patch.dict(os.environ, env), patch.object(speaker_models, "ROOT", global_root):
            self.assertEqual(speaker_models.default_dir(), global_root / ".models" / "diarization")

    def test_speaker_options_and_explicit_models(self):
        for flags in [("--diarize", "--mode", "subtitle"), ("--speakers", "0"), ("--min-speakers", "27"),
                      ("--speakers", "2", "--max-speakers", "2"), ("--min-speakers", "3", "--max-speakers", "2")]:
            self.cli("transcribe", self.track, "--out", "bad", *flags, error="error:")
        for flags in [("--diarize",), ("--max-speakers", "4"), ("--speakers", "3")]:
            args = transcribe.parse_args(["https://example.invalid/v", "--out", "t", *flags])
            self.assertTrue(args.diarize)
            self.assertEqual(args.mode, "asr")
        self.cli("transcribe", self.track, "--out", "bad", "--diarize", error="do not contain media")
        self.cli("run", "--offline", "transcribe", self.track, "--out", "ordinary")
        self.assertNotIn("diarization", self.data("ordinary.json"))
        with patch("speaker_models.urlopen", side_effect=AssertionError("unexpected network")):
            with self.assertRaises(ValueError):
                speaker_models.install(self.root, check=True)
            model = self.root / "campplus.onnx"
            model.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                speaker_models.install(self.root)
            self.assertEqual(model.read_bytes(), b"keep")

    def test_speaker_timeline_and_global_identity(self):
        # Local output slots are permuted across far-apart blocks.
        windows = []
        for i, name in enumerate((0, 1, 2, 0, 2, 1)):
            slot = (i + 1) % 3 if i < 3 else i % 3
            active = np.zeros((150, 3), dtype=bool)
            active[:120, slot] = True
            active[100:120, (slot + 1) % 3] = True
            profiles = [None] * 3
            profiles[slot] = (2., np.eye(3)[name])
            windows.append((i * 500, active, profiles))
        for low, high in ((1, 26), (3, 3)):
            centers = diarize.centroids(windows, low, high)
            turns = diarize.timeline(windows, 3000, centers, 4, 64)
            self.assertEqual([t["speaker"] for t in turns if not t["overlap"]], list("ABCACB"))
            self.assertEqual(sum(t["overlap"] for t in turns), 6)
            self.assertEqual(turns[0]["start_s"], 4)
            self.assertTrue(all(t["speaker"] is None for t in turns if t["overlap"]))
        self.assertEqual(len(diarize.centroids(windows, 1, 2)), 2)
        self.assertIsNone(diarize.centroids([], 3, 3))
        self.assertEqual(diarize.timeline([], 500, None, 1, 11), [])
        self.assertEqual(len(diarize.centroids(windows[:1], 3, 3)), 1)

    def test_short_second_speaker_and_periodic_long_recordings(self):
        a, b, c = np.eye(3)
        a2 = np.cos(.05)*a + np.sin(.05)*c
        first = np.zeros((500, 3), dtype=bool)
        first[:, 0] = True
        last = first.copy()
        last[450:, :2] = [False, True]
        windows = [(0, first, [(10, a), None, None]), (200, last, [(9, a2), (1, b), None])]
        for high in (2, 26):
            centers = diarize.centroids(windows, 2, high)
            turns = diarize.timeline(windows, 700, centers, 0, 14)
            self.assertEqual([(t["speaker"], t["end_s"]) for t in turns], [("A", 13), ("B", 14)])
        similar = [(0, first, [(10, a), None, None]), (200, first, [(10, a2), None, None])]
        self.assertEqual(len(diarize.centroids(similar, 2, 2)), 1)
        # Separable by average linkage, yet all votes tie within the score margin.
        x, y, z, w = np.eye(4)
        u, v = np.cos(.12), np.sin(.12)
        close = [u*(u*x + v*y) + v*z, u*(u*x + v*y) - v*z,
                 u*(u*x - v*y) + v*w, u*(u*x - v*y) - v*w]
        uncertain = [(i*200, first, [(10, vec), None, None]) for i, vec in enumerate(close)]
        centers = diarize.centroids(uncertain, 2, 2)
        self.assertEqual([r["speaker"] for r in diarize.timeline(uncertain, 1100, centers, 0, 22)], ["A"])
        periodic = [(i*200, first, [(6, a), (4, b), None]) for i in range(1601)]
        for count in (1599, 1600, 1601):
            self.assertEqual(len(diarize.centroids(periodic[:count], 1, 26)), 2)

    def test_gaps_are_not_speaker_evidence(self):
        active = np.zeros((100, 3), dtype=bool)
        active[:, 0] = True
        center = np.eye(3)[:1]
        windows = [(0, active, [(2, center[0]), None, None])]
        gaps = [[.9, 1]]
        turns = diarize.timeline(windows, 100, center, 0, 2, gaps)
        self.assertEqual([(r["start_s"], r["end_s"]) for r in turns], [(0, .9), (1, 2)])
        self.assertEqual(speaker_turns.owner(turns, .9, 1), (None, False))
        words = [dict(start_s=a, end_s=b, text=t) for a, b, t in
                 [(0, .9, "One"), (.9, .9, "!"), (.9, 1, " fake"), (1, 2, " two")]]
        cue = dict(start_s=0, end_s=2, words=words, text="One! fake two", overlap_gap=True)
        data = dict(source_id="x", cues=[cue], checks=[], gaps_s=gaps)
        analysis = dict(source_id="x", turns=turns, speaker_count=1, requested_speakers=None, min_speakers=None)
        rows = speaker_turns.assign(data, analysis)["cues"]
        self.assertEqual([r["text"] for r in rows], ["One!", " two"])
        self.assertTrue(all("overlap_gap" not in r for r in rows))
        self.assertNotIn("fake", "".join(transcribe.render(data, "srt")))

    def test_sensevoice_respects_unknown_regions_and_offset(self):
        def turn(a, b, name):
            return dict(start_s=a, end_s=b, speaker=name, overlap=False)
        for name in ("A", "B"):
            turns = [turn(100,104,"A"), turn(104,106,None), turn(106,110,name)]
            self.assertEqual(list(speaker_turns.split_phrases([[0,10]], 100, turns)), [(0,4),(4,6),(6,10)])
        turns = [turn(12,12.2,"A"),turn(12.2,13,"B")]
        self.assertEqual(len(list(speaker_turns.split_phrases([[0,1]], 12, turns))), 2)

    def test_word_at_vad_jump_does_not_move_to_previous_speaker(self):
        turns = [dict(start_s=0, end_s=1, speaker="A", overlap=False),
                 dict(start_s=3.95, end_s=5, speaker="B", overlap=False)]
        words = [dict(start_s=a, end_s=b, text=t) for a, b, t in
                 [(0, 1, "Yes"), (4, 4, " No"), (4, 5, " thanks")]]
        rows = speaker_turns.label_cue(dict(start_s=0, end_s=5, words=words, text="Yes No thanks"), turns)
        self.assertEqual([(r["speaker"],r["start_s"],r["text"]) for r in rows],
                         [("A", 0, "Yes"), ("B", 4, " No thanks")])

    def test_word_boundaries_unknown_and_all_exports(self):
        from types import SimpleNamespace as Obj
        segment = Obj(start=0, end=2, text=" Hello! Yes. Uh", no_speech_prob=0,
                      words=[Obj(start=0, end=.8, word=" Hello"), Obj(start=.8, end=.8, word="!"),
                             Obj(start=.8, end=1.6, word=" Yes."), Obj(start=1.6, end=2., word=" Uh")])
        def recognize(x, **opts):
            self.assertTrue(opts["word_timestamps"])
            return [segment], Obj(language="en")
        result = whisper_cues(Obj(transcribe=recognize), np.ones(32000), None, 12, word_times=True)
        result.update(source_id="demo", checks=[], origin="asr")
        turns = [dict(start_s=12, end_s=12.8, speaker="A", overlap=False),
                 dict(start_s=12.8, end_s=13.6, speaker="B", overlap=False),
                 dict(start_s=13.6, end_s=14, speaker=None, overlap=True)]
        info = dict(source_id="demo", speaker_count=2, requested_speakers=3, min_speakers=None, turns=turns)
        with self.assertRaisesRegex(ValueError, "source mismatch"):
            speaker_turns.assign(result, dict(info, source_id="other"))
        data = speaker_turns.assign(result, info)
        self.assertEqual([c["speaker"] for c in data["cues"]], ["A", "B", None])
        self.assertEqual("".join(c["text"] for c in data["cues"]), segment.text)
        self.assertEqual(data["cues"][1]["start_s"], 12.8)
        self.assertIn("insufficient_speaker_evidence", data["checks"])
        self.assertIn("overlapping_speech", data["checks"])
        for fmt in ("md", "srt", "vtt"):
            text = "".join(transcribe.render(data, fmt))
            hello = r"A：Hello\!" if fmt == "md" else "A：Hello!"
            for s in (hello, "B：Yes.", "?（重叠）：Uh"):
                self.assertIn(s, text)
        np.testing.assert_allclose(list(speaker_turns.split_phrases([[0, 2]], 12, turns)),
                                   [(0, .8), (.8, 1.6), (1.6, 2)])
        self.assertEqual(speaker_turns.owner(turns, 16, 17), (None, False))

    @patch("speech_engine.version", return_value="fixture")
    def test_speaker_resume_rejects_plain_checkpoint(self, _):
        job = self.job(np.zeros(16000))
        speech_engine.transcribe(job)
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            speech_engine.transcribe(dict(job, resume=True, diarize=True))

    def test_readability_preserves_turns_and_raw_cues(self):
        rows = [dict(speaker=name, start_s=i / 2, end_s=(i + 1) / 2, text=text, overlap=False)
                for i, (name, text) in enumerate([("A", "So"), ("A", " a lot"), ("B", "Yes"), (None, "Oh")])]
        result = list(speaker_turns.readable_cues(rows))
        self.assertEqual([(r["speaker"], r["text"]) for r in result], [("A", "So a lot"), ("B", "Yes"), (None, "Oh")])
        self.assertEqual(result[0]["end_s"], 1)
        self.assertEqual(rows[0]["end_s"], .5)

    def test_window_and_validation(self):
        self.cli("transcribe", self.track, "--start", ".4", "--end", ".7", "--out", "r")
        report = self.data("r.json")
        self.assertEqual([c["text"] for c in report["cues"]], ["2026"])
        self.assertIn("partial_cue_at_boundary", report["checks"])
        for flag, value in [("--chunk-seconds", "0"), ("--max-seg-s", "0"),
                            ("--start", "nan"), ("--channel", "all"), ("--sub-langs", ".*")]:
            self.cli("transcribe", self.track, "--out", "bad", flag, value, error="error:" if flag != "--start" else "finite")

    def test_vad_join_and_split(self):
        self.assertEqual(speech_engine.utterances([[0, 500], [800, 1200], [3200, 7500]], 7, 800, 2),
                         [[0, 1.2], [3.2, 5.2], [5.2, 7]])
        self.assertEqual(speech_engine.utterances([], 4, 0, 2), [])
        with self.assertRaises(ValueError):
            speech_engine.utterances([[0, 500]], 1, 0, 0)

    def job(self, x):
        self.stereo(x, x)
        model = self.root / "model"
        model.mkdir()
        return dict(path=str(self.root / "a.wav"), start=0, end=None, language="auto", audio_stream=None,
                    engine="whisper", threads=1, channel="mix", gap_ms=800, max_seg_s=30, device="cpu",
                    chunk_seconds=5, model=str(model), vad_model=None, remote=False, resume=False,
                    checkpoint=str(self.root / "part.json"))

    @patch("speech_engine.version", return_value="fixture")
    def test_interruption_resume_and_validation(self, _):
        job = self.job(np.full(16 * 16000, .2))
        calls = []
        def simulate(samples, start):
            if len(calls) == 1 and not job["resume"]:
                raise KeyboardInterrupt
            calls.append(start)
            return [dict(start_s=start, end_s=start+len(samples)/16000, text=str(start))], "zh"
        with patch("speech_engine.recognizer", return_value=simulate):
            with self.assertRaises(KeyboardInterrupt):
                speech_engine.transcribe(job)
            job["resume"] = True
            with self.assertRaisesRegex(ValueError, "checkpoint"):
                speech_engine.transcribe(dict(job, channel=0))
            result = speech_engine.transcribe(job)
            self.assertEqual(calls, [0, 5, 10])
            self.assertEqual([r["end_s"] for r in result["cues"]], [5, 10, 16])
            self.assertEqual(result["hard_cuts_s"], [5, 10])
            self.assertEqual(result["language"], "zh")
            self.assertEqual(speech_engine.transcribe(job), result)
            self.assertEqual(len(calls), 3)

    @patch("speech_engine.version", return_value="fixture")
    def test_initial_checkpoint_failure_and_retry(self, _):
        job = self.job(np.zeros(16000))
        with patch("media_io.json.dump", side_effect=OSError("disk full")), self.assertRaises(OSError):
            speech_engine.transcribe(job)
        self.assertFalse(Path(job["checkpoint"]).exists())
        result = speech_engine.transcribe(dict(job, resume=True))
        self.assertTrue(result["no_speech"])
        self.assertEqual(speech_engine.transcribe(dict(job, resume=True)), result)

    @patch("speech_engine.version", return_value="fixture")
    def test_language_per_chunk(self, _):
        job = self.job(np.full(13 * 16000, .2))
        def simulate(samples, start):
            return [dict(start_s=start, end_s=start+1, text="x")], "en" if start == 0 else "zh"
        with patch("speech_engine.recognizer", return_value=simulate):
            report = speech_engine.transcribe(job)
            self.assertEqual(report["language"], "mul")
            self.assertEqual([r["language"] for r in report["cues"]], ["en", "zh", "zh"])
            mismatch = speech_engine.transcribe(dict(job, end=3, language="zh", checkpoint=self.root / "en.json"))
            self.assertEqual(mismatch["language"], "en")
            self.assertIn("language_mismatch", mismatch["checks"])

    @patch("speech_engine.version", return_value="fixture")
    def test_no_samples_across_chunks(self, _):
        job = self.job(np.zeros(16000))
        subprocess.run(["ffmpeg", "-v", "error", "-threads", "1", "-filter_threads", "1",
                        "-f", "lavfi", "-i", "sine=frequency=450:sample_rate=16000:duration=21",
                        "-af", "aselect='lt(t,2)+gt(t,18)'", "-c:a", "pcm_s16le", "gap.mkv"],
                       cwd=self.root, check=True)
        for chunk in (5, 90):
            with self.assertRaisesRegex(ValueError, "no audio samples"):
                speech_engine.transcribe(dict(job, path=str(self.root / "gap.mkv"), start=4, end=17,
                                              chunk_seconds=chunk))
            self.assertFalse(Path(job["checkpoint"]).exists())

    @patch("speech_engine.version", return_value="fixture")
    def test_long_silence(self, _):
        job = self.job(np.zeros(121 * 16000))
        with patch("speech_engine.recognizer", side_effect=AssertionError("unexpected model load")):
            data = speech_engine.transcribe(dict(job, chunk_seconds=90))
        self.assertTrue(data["no_speech"])
        self.assertEqual(data["end_s"], 121)
        self.assertEqual(data["cues"], [])


if __name__ == "__main__":
    unittest.main()
