"""Offline transcription contracts. Model-dependent checks use the same public CLI separately."""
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
from listen import subtitles
import media_io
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

    def test_platform_priority_and_private_network_config(self):
        jar = self.root / "jar"
        jar.write_text("cookie")
        cfg = self.root / "net.json"
        cfg.write_text(json.dumps(dict(cookiesFile=str(jar), proxy="proxy-value", engine="ignored")))
        args = transcribe.parse_args(["https://example.invalid/a?token=private", "--out", str(self.root / "url"),
                                      "--network-config", str(cfg)])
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
