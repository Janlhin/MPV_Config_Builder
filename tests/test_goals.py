"""目标优先界面的数据（core/goals.py）与 /api/goals 接口。"""
import tempfile
import unittest
from pathlib import Path

from core.goals import CONFLICT_FIXES, goal_catalog
from core.i18n import set_lang
from webui import api


def _opt(goals, gid, oid):
    g = next(x for x in goals if x["id"] == gid)
    return next(o for o in g["options"] if o["id"] == oid)


class GoalCatalogTest(unittest.TestCase):
    def tearDown(self):
        set_lang(None)

    def test_four_goals_each_start_with_leave(self):
        goals = goal_catalog(None)
        self.assertEqual([g["id"] for g in goals], ["sharp", "smooth", "subs", "power"])
        for g in goals:
            self.assertEqual(g["options"][0]["id"], "leave")
            self.assertEqual(g["options"][0]["values"], {})

    def test_light_turns_off_shaders(self):
        # 从「均衡 / 最强」退回「轻度」时，旧的 glsl-shaders 必须被注释掉
        self.assertIn("glsl-shaders", _opt(goal_catalog(None), "sharp", "light")["disable"])

    def test_shaders_resolved_against_real_files(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "shaders" / "FSRCNNX").mkdir(parents=True)
            (Path(d) / "shaders" / "FSRCNNX" / "FSRCNNX_x2_8_0_4_1.glsl").write_text("x")
            goals = goal_catalog(d, "live")
            bal = _opt(goals, "sharp", "balanced")
            self.assertTrue(bal["available"])
            self.assertIn("FSRCNNX_x2_8_0_4_1.glsl", bal["values"]["glsl-shaders"])
            anime = _opt(goal_catalog(d, "anime"), "sharp", "balanced")
            self.assertFalse(anime["available"])
            self.assertTrue(anime["note"])

    def test_interpolation_needs_script(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(_opt(goal_catalog(d), "smooth", "interp")["available"])
            (Path(d) / "vs").mkdir()
            (Path(d) / "vs" / "MEMC_RIFE_NV.vpy").write_text("x")
            interp = _opt(goal_catalog(d), "smooth", "interp")
            self.assertTrue(interp["available"])
            self.assertIn("MEMC_RIFE_NV.vpy", interp["values"]["vf"])

    def test_both_languages_have_text(self):
        for lang in ("zh", "en"):
            set_lang(lang)
            for g in goal_catalog(None):
                self.assertTrue(g["title"] and g["sub"] and g["tile"])
                for o in g["options"]:
                    self.assertTrue(o["label"] and o["desc"] and o["cost"])

    def test_fixes_only_for_known_rules(self):
        from core import conflicts
        src = Path(conflicts.__file__).read_text(encoding="utf-8")
        for rid, fix in CONFLICT_FIXES.items():
            self.assertIn('"%s"' % rid, src)
            self.assertTrue(fix["values"] or fix["disable"])


class GoalsEndpointTest(unittest.TestCase):
    def test_endpoint(self):
        r = api.dispatch(api.Request("/api/goals", "GET", {"content": "anime"}))
        self.assertEqual(r.status, 200)
        self.assertTrue(r.payload["ok"])
        self.assertEqual(len(r.payload["goals"]), 4)
        self.assertIn("interp_needs_sync", r.payload["fixes"])


if __name__ == "__main__":
    unittest.main()
