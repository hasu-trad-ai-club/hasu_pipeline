"""Run locally with python -B tools/test_h3_dialogue.py [path/to/R02] -v"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import unittest

import h3_dialogue as audit
import h3_keys
import h3_motion as single

SAMPLE = Path(sys.argv.pop(1)) if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else None


class Timing(unittest.TestCase):
    def test_grid(self):
        for d in range(1, 363):
            n, lead = single.timing(d)
            self.assertGreaterEqual(n, d)
            self.assertLess(n - d, 17)
            self.assertEqual(n % 17, 5)
            self.assertIn(n - d - 2 * lead, [0, 1])
        for d in (False, 0, 363):
            with self.assertRaises(ValueError):
                single.timing(d)

    def test_handoff_trim_once(self):
        s = dict(trim=8, out=1130, **{"in": 1090})
        seg = dict(start=107, head=17, n=73)
        for first in [127, 132, 149]:
            with self.subTest(first=first):
                if first == 132:
                    self.assertEqual(audit.selected_range(s, dict(offset=0), dict(first=first, frames=40), seg), 40)
                else:
                    with self.assertRaises(ValueError):
                        audit.selected_range(s, dict(offset=0), dict(first=first, frames=40), seg)

    def test_roundtrip(self):
        graph = single.template()
        spec = single.verify(graph)
        self.assertEqual(single.build(**spec), graph)
        with self.assertRaises(ValueError):
            single.build(**{**spec, "guide": "../other.mp4"})
        with self.assertRaises(ValueError):
            single.build(**{**spec, "seed": -1})

    def test_bad_input_index(self):
        with self.assertRaises(ValueError):
            audit.refs("<Picture 1> <Picture 3> <Video 1>", [2, 1, 0])


@unittest.skipUnless(SAMPLE, "pass an episode R02 directory to test actual workflows")
class Exchange(unittest.TestCase):
    def test_rebuild_every_native_graph(self):
        p = SAMPLE / "production"
        jobs = audit.read(p / "index.json")["jobs"]
        entries = [name for name, kind in jobs.items() if kind == "Ref2VA"]
        self.assertEqual(len(entries), 25)
        for name in entries:
            with self.subTest(name=name):
                graph = audit.read(p / "plans" / (name + ".api.json"))
                self.assertEqual(h3_keys.make_graph(h3_keys.extract(graph)), graph)

    def test_keep_director_separate(self):
        graph = audit.read(SAMPLE / "production/plans/A_Ribbon.api.json")
        with self.assertRaisesRegex(ValueError, "Director"):
            h3_keys.extract(graph)

    def test_package(self):
        result = audit.audit(SAMPLE)
        self.assertEqual((result["jobs"], result["shots"], result["frames"]), (29, 24, 1614))
        self.assertEqual(result["director_pairs"], 4)
        self.assertEqual(result["handoffs"], 10)
        self.assertEqual(result["inputs"], 97)
        self.assertEqual(set(result["three_key_units"]), {"C16_cadence", "E24_cadence"})
        earlier = audit.previous(SAMPLE.parent)
        self.assertEqual(earlier["plan_execution_differences"], ["C14", "C15"])

    def test_bad_second_pass(self):
        data = audit.read(SAMPLE / "production/plans/C16_cadence.api.json")
        data["94"]["inputs"]["frame_idx"] += 1
        with self.assertRaisesRegex(ValueError, "timed keys"):
            audit.native(data, 90)

    def test_lost_motion_context(self):
        p = SAMPLE / "production"
        data = audit.read(p / "plans/E_Seat.api.json")
        tl = audit.read(p / "plans/E_Seat.timeline.json")
        tl["segments"][1]["continuityFromPrev"] = False
        data["40"]["inputs"]["timeline_data"] = json.dumps(tl)
        with self.assertRaisesRegex(ValueError, "continuity"):
            audit.director(data, tl, audit.read(p / "E_Seat.take.json")["shots"])

    def test_changed_ui_connection(self):
        g = audit.read(SAMPLE / "production/plans/C15_morning.api.json")
        ui = audit.read(SAMPLE / "workflows/C15_morning.json")
        ui["links"][0][2] += 1
        with self.assertRaisesRegex(ValueError, "connections"):
            audit.canvas(g, ui)

    def test_stale_handoff(self):
        # Modify an isolated copy of the index. Keep all checked-out receipts untouched.
        with TemporaryDirectory() as tmp:
            other = Path(tmp) / "R02"
            for part in ["production", "workflows"]:
                shutil.copytree(SAMPLE / part, other / part,
                                ignore=shutil.ignore_patterns("*.mp4", "*.wav", "*.zip"))
            filename = other / "production/index.json"
            index = audit.read(filename)
            src = next(iter(index["handoffs"].values()))
            src["src_sha256"] = "a" * 64
            filename.write_text(json.dumps(index), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "source changed"):
                audit.audit(other)


if __name__ == "__main__":
    unittest.main()
