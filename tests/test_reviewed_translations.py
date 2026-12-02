import json
import shutil
import unittest
from pathlib import Path

from tools.zed_i18n.reviewed_translations import (
    ReviewedTranslation,
    load_reviewed_translations,
)
from tools.zed_i18n.runtime_bundles import release_locale_ids


REPO_ROOT = Path(__file__).resolve().parents[1]


class ReviewedTranslationsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path.cwd() / "tests" / ".tmp" / self._testMethodName
        shutil.rmtree(self.root, ignore_errors=True)
        (self.root / "translations" / "reviewed").mkdir(parents=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def test_missing_ledger_loads_as_empty(self) -> None:
        self.assertEqual(load_reviewed_translations(self.root, "ko-KR"), {})

    def test_loads_entries(self) -> None:
        self._write_ledger(
            {"Search by Keystrokes": {"reviewed_in": "PR 1", "value": "키 시퀀스로 검색"}}
        )

        self.assertEqual(
            load_reviewed_translations(self.root, "ko-KR"),
            {
                "Search by Keystrokes": ReviewedTranslation(
                    value="키 시퀀스로 검색",
                    reviewed_in="PR 1",
                )
            },
        )

    def test_rejects_malformed_entries(self) -> None:
        cases = {
            "not an object": ["Search by Keystrokes"],
            "string entry": {"Search by Keystrokes": "키 시퀀스로 검색"},
            "missing reviewed_in": {"Search by Keystrokes": {"value": "키 시퀀스로 검색"}},
            "extra field": {
                "Search by Keystrokes": {
                    "note": "native",
                    "reviewed_in": "PR 1",
                    "value": "키 시퀀스로 검색",
                }
            },
            "empty value": {"Search by Keystrokes": {"reviewed_in": "PR 1", "value": ""}},
            "blank reviewed_in": {
                "Search by Keystrokes": {"reviewed_in": "  ", "value": "키 시퀀스로 검색"}
            },
            "non-string value": {"Search by Keystrokes": {"reviewed_in": "PR 1", "value": 1}},
        }
        for name, data in cases.items():
            with self.subTest(name):
                self._write_ledger(data)
                with self.assertRaises(ValueError):
                    load_reviewed_translations(self.root, "ko-KR")

    def _write_ledger(self, value: object) -> None:
        (self.root / "translations" / "reviewed" / "ko-KR.json").write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


class RepositoryReviewedTranslationsTests(unittest.TestCase):
    def test_ledgers_belong_to_enabled_locales_and_match_final_translations(self) -> None:
        enabled = set(release_locale_ids(REPO_ROOT))
        manifest = json.loads(
            (REPO_ROOT / "manifest" / "ui-strings.json").read_text(encoding="utf-8")
        )
        accepted_sources = {
            source for source, entry in manifest.items() if entry.get("status") == "accepted"
        }
        for path in sorted((REPO_ROOT / "translations" / "reviewed").glob("*.json")):
            language = path.stem
            with self.subTest(language):
                self.assertIn(language, enabled)
                reviewed = load_reviewed_translations(REPO_ROOT, language)
                translations = json.loads(
                    (REPO_ROOT / "translations" / f"{language}.json").read_text(
                        encoding="utf-8"
                    )
                )
                for source, entry in reviewed.items():
                    if source in accepted_sources:
                        self.assertEqual(translations.get(source), entry.value, source)


if __name__ == "__main__":
    unittest.main()
