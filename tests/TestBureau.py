import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src import bureau_guide as guide
from src.coffee import peak


class BureauTest(unittest.TestCase):
    def test_guide(self):
        self.assertEqual(19, len(guide.gift_guide()))
        person, = guide.gift_guide("alf")
        self.assertIn(person, guide.gift_guide(person["name_zh"]))

    def test_checklist(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(guide, "ROOT", Path(tmp)):
            (guide.ROOT / "configs").mkdir()
            game = guide.ROOT / "SilverPalace"
            exe = game / "Binaries/Win64/test.exe"
            (guide.ROOT / "configs/devices.json").write_text(json.dumps({"pc_full_path": str(exe)}))
            self.assertIn("note", guide.exploration_left())
            path = game / "Saved/LocalCache/BureauExploration.txt"
            path.parent.mkdir(parents=True)
            path.write_text("Dayfair Way\tChest\t3\t7\nOther\tChest\t1\t1\nDayfair Way\tBad\t8\t1")
            rows = guide.exploration_left("dayfair")["last_recorded"]
            self.assertEqual([3], [r["left"] for r in rows])

    def test_templates(self):
        peak.load_templates()
        frame = np.zeros((1440,2560,3), np.uint8)
        for key in peak.SEARCH:
            t = peak.T[key]
            x,y,*_ = peak.SEARCH[key]
            frame.fill(0)
            frame[y:y+t.shape[0],x:x+t.shape[1]] = t
            self.assertTrue(peak.seen(frame,key),key)

    def test_reserve(self):
        for free in range(301):
            self.assertLessEqual(peak.chest_count(free,50,12)*2, max(0, free-50))
        self.assertEqual(12, peak.chest_count(300,0,12))

    def test_no_repeat(self):
        s = Mock()
        runner = peak.Peak(s, 10, 1)
        runner.fraction = Mock(side_effect=[(18,300),(4,4),(18,300),(4,4)])
        runner.grab = Mock()
        with patch.object(peak,"seen",return_value=(1732,1320)):
            runner.rewards(None)
            with self.assertRaises(RuntimeError):
                runner.rewards(None)
        s.click.assert_called_once()

    def test_uncertain_selector(self):
        s = Mock()
        runner = peak.Peak(s, 10, 1)
        runner.fraction = Mock(side_effect=[(18,300),(4,4),(18,300),None])
        runner.grab = Mock()
        with patch.object(peak,"seen",return_value=(1732,1320)), self.assertRaises(RuntimeError):
            runner.rewards(None)
        s.click.assert_not_called()

    def test_walk_turns_towards_the_counter_without_overshooting(self):
        runner = peak.Peak(Mock(), 0, 1)
        for x, counts in ((1280+300, 1200), (1280-900, -1800)):
            with patch.object(peak, "find_marker", return_value=(x, 400)), \
                    patch.object(peak, "TaskRewardsSession") as session:
                runner.walk(None)
            session.return_value.turn.assert_called_once_with(counts)
        runner.s.key_down.assert_not_called()
