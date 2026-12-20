import ast
import unittest
from pathlib import Path
import tomllib

import yaml


ROOT = Path(__file__).resolve().parents[1]


class TestReleasePackaging(unittest.TestCase):
    def test_profiles_use_the_release_git_repository(self):
        config = yaml.safe_load((ROOT / "pyappify.yml").read_text(encoding="utf-8"))
        self.assertEqual(config["name"], "ok-spa-global")
        self.assertTrue(config["profiles"])

        for profile in config["profiles"]:
            with self.subTest(profile=profile["name"]):
                sources = profile["update"]["sources"]
                self.assertEqual(
                    sources,
                    [
                        {"type": "github", "repo": "angelika3377/ok-spa-global"},
                    ],
                )
                github_sources = [
                    source
                    for source in sources
                    if source["type"] == "github"
                ]
                self.assertTrue(github_sources)
                for source in github_sources:
                    self.assertEqual(
                        profile.get("git_url", "").lower(),
                        f"https://github.com/{source['repo']}.git".lower(),
                        "The launcher and in-app update checks must use the same "
                        "Git repository as the published update packages.",
                    )

    def test_build_action_does_not_force_a_local_snapshot(self):
        workflow = yaml.load(
            (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        build = next(
            step
            for step in workflow["jobs"]["build"]["steps"]
            if step.get("id") == "build-app"
        )
        self.assertEqual(build["with"].get("use_git_url"), "true")
        self.assertEqual(build["with"].get("package_update"), "true")
        self.assertEqual(
            build["uses"],
            "ok-oldking/pyappify-action@b5cdc88a19d855e43e60810f1d93e1638f991323",
        )
        self.assertEqual(build["with"].get("version"), "v2.0.1")
        self.assertEqual(build["with"].get("build_setup"), "true")

        steps = workflow["jobs"]["build"]["steps"]
        build_index = next(i for i, step in enumerate(steps) if step.get("id") == "build-app")
        verify_index = next(
            i for i, step in enumerate(steps) if step.get("run") == "python test_http_setup.py pyappify_dist"
        )
        self.assertGreater(verify_index, build_index)

    def test_releases_are_drafts_and_never_lead_to_the_official_code(self):
        config = ast.parse((ROOT / "src" / "config.py").read_text(encoding="utf-8"))
        rid_values = [
            ast.literal_eval(value)
            for node in ast.walk(config)
            if isinstance(node, ast.Dict)
            for key, value in zip(node.keys, node.values)
            if isinstance(key, ast.Constant) and key.value == "mirrorchyan_rid"
        ]
        self.assertEqual(rid_values, [""])

        text = (ROOT / ".github" / "workflows" / "build.yml").read_text(encoding="utf-8")
        steps = yaml.load(text, Loader=yaml.BaseLoader)["jobs"]["build"]["steps"]
        release = next(step for step in steps if step.get("uses") == "softprops/action-gh-release@v2")
        self.assertEqual(release["with"]["draft"], "true")
        self.assertNotIn("mirrorchyan", text.lower())
        name = yaml.safe_load((ROOT / "pyappify.yml").read_text(encoding="utf-8"))["name"]
        self.assertEqual(text.count(f"pyappify_dist/{name}-win32-Global-update.json"), 2)

    def test_http_update_toolchain_is_pinned(self):
        requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        for line in (
            "ok-script[adb,default,ocr,qt]==3.0.31",
            "pyappify[standalone]==1.0.30",
            "websockets==17.4",
        ):
            self.assertIn(line, requirements)
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        qt = project["project"]["optional-dependencies"]["qt"]
        self.assertIn("ok-script[adb,default,ocr,qt]==3.0.31", qt)
        self.assertIn("pyappify[standalone]==1.0.30", qt)

        verifier = (ROOT / "test_http_setup.py").read_text(encoding="utf-8")
        self.assertIn('NAME = "ok-spa-global"', verifier)
        self.assertIn('verify(Path(sys.argv[1]).resolve(), "Global")', verifier)


if __name__ == "__main__":
    unittest.main()
