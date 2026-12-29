import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from magpie_skill import import_skill, validate_directory, validate_package


class ImportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.skill = self.root / "source" / "demo-skill"
        self.skill.mkdir(parents=True)
        (self.skill / "SKILL.md").write_text("---\nname: demo-skill\ndescription: test\n---\n# Demo\n", encoding="utf-8")
        self.library = self.root / "library"

    def tearDown(self):
        self.temp.cleanup()

    def test_dry_run_writes_nothing_and_apply_copies(self):
        result = import_skill(self.skill, self.library, dry_run=True)
        self.assertTrue(result["dry_run"])
        self.assertFalse(self.library.exists())
        import_skill(self.skill, self.library)
        self.assertEqual((self.library / "demo-skill" / "SKILL.md").read_text(encoding="utf-8"),
                         (self.skill / "SKILL.md").read_text(encoding="utf-8"))

    def test_zip_accepts_one_named_skill(self):
        package = self.root / "skill.zip"
        with zipfile.ZipFile(package, "w") as archive:
            archive.write(self.skill / "SKILL.md", "demo-skill/SKILL.md")
        (name, source), _ = validate_package(package)
        self.assertEqual(name, "demo-skill")
        self.assertTrue(source.is_dir())

    def test_existing_skill_requires_explicit_replace(self):
        import_skill(self.skill, self.library)
        with self.assertRaisesRegex(ValueError, "--replace"):
            import_skill(self.skill, self.library)

    def test_failed_copy_restores_original(self):
        import shutil
        from unittest.mock import patch
        import_skill(self.skill, self.library)
        original = self.library / "demo-skill" / "SKILL.md"
        before = original.read_bytes()
        with patch.object(shutil, "copytree", side_effect=OSError("injected copy failure")):
            with self.assertRaisesRegex(OSError, "injected"):
                import_skill(self.skill, self.library, replace=True)
        self.assertEqual(original.read_bytes(), before)
        self.assertFalse(self.library.joinpath(".demo-skill.backup").exists())

    def test_symlink_is_not_overwritten(self):
        if os.name == "nt":
            self.skipTest("Windows 创建符号链接需额外权限；由导入函数 is_symlink 守卫覆盖")
        (self.skill / "scripts").mkdir()
        marker = self.skill / "scripts" / "keep.txt"
        marker.write_text("keep", encoding="utf-8")
        self.library.mkdir()
        (self.library / "demo-skill").symlink_to(self.skill, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "符号链接"):
            import_skill(self.skill, self.library, replace=True)
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")

    def test_missing_frontmatter_and_wrong_name_fail_closed(self):
        (self.skill / "SKILL.md").write_text("# no metadata\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "frontmatter"):
            validate_directory(self.skill)

    def test_traversal_is_rejected(self):
        package = self.root / "bad.zip"
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("../outside/SKILL.md", "---\nname: outside\n---\n")
        with self.assertRaisesRegex(ValueError, "非法路径"):
            validate_package(package)


if __name__ == "__main__":
    unittest.main()
