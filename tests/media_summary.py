"""Offline evidence checks for the five summary cases in media-summary.md."""
import unittest
from pathlib import Path

import cv2 as cv
import numpy as np

from media_analysis_advanced import MediaCase


def card(text, *, light=False):
    image = np.full((64, 192), 255 if light else 0, np.uint8)
    return cv.putText(image, text, (6, 39), cv.FONT_HERSHEY_SIMPLEX, .55, 0 if light else 255)


class Summary(MediaCase):
    def view(self, name, start, end, *options):
        self.cli("clip_view", "target.mkv", "--start", str(start), "--end", str(end),
                 *options, "--no-audio", "--out", name + ".png")
        data = self.data(name + ".json")
        self.assertTrue((self.root / (name + ".png")).is_file())
        self.assertIsNone(data["audio"])
        return data

    def check_originals(self, page, expected):
        # Compare pixels, including units and individual digits, without an OCR dependency.
        self.assertEqual(len(page["frames"]), len(expected))
        for row, image in zip(page["frames"], expected):
            raw = np.frombuffer(Path(row["path"]).read_bytes(), np.uint8)
            np.testing.assert_array_equal(cv.imdecode(raw, cv.IMREAD_GRAYSCALE), image)

    def test_fast_cut_recovers_missed_unit(self):
        ad, number = card("Human 1.0"), card("7 items", light=True)
        self.movie([ad] * 6 + [number] * 2 + [ad] * 32)
        page = self.view("overview", 0, 2, "--frames", "9")
        self.assertFalse(any(.3 <= r["pts_s"] < .4 for r in page["frames"]))
        self.cli("review", "target.mkv", "--start", "0", "--end", "1",
                 "--no-audio", "--out", "events")
        start, end = self.data("events.json")["brief_changes_s"][0]
        frame = self.view("unit", start, end, "--frames", "1", "--save-frames")
        self.check_originals(frame, [number])

    def test_four_locations_span_the_full_video(self):
        places = [card(label) for label in ("Lake", "Border", "Rail", "Bridge")]
        self.movie([im for im in places for _ in range(90)], fps=2)
        self.cli("media_probe", "target.mkv", "--json", "info.json")
        duration = self.data("info.json")["duration_s"]
        page = self.view("overview", 0, duration, "--frames", "9", "--save-frames")
        self.assertEqual(page["source_id"], self.data("info.json")["source_id"])
        self.assertEqual(page["frames"][-1]["pts_s"], 179.5)
        self.check_originals(page, [im for im in places for _ in range(2)] + places[-1:])

    def test_silent_slides_keep_late_answer_on_page_boundary(self):
        slides = [card(f"Slide {i}") for i in range(42)]
        slides[36] = card("Answer")
        self.movie(slides, fps=2)
        self.cli("transcribe", "target.mkv", "--mode", "subtitle", "--out", "subs",
                 error="no usable embedded")
        options = ["--fps", "2", "--page-size", "12"]
        times = []
        for n in range(4):
            resume = ["--resume", f"p{n-1}.json"] if n else []
            page = self.view(f"p{n}", 0, 21, *options, *resume)
            times.extend(row["pts_s"] for row in page["frames"])
        self.assertIsNone(page["next_s"])
        self.assertEqual(times, [i / 2 for i in range(42)])
        t = page["frames"][0]["pts_s"]
        answer = self.view("answer", t, t + .5, "--times", str(t), "--save-frames")
        self.check_originals(answer, [slides[36]])

    def test_animation_distinguishes_initial_count_and_retest(self):
        first, retest = card("168"), card("858")
        self.movie([card("16"), first, first, card("85"), retest, retest], fps=2)
        page = self.view("counts", 0, 3, "--times", ".49,1.99", "--crop", "0,12,80,36",
                         "--save-frames")
        self.assertEqual([r["pts_s"] for r in page["frames"]], [.5, 2])
        self.check_originals(page, [im[12:48, :80] for im in (first, retest)])

    def test_bilingual_captions_leave_visual_ending_uncovered(self):
        closing = card("git revert")
        self.movie([card(f"Part {n}") for n in range(1, 6)] + [closing], fps=1)
        (self.root / "text.vtt").write_text(
            "WEBVTT\n\n00:00:00.000 --> 00:00:05.000\nAnger\n愤怒\n", encoding="utf-8")
        self.cli("transcribe", "text.vtt", "--out", "captions")
        cue, = self.data("captions.json")["cues"]
        self.assertIn("愤怒", cue["text"])
        self.assertIn("Anger", cue["text"])
        page = self.view("chapters", 0, 6, "--frames", "9")
        last = page["frames"][-1]["pts_s"]
        self.assertGreaterEqual(last, cue["end_s"])
        end = self.view("ending", cue["end_s"], 6, "--times", str(last), "--save-frames")
        self.check_originals(end, [closing])


if __name__ == "__main__":
    unittest.main()
