"""Small deterministic media fixtures. Run via node:test or directly with unittest."""
import csv
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

import cv2 as cv
import numpy as np

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "media-analysis" / "scripts"
sys.path.insert(0, str(SCRIPTS))
cv.setNumThreads(1)


class MediaCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def cli(self, script, *args, error=None):
        r = subprocess.run([sys.executable, str(SCRIPTS / (script + ".py")), *args],
                           capture_output=True, cwd=self.root, text=True, timeout=35)
        if error:
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(error, r.stderr)
            self.assertNotIn("Traceback", r.stderr)
        else:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def rows(self, path):
        with (self.root / path).open(newline="") as src:
            return list(csv.DictReader(src))

    def data(self, path):
        return json.loads((self.root / path).read_text(encoding="utf-8"))

    def movie(self, images, *, fps=20):
        # Lossless frames avoid platform-specific codec heuristics in the assertions.
        h, w = images[0].shape
        proc = subprocess.run(["ffmpeg", "-v", "error", "-threads", "1", "-filter_threads", "1",
                               "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-framerate", str(fps),
                               "-i", "-", "-c:v", "ffv1", "-threads", "1", "target.mkv"],
                              cwd=self.root, input=np.stack(images).tobytes(), capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def stereo(self, a, b, rate=16000):
        with wave.open(str(self.root / "a.wav"), "wb") as f:
            f.setnchannels(2)
            f.setsampwidth(2)
            f.setframerate(rate)
            f.writeframes((np.column_stack([a,b])*20000).astype("<i2").tobytes())


class Media(MediaCase):
    def test_occlusion_and_ambiguous_reappearance(self):
        patch = np.random.default_rng(72).integers(20, 230, (20, 20), dtype="uint8")
        images = []
        for i in range(22):
            a = np.zeros((96, 200), np.uint8)
            x = 20+2*i if i < 9 else 94+2*i
            if i not in (9, 10, 11):
                a[30:50, x:x+20] = patch
            if i in (12, 13):
                a[30:50, 28:48] = patch
            a[72:92, 80:100] = patch  # never available in the allowed crop
            images.append(a)
        self.movie(images)
        self.cli("track", "auto", "target.mkv", "--target", "20,30,20,20",
                 "--roi", "10,10,180,60", "--out", "track")
        rows = self.rows("track.csv")
        self.assertEqual(len(rows), 22)
        report = self.data("track.json")
        self.assertGreater(report["links_by_lag"]["4"], 0)
        self.assertGreater(report["routes"]["lk"], 0)
        for i, row in enumerate(rows):
            if 9 <= i <= 14:
                self.assertEqual(row["ok"], "0")
                self.assertTrue(math.isnan(float(row["x"])))
            else:
                self.assertAlmostEqual(float(row["x"]), (30 if i < 9 else 104)+2*i, delta=0.4)
                self.assertAlmostEqual(float(row["y"]), 40, delta=0.4)
        self.assertEqual(rows[12]["reason"], "ambiguous")
        self.assertEqual(rows[15]["route"], "reacquired")
        self.cli("motion_trace", "track.csv", "--out", "trace")
        self.assertTrue(math.isnan(float(self.rows("trace.csv")[15]["speed"])))
        self.cli("track", "auto", "target.mkv", "--target", "20,30,20,20", "--roi", "35,0,40,60",
                 "--out", "bad", error="inside --roi")

    def test_template_fallback_and_weak_seed(self):
        # Distinct band pattern has no 2-D corners.
        images = []
        for i in range(8):
            a = np.zeros((48, 80), np.uint8)
            a[:, 16+i:33+i] = np.array([0, 120, 80, 255, 0, 90, 255, 70, 0, 12, 0, 55, 0, 90, 200, 66, 0])
            images.append(a)
        self.movie(images)
        self.cli("track", "auto", "target.mkv", "--target", "16,0,17,48", "--out", "t")
        rows = self.rows("t.csv")
        self.assertEqual(rows[-1]["route"], "template")
        self.assertEqual(rows[-1]["reason"], "few_corners")
        self.assertAlmostEqual(float(rows[-1]["x"]), 31.5, delta=.3)
        self.cli("track", "auto", "target.mkv", "--target", "50,10,10,10", "--out", "bad", error="contrast")

    def test_equal_gap_and_true_time_resets(self):
        image = np.random.default_rng(96).integers(0, 255, (60, 80), dtype="uint8")
        self.movie([image]*9)
        args = ["auto", "target.mkv", "--target", "21,15,24,24", "--max-gap"]
        self.cli("track", *args, "0.05", "--out", "ok")
        self.assertEqual(self.data("ok.json")["time_gaps"], 0)
        self.cli("motion_trace", "ok.csv", "--max-gap", "0.05", "--out", "continuous")
        self.assertTrue(all(math.isfinite(float(r["speed"])) for r in self.rows("continuous.csv")[1:]))
        self.cli("traj_render", "continuous.csv", "--max-gap", "0.05", "--min-speed", "0",
                 "--out", "check.png", "--json", "check.json")
        self.assertEqual(self.data("check.json")[0]["edges"], 8)
        self.cli("track", *args, "0.049", "--out", "gaps")
        self.assertEqual(self.data("gaps.json")["time_gaps"], 8)
        self.assertEqual(self.data("gaps.json")["valid"], 1)

    def test_joint_estimator_reduces_noise_without_crossing_breaks(self):
        from adaptive import refine
        truth = np.column_stack([np.arange(15), np.zeros(15)]).astype(float)
        raw = truth.copy()
        raw[1:7:2, 1] += 0.8
        raw[7] = np.nan
        raw[8:, 1] += 100
        links = [(i, i+h, [h, 0]) for i in range(7) for h in (1, 2, 4) if i+h < 7]
        result = refine(raw, np.ones(15), links)
        self.assertLess(np.linalg.norm(result[:7]-truth[:7]), np.linalg.norm(raw[:7]-truth[:7]))
        self.assertTrue(np.isnan(result[7]).all())
        np.testing.assert_allclose(result[8:], raw[8:])

    def plane(self):
        xy = np.array([[32, 30], [139, 24], [147, 101], [23, 108]], np.int32)
        image = np.zeros((140, 180, 3), np.uint8)
        cv.fillConvexPoly(image, xy, (215, 215, 215))
        self.assertTrue(cv.imwrite(str(self.root / "scene.png"), image))
        return xy

    def test_straight_edge_and_rectification(self):
        expected = self.plane()
        self.cli("geometry", "scene.png", "--line", "33,32;140,26", "--roi", "10,10,155,120", "--out", "line")
        edge = self.data("line.json")["edges"][0]
        self.assertLess(edge["rmse_px"], .7)
        np.testing.assert_allclose(edge["endpoints"], expected[:2], atol=1.5)
        self.cli("geometry", "scene.png", "--quad", "33,32;137,23;145,103;24,107", "--edge-radius", "5",
                 "--size", "120,80", "--roi", "10,10,155,120", "--out", "plane")
        result = self.data("plane.json")
        np.testing.assert_allclose(result["quad"], expected, atol=1.4)
        product = np.array(result["source_to_plane"]) @ result["plane_to_source"]
        np.testing.assert_allclose(product, np.eye(3), atol=1e-6)
        im = cv.imread(str(self.root / "plane.png"))
        self.assertEqual(im.shape, (80,120,3))
        self.assertGreater(im[3:-3,3:-3].min(), 205)

    def test_warp_coordinates_masks_invalid_and_outside(self):
        self.plane()
        (self.root / "raw.csv").write_text("frame,time,x,y,ok\n0,0,32,30,1\n1,0.1,147,101,1\n"
                                          "2,0.2,70,80,0\n3,0.3,4,4,1\n")
        self.cli("geometry", "scene.png", "--quad", "32,30;139,24;147,101;23,108", "--size", "100,50",
                 "--track", "raw.csv", "--roi", "10,10,155,120", "--out", "p")
        rows = self.rows("p.csv")
        self.assertEqual([r["ok"] for r in rows], ["1", "1", "0", "0"])
        self.assertAlmostEqual(float(rows[1]["x"]), 99)
        self.assertAlmostEqual(float(rows[1]["y"]), 49)
        self.cli("geometry", "scene.png", "--quad", "32,30;147,101;139,24;23,108", "--size", "100,50",
                 "--out", "bad", error="convex")
        self.cli("geometry", "scene.png", "--line", "12,5;140,5", "--out", "bad", error="edge support")

    def test_subpixel_plane_boundaries_and_zero_h33(self):
        self.plane()
        (self.root / "points.csv").write_text("frame,time,x,y\n0,0,100.2,10\n1,0.1,100.21,10\n")
        self.cli("geometry", "scene.png", "--quad", "10.2,10;100.2,10;100.2,60;10.2,60", "--size", "1000,500",
                 "--track", "points.csv", "--out", "bounds")
        self.assertEqual([r["ok"] for r in self.rows("bounds.csv")], ["1", "0"])
        self.cli("geometry", "scene.png", "--quad", "0,10;20,10;40,20;0,20", "--size", "101,51", "--out", "project")
        m = np.array(self.data("project.json")["source_to_plane"])
        q = m @ [40,20,1]
        np.testing.assert_allclose(q[:2]/q[2], [100,50], atol=1e-7)

    def test_independent_channels_events_and_streaming_boundary(self):
        t = np.arange(32768) / 16000
        a = np.sin(2*np.pi*500*t) * ((t >= 0.3) & (t < 0.45))
        b = np.sin(2*np.pi*3000*t) * ((t >= 1.024) & (t < 1.2))
        self.stereo(a,b)
        self.cli("audio_signal", "features", "a.wav", "--bands", "250-750,2500-3500", "--out", "feat")
        channels = self.data("feat.json")["channels"]
        self.assertEqual(len(channels), 2)
        for ch, ts, band in zip(channels, [0.3, 1.024], ["db_250_750", "db_2500_3500"]):
            self.assertEqual(ch["frames"], 256)
            self.assertEqual(len(ch["events"]), 1, ch)
            self.assertAlmostEqual(ch["events"][0]["time"], ts, delta=0.016)
            self.assertEqual(ch["events"][0]["strongest_band"], band)
        from audio_signal import band_envelope
        for channel, col, freq in [(0, "db_250_750", (250,750)), (1, "db_2500_3500", (2500,3500))]:
            times, power = band_envelope(str(self.root / "a.wav"), 16000, 512, freq, channel)
            rows = [r for r in self.rows("feat.csv") if r["channel"] == str(channel)]
            np.testing.assert_allclose([float(r["time"]) for r in rows], times, atol=1e-9)
            np.testing.assert_allclose([float(r[col]) for r in rows], power, atol=0.001)
        self.cli("audio_signal", "features", "a.wav", "--channel", "2", "--bands", "250-750",
                 "--out", "bad", error="out of range")
        self.cli("audio_signal", "align", "a.wav", "--signal", "feat.csv", "--signal-cols", "time,flux",
                 "--band", "250-750", error="multiple channels")

    def test_antiphase_silence_and_downstream_channel_selection(self):
        t = np.arange(16000) / 16000
        a = np.sin(2*np.pi*500*t) * ((t >= 0.3) & (t < 0.45))
        self.stereo(a, -a)
        for ch in ("mix", "1"):
            self.cli("audio_signal", "features", "a.wav", "--bands", "250-750", "--channel", ch, "--out", ch)
            info = self.data(ch+".json")["channels"][0]
            self.assertEqual(len(info["events"]), int(ch=="1"))
            self.cli("audio_signal", "probe", "a.wav", "--channel", ch, "--json", "probe.json")
            self.assertEqual(self.data("probe.json")["rms_dbfs"] < -100, ch=="mix")
        self.cli("audio_signal", "align", "a.wav", "--channel", "1", "--band", "250-750",
                 "--signal", "1.csv", "--signal-cols", "time,db_250_750", "--json", "alignment.json")
        self.assertAlmostEqual(self.data("alignment.json")["best_lag_s"], 0)
        self.cli("audio_signal", "align", "a.wav", "--channel", "1", "--band", "250-750",
                 "--signal", "1.csv", error="--signal-cols")
        (self.root / "shift.csv").write_text("time,x\n" + "".join(
            f"{3+float(r['time'])},{r['db_250_750']}\n" for r in self.rows("1.csv")))
        self.cli("audio_signal", "align", "a.wav", "--channel", "1", "--band", "250-750",
                 "--signal", "shift.csv", "--max-lag", "4", "--json", "shift.json")
        self.assertAlmostEqual(self.data("shift.json")["best_lag_s"], -3)
        (self.root / "track.csv").write_text("frame,time,x,y\n0,0.3,0,0\n1,0.4,4,0\n")
        self.cli("traj_render", "track.csv", "--audio", "a.wav", "--channel", "1", "--band", "250-750",
                 "--lag", "0", "--min-db", "-50", "--out", "out.png", "--json", "s.json")
        self.assertEqual(self.data("s.json")[0]["audio"]["supported_edges"], 1)

    def test_audio_midpoint_on_boundary(self):
        a = np.sin(2*np.pi*500*np.arange(16000)/16000)
        self.stereo(a, a)
        (self.root / "track.csv").write_text("frame,time,x,y\n0,0.3,0,0\n1,0.6,4,0\n")
        args = ["track.csv", "--audio", "a.wav", "--band", "250-750", "--min-db", "-50",
                "--max-gap", "0.35", "--out", "out.png", "--json", "edges.json", "--lag"]
        self.cli("traj_render", *args, "-0.45")
        self.assertEqual(self.data("edges.json")[0]["audio"]["supported_edges"], 1)
        self.cli("traj_render", *args, "-0.4501", error="audio does not overlap")

    def test_spectrogram_pixels_centered_on_stft_bins(self):
        from audio_signal import spectrogram_extent, stft_env
        for length in (16000, 65):
            f, t, _, _ = stft_env(np.zeros(length), 16000, 16000, (0, 8000))
            self.assertEqual(len(t), math.ceil(length/4000))
            x0, x1, y0, y1 = spectrogram_extent(t, f, 16000, 16000)
            for start, end, centers in [(x0, x1, t), (y0, y1, f)]:
                step = (end-start)/len(centers)
                np.testing.assert_allclose(start+(np.arange(len(centers))+.5)*step, centers, atol=1e-10)
        self.stereo(np.zeros(65), np.zeros(65))
        self.cli("audio_signal", "probe", "a.wav", "--spectrogram", "short.png")
        self.assertTrue((self.root / "short.png").stat().st_size)
        self.cli("audio_signal", "probe", "a.wav", "--fmax", "nan", error="--fmax")

    def test_steady_off_bin_tone_and_silence_have_no_onsets(self):
        t = np.arange(18761) / 16000
        self.stereo(np.sin(2*np.pi*441.7*t), np.zeros_like(t))
        self.cli("audio_signal", "features", "a.wav", "--bands", "100-3000", "--out", "steady")
        for info in self.data("steady.json")["channels"]:
            self.assertEqual(info["frames"], math.ceil(len(t)/128))
            self.assertEqual(info["events"], [])

    def test_short_pcm_and_source_nyquist(self):
        a = np.sin(2*np.pi*500*np.arange(65)/8000)
        self.stereo(a,a,rate=8000)
        self.cli("audio_signal", "features", "a.wav", "--channel", "0", "--bands", "250-750", "--out", "f")
        from audio_signal import band_envelope
        times, power = band_envelope(str(self.root / "a.wav"), 16000, 512, (250,750), 0)
        rows = self.rows("f.csv")
        np.testing.assert_allclose(times, [float(r["time"]) for r in rows], atol=1e-9)
        np.testing.assert_allclose(power, [float(r["db_250_750"]) for r in rows], atol=1e-4)
        self.cli("audio_signal", "probe", "a.wav", "--bands", "5000-7000", error="Nyquist")
        self.cli("audio_signal", "features", "a.wav", "--bands", "5000-7000", "--out", "invalid", error="Nyquist")
        self.cli("audio_signal", "align", "a.wav", "--band", "5000-7000", "--signal", "f.csv", error="Nyquist")


if __name__ == "__main__":
    unittest.main(verbosity=2)
