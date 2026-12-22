import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_integration.py"
RECORD = "docs/insert_qc_sources.md"
MARKED_CODE = "// Insert qc start\nfun openNotes() = NotesScreen()\n// Insert qc end\n"
READER_CODE = "// Insert qc start\nfun openReader() = ReaderScreen()\n// Insert qc end\n"


class CheckIntegrationTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.notes = {
            "id": "notes",
            "source": "https://github.com/demo/notes",
            "revision": "a" * 40,
            "owned": ["app/Notes.kt"],
            "marked": ["app/Home.kt"],
            "shared": ["app/Common.kt"],
            "tokens": ["NotesScreen"],
        }
        self.reader = {
            "id": "reader",
            "source": "https://github.com/demo/reader",
            "revision": "b" * 64,
            "owned": ["app/reader"],
            "marked": ["app/Home.kt"],
            "shared": ["app/Common.kt"],
            "tokens": ["ReaderScreen"],
        }
        self.write("app/Notes.kt", "class NotesScreen\n")
        self.write("app/reader/Reader.kt", "class ReaderScreen\n")
        self.write("app/Home.kt", MARKED_CODE + READER_CODE)
        self.write("app/Common.kt", "class Common\n")

    def write(self, path, content):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def write_records(self, *records, path=RECORD):
        sections = [f"```android-integration\n{json.dumps(record)}\n```" for record in records]
        self.write(path, "# 集成记录\n\n" + "\n\n维护说明。\n\n".join(sections) + "\n")

    def check(self, *args, code=0, mentions=()):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--root", str(self.root), *args],
            cwd=self.root,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=15,
        )
        output = result.stdout.decode("utf-8", errors="replace")
        self.assertEqual(result.returncode, code, output)
        for expected in mentions:
            self.assertIn(expected, output)

    def test_multiple_records_can_share_host_and_shared_files(self):
        self.write_records(self.notes, self.reader)
        self.check()
        self.write_records(self.notes, self.reader, path="docs/custom.md")
        (self.root / RECORD).unlink()
        self.check("--record", "docs/custom.md")

    def test_missing_paths_and_empty_marked_file_fail(self):
        self.write_records(self.notes)
        (self.root / "app/Notes.kt").unlink()
        self.check(code=1, mentions=("Notes.kt",))
        self.write("app/Notes.kt", "class NotesScreen\n")
        self.write("app/Home.kt", "fun openHome() = Unit\n")
        self.check(code=1, mentions=("Home.kt",))

    def test_owned_directory_conflicts_with_another_sources_owned_file(self):
        notes = {**self.notes, "owned": ["app/reader/Reader.kt"]}
        self.write_records(self.reader, notes)
        self.check(code=1, mentions=("reader",))

    def test_exclusive_folder_cannot_contain_a_retained_file(self):
        self.write_records({**self.reader, "shared": ["app/reader/Reader.kt"]})
        self.check(code=1, mentions=("Reader.kt",))

    def test_source_token_must_be_inside_a_marker_pair_in_each_host(self):
        self.write_records(self.notes, self.reader)
        self.write("app/Home.kt", READER_CODE + "fun stale() = NotesScreen()\n")
        self.check(code=1, mentions=("Home.kt", "notes"))

    def test_record_without_markers_checks_paths_only(self):
        self.write_records({**self.notes, "marked": [], "tokens": []})
        self.check()
        self.check("--removed", "notes", "--scope", "app", code=1, mentions=("tokens",))

    def test_incomplete_or_invalid_records_fail(self):
        cases = {
            "prose only": "# 集成记录\n\n没有机器可读记录。\n",
            "bad JSON": "```android-integration\n{not json}\n```\n",
            "duplicate field": '```android-integration\n{"id": "x", "id": "y"}\n```\n',
            "unclosed record": "```android-integration\n" + json.dumps(self.notes),
        }
        for name, document in cases.items():
            with self.subTest(name=name):
                self.write(RECORD, document)
                self.check(code=1)
        records = {
            "duplicate ID": (self.notes, self.notes),
            "short revision": ({**self.notes, "revision": "abcdef"},),
            "outside path": ({**self.notes, "owned": ["../outside.kt"]},),
            "drive path": ({**self.notes, "marked": ["C:\\outside.kt"]},),
            "absolute path": ({**self.notes, "shared": ["/outside.kt"]},),
            "invalid type": ({**self.notes, "owned": "app/Notes.kt"},),
            "empty tokens": ({**self.notes, "tokens": []},),
        }
        for name, entries in records.items():
            with self.subTest(name=name):
                self.write_records(*entries)
                self.check(code=1)

    def test_markers_only_accepts_comment_styles_and_ignores_strings_and_outputs(self):
        self.write("app/Code.kt", 'val text = """\n// Insert qc start\n"""\n')
        self.write("app/Build.gradle.kts", "\t// Insert qc start  \nplugins {}\n// Insert qc end\n")
        self.write("app/Layout.xml", "<root>\n <!-- Insert qc start --> \n <view />\n <!-- Insert qc end -->\n</root>\n")
        self.write("app/Rules.pro", " # Insert qc start\n-keep class Example\n# Insert qc end\n")
        self.write("app/Versions.toml", '# Insert qc start\nexample = "1"\n# Insert qc end\n')
        for directory in ("build", ".git"):
            self.write(f"app/{directory}/Generated.kt", "// Insert qc end\n")
        self.check("--markers-only", "--scope", "app")

    def test_markers_only_reports_unpaired_and_nested_markers(self):
        invalid_contents = (
            "fun openHome() = Unit\n// Insert qc start\n",
            "fun openHome() = Unit\n// Insert qc end\n",
            "// Insert qc start\n// Insert qc start\nfun openHome() = Unit\n// Insert qc end\n// Insert qc end\n",
            "// Insert qc start\n \n// Insert qc end\n",
        )
        for content in invalid_contents:
            with self.subTest(content=content):
                self.write("app/Home.kt", content)
                self.check("--markers-only", "--scope", "app/Home.kt", code=1, mentions=("Home.kt",))

    def test_removed_requires_owned_paths_gone_and_shared_files_preserved(self):
        self.write_records(self.notes, self.reader)
        self.check("--removed", "notes", "--scope", "app", code=1, mentions=("Notes.kt",))
        (self.root / "app/Notes.kt").unlink()
        self.write("app/Home.kt", READER_CODE)
        self.check("--removed", "notes", "--scope", "app")
        self.write("app/Home.kt", "fun openHome() = Unit\n")
        self.check("--removed", "notes", "--scope", "app", code=1, mentions=("reader", "Home.kt"))
        self.write("app/Home.kt", READER_CODE)
        (self.root / "app/Common.kt").unlink()
        self.check("--removed", "notes", "--scope", "app", code=1, mentions=("Common.kt",))

    def test_removed_finds_tokens_in_scope_and_marked_files_outside_scope(self):
        self.write_records(self.notes)
        (self.root / "app/Notes.kt").unlink()
        self.write("app/Home.kt", "fun openHome() = NotesScreen()\n")
        self.check("--removed", "notes", "--scope", "app/reader", code=1, mentions=("Home.kt",))
        self.write("app/Home.kt", "fun openHome() = Unit\n")
        self.write("app/reader/Reader.kt", "val screen = NotesScreen()\n")
        self.check("--removed", "notes", "--scope", "app/reader", code=1, mentions=("Reader.kt",))

    def test_removal_checks_binary_names_and_extra_flavors_without_reading_binary(self):
        self.write_records({**self.notes, "tokens": ["qc_notes_", "NotesScreen"]})
        (self.root / "app/Notes.kt").unlink()
        self.write("app/Home.kt", READER_CODE)
        self.write("pro/values/strings.xml", "<resources>\n<string name=\"qc_notes_title\"/>\n</resources>")
        (self.root / "app/qc_notes_logo.webp").write_bytes(b"\xff\x01")
        self.check("--removed", "notes", "--scope", "app", "--scope", "pro", code=1,
                   mentions=("qc_notes_logo.webp", "strings.xml:2"))

    def test_removal_and_markers_require_explicit_scope(self):
        self.check("--markers-only", code=2)
        self.check("--removed", "notes", code=2)
        self.check("--markers-only", "--scope", "app/Common.kt", code=1)
        self.check("--markers-only", "--scope", "../", code=1)

    def test_read_only_checks_preserve_project_and_report_flavor_lines(self):
        self.write_records(self.notes)
        self.write("app/src/pro/AndroidManifest.xml", "<manifest>\n    <!-- Insert qc end -->\n</manifest>")

        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        self.check()
        self.check("--scope", "app", code=1, mentions=("app/src/pro/AndroidManifest.xml:2",))
        self.check("--removed", "notes", "--scope", "app", code=1)
        self.assertEqual(snapshot(), before)

    def test_final_default_strings_ignore_existing_translations_and_comments(self):
        self.write_records(self.notes)
        self.write("app/src/main/res/values/strings.xml", """<resources>
    <string name="home">Home</string>
    <!-- Insert qc start -->
    <string name="qc_notes_title" translatable="false">Notes <b>%1$s</b></string>
    <string name="qc_reader_title" translatable="false">Reader</string>
    <!-- Insert qc end -->
</resources>""")
        self.write("app/src/main/res/values-fr/strings.xml", '<resources><string name="home">Accueil</string></resources>')
        self.check("--scope", "app", "--string-prefix", "qc_notes_", "--string-prefix", "qc_reader_",
                   mentions=("Integration strings: 2",))

    def test_misplaced_or_translatable_strings_only_fail_requested_check(self):
        self.write_records(self.notes)
        self.write("app/src/main/res/values/strings.xml", """<resources>
    <string name="qc_title">Title</string>
    <string name="home">Home</string>
</resources>""")
        self.write("app/src/main/res/values-fr/strings.xml",
                   '<resources><item type="string" name="qc_title">Titre</item></resources>')
        self.write("app/src/pro/res/values/more.xml",
                   '<resources><string name="qc_other" translatable="false">Other</string></resources>')
        self.check("--scope", "app")
        self.check("--scope", "app", "--string-prefix", "qc_", code=1,
                   mentions=("final string block", 'translatable="false"', "duplicate string qc_title",
                             "values-fr/strings.xml", "values/more.xml", "only in res/values/strings.xml"))

    def test_string_scope_includes_flavor_overrides_but_keeps_modules_independent(self):
        xml = '<resources><string name="qc_title" translatable="false">Title</string></resources>'
        self.write("app/src/main/res/values/strings.xml", xml)
        self.write("other/src/main/res/values/strings.xml", xml)
        self.check("--markers-only", "--scope", "app", "--scope", "other", "--string-prefix", "qc_")
        self.write("app/src/pro/res/values/strings.xml", xml)
        self.check("--markers-only", "--scope", "app", "--string-prefix", "qc_", code=1,
                   mentions=("duplicate string qc_title", "main source set"))

    def test_string_prefix_requires_explicit_live_scope_and_matches(self):
        self.check("--string-prefix", "qc_", code=2)
        self.check("--scope", "app", "--string-prefix", "", code=2)
        self.check("--scope", "app", "--removed", "notes", "--string-prefix", "qc_", code=2)
        self.check("--markers-only", "--scope", "app", "--string-prefix", "qc_", code=1,
                   mentions=("No string definitions",))

    def test_unknown_option_is_a_cli_usage_error(self):
        self.check("--unknown-option", code=2)


if __name__ == "__main__":
    unittest.main()
