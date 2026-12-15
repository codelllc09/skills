"""End-to-end playback and evidence regressions. No network or external weights."""

import importlib.util
import subprocess
import unittest
import wave

import cv2 as cv
import numpy as np

from media_analysis_advanced import MediaCase
from listen import yamnet_windows
from media_io import Audio, Video


class Workflow(MediaCase):
    def mux(self):
        # A 500 ms cut followed by a 600 ms onset (400 ms stream delay, 200 ms silence).
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-threads",
                "1",
                "-filter_threads",
                "1",
                "-f",
                "lavfi",
                "-i",
                "color=black:s=96x64:r=10:d=1.6,drawbox=x=0:y=0:w=48:h=64:t=fill:color=white:enable='gte(t,0.5)'",
                "-itsoffset",
                "0.4",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=500:sample_rate=16000:duration=0.8,adelay=200:all=1",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=1600:sample_rate=16000:duration=1.6",
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-map",
                "2:a",
                "-map",
                "0:v",
                "-threads",
                "1",
                "-c:v",
                "ffv1",
                "-c:a",
                "pcm_s16le",
                "check.mkv",
            ],
            cwd=self.root,
            check=True,
        )

    def test_streams_and_clock(self):
        self.mux()
        self.cli("media_probe", "check.mkv", "--json", "probe.json")
        streams = self.data("probe.json")["streams"]
        self.assertEqual([r["offset_s"] for r in streams], [0, 0.4, 0, 0])
        for track, band in [("1", "db_250_750"), ("2", "db_1300_1900")]:
            self.cli(
                "audio_signal",
                "features",
                "check.mkv",
                "--audio-stream",
                track,
                "--bands",
                "250-750,1300-1900",
                "--out",
                "a",
            )
            data = self.data("a.json")
            power = data["channels"][0]["max_db"]
            self.assertEqual(max(power, key=power.get), band)
            if track == "1":
                self.assertAlmostEqual(data["channels"][0]["events"][0]["time"], 0.60, delta=0.009)
        args = ["check.mkv", "--start", "0", "--end", ".2", "--frames", "6", "--out", "clip.png"]
        self.cli("clip_view", *args, "--video-stream", "3", "--save-frames", "--crop", "7,3,25,30")
        result = self.data("clip.json")
        self.assertEqual([r["pts_s"] for r in result["frames"]], [0, 0.1])
        self.assertEqual(result["video_stream"], 3)
        self.assertIsNone(result["audio"])
        self.assertEqual(cv.imread(result["frames"][0]["path"]).shape[:2], (30, 25))
        self.cli("clip_view", *args, "--video-stream", "1", error="no video stream")
        self.cli("clip_view", *args, "--audio-stream", "2", "--channel", "0")
        with wave.open(str(self.root / "clip.wav")) as f:
            self.assertEqual(f.getnframes(), 3200)

    def encode(self, *args):
        subprocess.run(["ffmpeg", "-v", "error", "-threads", "1", "-filter_threads", "1", *args],
                       cwd=self.root, check=True, timeout=20)

    def test_fractional_page_boundaries(self):
        self.mux()
        opts = ["check.mkv", "--start", ".1", "--end", ".6", "--fps", "5",
                "--page-size", "1", "--no-audio"]
        self.cli("clip_view", *opts, "--out", "p1.png")
        self.cli("clip_view", *opts, "--resume", "p1.json", "--out", "p2.png")
        self.assertEqual(self.data("p1.json")["next_s"], .3)
        self.assertEqual(self.data("p2.json")["frames"][0]["pts_s"], .3)
        opts = ["check.mkv", "--page-seconds", ".1", "--end", ".4", "--no-audio", "--out", "r"]
        self.cli("review", *opts, "--start", ".2")
        self.assertEqual(self.data("r.json")["next_s"], .3)
        self.cli("review", *opts, "--start", ".3")
        self.assertEqual(self.data("r.json")["coarse_pts_s"], [.3])
        self.assertIsNone(self.data("r.json")["next_s"])

    def test_mpegts_fractional_origin(self):
        self.encode("-f", "lavfi", "-i", "testsrc2=size=96x64:rate=30:duration=1", "-threads", "1",
                    "-c:v", "mpeg2video", "-muxdelay", "0", "-output_ts_offset", "0.066667", "odd.ts")
        pts = [t for _, t, _ in Video(self.root/"odd.ts").frames(0, .1)]
        np.testing.assert_allclose(pts, [0, 1/30, 2/30], atol=1e-9)

    def test_display_transform(self):
        from media_io import display_transform
        matrix = "00000000: -65536 0 0\n00000001: 0 65536 0\n00000002: 0 0 1073741824"
        self.assertEqual(display_transform({"side_data_list": [{"displaymatrix": matrix}]}), (180, True))
        help_text = subprocess.check_output(["ffmpeg", "-hide_banner", "-h", "full"], stderr=subprocess.STDOUT)
        if b"-display_hflip" not in help_text:
            self.skipTest("ffmpeg cannot create reflected display matrices")
        self.encode("-f", "lavfi", "-i", "testsrc2=size=96x64:rate=10:duration=1",
                    "-threads", "1", "-c:v", "mpeg4", "src.mp4")
        self.encode("-display_rotation", "90", "-display_hflip", "-i", "src.mp4", "-c", "copy", "flip.mp4")
        src = next(Video(self.root/"src.mp4").frames())[2]
        transformed = next(Video(self.root/"flip.mp4", crop=(1, 4, 30, 50)).frames())[2]
        np.testing.assert_array_equal(transformed, np.rot90(src)[:, ::-1][4:54, 1:31])

    def test_protect_evidence(self):
        self.mux()
        original = self.root/"check.mkv"
        (self.root/"dup.png").hardlink_to(original)
        before = original.read_bytes()
        opts = ["check.mkv", "--start", "0", "--end", "1.5"]
        self.cli("clip_view", *opts, "--out", "dup.png", error="overwrite")
        self.cli("track", "phase", "check.mkv", "--roi", "0,0,32,32", "--out", "dup", error="overwrite")
        self.assertEqual(original.read_bytes(), before)
        self.cli("listen", "speech", "check.mkv", "--out", "model/config.json", "--model", "model",
                 error="outside the speech model")
        opts += ["--page-size", "1", "--fps", "2", "--audio-out", "shared.wav"]
        self.cli("clip_view", *opts, "--out", "p1.png")
        first = (self.root/"shared.wav").read_bytes()
        self.cli("clip_view", *opts, "--out", "p2.png", "--resume", "p1.json", error="overwrite")
        self.assertEqual((self.root/"shared.wav").read_bytes(), first)

    def test_surround_and_fractional_tail(self):
        self.encode("-f", "lavfi", "-i", "testsrc2=size=96x64:rate=10:duration=1.1", "-f", "lavfi",
                    "-i", "anullsrc=channel_layout=5.1:sample_rate=16000:d=0.5",
                    "-threads", "1", "-c:v", "ffv1", "-c:a", "pcm_s16le", "six.mkv")
        self.cli("clip_view", "six.mkv", "--start", "0", "--end", ".5", "--channel", "all", "--out", "w.png")
        self.assertEqual(Audio(self.root/"w.wav").channels, 6)
        self.assertEqual(self.data("w.json")["audio"]["duration_s"], .5)
        self.assertIn("frames=3 ", self.cli("frame_sheet", "six.mkv", "--fps", "2.8", "--out", "tile.png"))

    def test_audio_gap_and_alignment_window(self):
        from audio_signal import band_envelope
        self.encode("-f", "lavfi", "-i", r"aevalsrc=if(lt(t\,0.65)\,0\,0.5):s=16000:d=1:n=800",
                    "-af", r"aselect=not(eq(n\,5))", "-c:a", "pcm_s16le", "gap.mka")
        path = self.root/"gap.mka"
        audio = Audio(path)
        x = audio.samples(16000)
        self.assertEqual(len(x), 16000)
        self.assertEqual(np.flatnonzero(x)[0], 10400)
        self.assertEqual(audio.gaps, [[.25, .3]])
        t, db = band_envelope(path, 16000, 512, (40, 1000))
        self.assertTrue(np.isnan(db[(t >= .25) & (t < .3)]).all())
        self.cli("audio_signal", "features", "gap.mka", "--bands", "40-1000", "--out", "feat")
        self.assertEqual(self.data("feat.json")["gaps_s"], [[.25, .3]])
        self.assertTrue(any(r["ok"] == "0" for r in self.rows("feat.csv")))
        recovered = next(r for r in self.rows("feat.csv") if float(r["time"]) == .32)
        self.assertEqual((recovered["ok"], recovered["flux"]), ("1", ""))
        ts = np.arange(40, 50) / 100
        np.save(self.root/"early.npy", np.column_stack([ts, ts]))
        self.cli("audio_signal", "align", "gap.mka", "--signal", "early.npy", "--start", ".6",
                 "--end", ".8", "--band", "40-1000", error="no signal in requested")

    def test_padding_is_not_evidence(self):
        from listen import observed_cues
        from review import associate

        cues = [dict(start_s=1.4, end_s=2.4), dict(start_s=.9, end_s=1.3), dict(start_s=.9, end_s=1)]
        rows = list(observed_cues(cues, [[1, 3]]))
        self.assertEqual(len(rows), 2)
        associate(rows, [dict(time_s=.9, from_s=.8, kind="motion")], "start_s")
        self.assertTrue(rows[0]["overlap_gap"])
        self.assertIsNone(rows[0]["nearest_visual"])
        self.assertIsNotNone(rows[1]["nearest_visual"])

    def test_missing_flux_cannot_suppress_onset(self):
        from audio_features import flux_validity, transients

        values = np.zeros((48, 2))
        values[20, 0], values[23, 0] = 1, .5
        valid = np.ones(48, dtype=bool)
        valid[19] = False
        peaks = transients(values, .008, 512, 16000, .05, -65, flux_validity(valid))
        self.assertEqual(np.flatnonzero(peaks).tolist(), [23])

    def test_one_frame_flash_and_crop(self):
        frame = np.zeros((120, 192), np.uint8)
        images = [frame.copy() for _ in range(20)]
        images[4][:, :144] = 255
        self.movie(images)
        args = ["target.mkv", "--out", "r", "--no-audio", "--reuse"]
        self.cli("review", *args, "--sparse")
        self.assertIn("sparse_sampling", self.data("r.json")["checks"])
        self.assertNotIn("reused", self.cli("review", *args))
        report = self.data("r.json")
        self.assertEqual(report["sampled_count"], 20)
        self.assertEqual(report["brief_changes_s"], [[.2, .25]])
        self.assertIn(.2, report["representative_pts_s"])
        self.assertIn("inspect_brief_changes", report["checks"])
        self.cli("review", *args, "--crop", "144,0,48,120")
        self.assertEqual(self.data("r.json")["brief_changes_s"], [])
        self.assertFalse(any(r["kind"] for r in self.data("r.json")["motion"]))

    def test_representatives_keep_short_event_and_tail(self):
        # The exit is stronger than the entry, followed by multiple large changes.
        levels = [0]*4 + [90] + [255]*5 + [0]*5 + [255]*5
        self.movie([np.full((40, 60), v, np.uint8) for v in levels])
        self.cli("review", "target.mkv", "--max-frames", "3", "--out", "r", "--no-audio")
        self.assertEqual(self.data("r.json")["representative_pts_s"], [0, .2, .95])

    def test_corrupt_seek_retries_without_returning_bad_pixels(self):
        import av
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        self.movie([np.full((40, 60), i, np.uint8) for i in range(60)])
        video = Video(self.root / "target.mkv")
        expected = next(video.frames(2.5, 3, seek=False))[2]
        broken = MagicMock()
        broken.__enter__.return_value = broken
        broken.streams = [SimpleNamespace(codec_context=SimpleNamespace(), time_base=.05)]
        broken.decode.return_value = [SimpleNamespace(pts=50, time_base=.05, is_corrupt=True)]
        with patch("av.open", side_effect=[broken, av.open(str(video.source.path))]):
            result = list(video.frames(2.5, 3, limit=1))
        self.assertEqual(len(result), 1)
        np.testing.assert_array_equal(result[0][2], expected)
        with patch("av.open", return_value=broken):
            with self.assertRaisesRegex(ValueError, "corrupt video frame"):
                list(video.frames(2.5, 3))

    def test_audio_activity_at_both_boundaries(self):
        t = np.arange(14400) / 16000
        x = .4 * np.sin(2*np.pi*440*t) * ((t < .2) | ((t >= .35) & (t < .55)) | (t >= .7))
        self.stereo(x, x)
        self.cli("audio_signal", "probe", "a.wav", "--json", "probe.json")
        activity = self.data("probe.json")["activity"]
        self.assertEqual(activity["intervals_s"], [[0, .2], [.35, .55], [.7, .9]])
        self.assertTrue(activity["active_at_start"] and activity["active_at_end"])
        self.cli("audio_signal", "probe", "a.wav", "--start", ".3", "--end", ".6", "--json", "mid.json")
        self.assertEqual(self.data("mid.json")["activity"]["intervals_s"], [[.35, .55]])

    def test_slow_changes_survive_detail_scan(self):
        self.movie([np.full((40, 60), 3*i, dtype=np.uint8) for i in range(35)])
        self.cli("review", "target.mkv", "--detail-fps", "20", "--out", "r", "--no-audio")
        data = self.data("r.json")
        self.assertGreater(data["sampled_count"], len(data["coarse_pts_s"]))
        self.assertGreater(len(data["representative_pts_s"]), 1)
        self.assertTrue(any(r.get("scale") == "coarse" for r in data["motion"]))

    def test_vfr_pages(self):
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-threads",
                "1",
                "-filter_threads",
                "1",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=96x64:rate=10:duration=1",
                "-vf",
                r"select=not(between(n\,2\,5))",
                "-fps_mode",
                "vfr",
                "-threads",
                "1",
                "-c:v",
                "ffv1",
                "vfr.mkv",
            ],
            cwd=self.root,
            check=True,
        )
        pts = [t for _, t, _ in Video(self.root / "vfr.mkv").frames()]
        self.assertEqual(pts, [0, 0.1, 0.6, 0.7, 0.8, 0.9])
        args = ["vfr.mkv", "--start", "0", "--end", "1", "--fps", "40", "--page-size", "2", "--no-audio"]
        seen = []
        resume = []
        for i in range(3):
            self.cli("clip_view", *args, *resume, "--out", f"{i}.png")
            page = self.data(f"{i}.json")
            seen.extend(r["pts_s"] for r in page["frames"])
            resume = ["--resume", f"{i}.json"]
        self.assertEqual(pts, seen)
        self.assertIsNone(page["next_s"])
        self.cli(
            "clip_view",
            *args,
            "--resume",
            "0.json",
            "--crop",
            "0,0,20,20",
            "--out",
            "a.png",
            error="mismatch",
        )

    def test_shifted_origin(self):
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-threads",
                "1",
                "-filter_threads",
                "1",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=96x64:rate=10:duration=5",
                "-threads",
                "1",
                "-c:v",
                "ffv1",
                "-output_ts_offset",
                "5",
                "shifted.mkv",
            ],
            cwd=self.root,
            check=True,
        )
        video = Video(self.root / "shifted.mkv")
        self.assertEqual(video.source.origin, 5)
        self.assertEqual(video.end, 5)
        args = [
            "shifted.mkv",
            "--start",
            "2.8",
            "--end",
            "6",
            "--times",
            "2.8,3.15",
            "--no-audio",
            "--page-size",
            "1",
        ]
        self.cli("clip_view", *args, "--out", "p1.png")
        self.cli("clip_view", *args, "--resume", "p1.json", "--out", "p2.png")
        page = self.data("p2.json")
        self.assertEqual(page["frames"], [dict(request_s=3.15, pts_s=3.2)])
        self.assertEqual(page["end_s"], 5)
        self.cli(
            "clip_view", "shifted.mkv", "--start", "4.9", "--end", "5", "--frames", "1", "--out", "last.png"
        )
        self.assertEqual(self.data("last.json")["frames"][0]["pts_s"], 4.9)

    def test_review(self):
        self.mux()
        args = ["check.mkv", "--page-seconds", "1.2", "--reuse", "--out", "r"]
        caption = self.root / "one.vtt"
        caption.write_text("WEBVTT\n\nid\n00:00.450 --> 00:00.700 align:start\nline 1\nline 2\n")
        opts = ["--annotations", "one.vtt", "--crop", "0,0,48,64"]
        self.cli("review", *args, *opts)
        report = self.data("r.json")
        self.assertEqual(report["next_s"], 1.2)
        self.assertTrue(report["detail_windows_s"])
        self.assertEqual([r["time_s"] for r in report["motion"] if r["kind"] == "cut"], [0.5])
        match = report["audio"]["onsets"][0]["nearest_visual"]
        self.assertAlmostEqual(match["event_minus_visual_s"], 0.1, delta=0.009)
        self.assertEqual(report["cues"][0]["text"], "line 1\nline 2")
        self.assertIn("reused=", self.cli("review", *args, *opts))
        caption.write_text(caption.read_text().replace("line", "other"))
        self.assertNotIn("reused=", self.cli("review", *args, *opts))
        self.cli("review", *args, *opts, "--no-audio", error="excludes")
        masked = ["--no-audio", "--crop", "48,0,48,64"]
        self.assertNotIn("reused=", self.cli("review", *args, *masked))
        report = self.data("r.json")
        self.assertIsNone(report["audio"])
        self.assertEqual(report["detail_windows_s"], [])
        self.assertEqual(report["representative_pts_s"], [0])
        (self.root / "check.mkv").touch()
        self.assertNotIn("reused=", self.cli("review", *args, *masked))

    def test_subtitles_and_offline_model_checks(self):
        (self.root / "a.srt").write_text(
            "\ufeff1\n00:00:00,050 --> 00:00:00,450\n你好\n\n2\n00:00:00,450 --> 00:00:00,900\nB\n",
            encoding="utf-8",
        )
        self.cli("listen", "subtitles", "a.srt", "--end", ".45", "--out", "c.json")
        self.assertEqual([r["text"] for r in self.data("c.json")["cues"]], ["你好"])
        self.mux()
        for mode, options in (("events", ["--labels", "a.csv"]), ("speech", [])):
            self.cli(
                "listen",
                mode,
                "check.mkv",
                "--model",
                "missing",
                *options,
                "--out",
                "x.json",
                error="local",
            )

    def test_yamnet_overlapping_windows(self):
        x = np.arange(130801, dtype=np.float32)
        seen = []

        def fake(v):
            seen.append(v[0])
            n = (len(v) - 15600) // 7680 + 1
            return np.tile([0.2, 0.8], (n + 1, 1))

        events = yamnet_windows(x, fake, ["a", "b"], 0.4, 1, 1)
        self.assertEqual(seen, [0, 16 * 7680])
        self.assertEqual(len(events), 17)
        self.assertTrue(events[-1]["padded"])
        self.assertAlmostEqual(events[-1]["end_s"], 0.4 + len(x) / 16000)
        self.assertEqual(events[0]["labels"][0]["label"], "b")

    def test_seek_audio(self):
        t = np.arange(96000) / 16000
        with wave.open(str(self.root / "a.wav"), "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", "none"))
            f.writeframes(((t >= 4.25) * 20000).astype("<i2").tobytes())
        x = Audio(self.root / "a.wav", start=4, end=5).samples(16000)
        self.assertEqual(len(x), 16000)
        self.assertEqual(np.flatnonzero(x)[0], 4000)

    def test_registration(self):
        rng = np.random.default_rng(21)
        base = cv.GaussianBlur(rng.integers(10, 245, (120, 200), dtype=np.uint8), (3, 3), 0.9)
        images = []
        for offset in range(5):
            a = np.roll(base, offset, axis=1)
            images.append(np.clip(a + rng.normal(0, 5, a.shape), 0, 255).astype(np.uint8))
        self.movie(images + [np.zeros_like(base)])
        self.cli("enhance", "target.mkv", "--out", "run")
        data = self.data("run/report.json")
        self.assertEqual(data["frames"][-1]["status"], "rejected")
        for i, row in enumerate(data["frames"][1:5], 1):
            self.assertEqual(row["status"], "aligned", row)
            self.assertAlmostEqual(row["to_reference"][0][2], -i, delta=0.4)
            self.assertLess(row["mae_after"], row["mae_before"])
        fused = cv.imread(str(self.root / "run/fused.png"), 0)
        self.assertLess(cv.norm(fused, base), 0.8 * cv.norm(images[0], base))

    @unittest.skipUnless(importlib.util.find_spec("rapidocr_onnxruntime"), "optional ocr extra")
    def test_ocr(self):
        a = np.full((120, 500), 255, dtype=np.uint8)
        cv.putText(a, "TEST 1234", (30, 85), 0, 2.4, 0, 4, cv.LINE_AA)
        self.movie([a, a])
        self.cli("enhance", "target.mkv", "--out", "result", "--ocr")
        result = self.data("result/report.json")["ocr"]
        for field in ("reference", "fused"):
            self.assertIn("1234", "".join(r["text"] for r in result[field]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
