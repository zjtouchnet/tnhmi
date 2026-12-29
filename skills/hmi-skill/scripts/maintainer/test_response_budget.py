"""Exercise byte limits and restart from disk under isolated Python."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from response_budget import brief_receipt, render


class BudgetTests(unittest.TestCase):
    def test_long_lua_receipt_keeps_failures_and_unfamiliar_evidence(self):
        files = [dict(path=f"pages/p{i}.lua", before="a", after="b", identity=None,
                      changes=1, luaSyntax="passed", pairedPageSha256="c") for i in range(96)]
        for kind in ("hmi-file-apply", "hmi-file-undo"):
            receipt = dict(kind=kind, success=True, files=files, warnings=["review"])
            brief = brief_receipt(receipt)
            self.assertEqual(brief["filesOmitted"], 92)
            self.assertEqual(brief["warnings"], ["review"])
            self.assertEqual(brief["files"], files[:2]+files[-2:])
            self.assertEqual(len(receipt["files"]), 96)
            self.assertEqual(len(brief_receipt(dict(receipt, success=False))["files"]), 96)
            for extra in [dict(luaSyntax="unavailable"),dict(warning=True),dict(path="pages/p.tui")]:
                altered = [dict(files[0], **extra)] + files[1:]
                self.assertEqual(brief_receipt(dict(receipt, files=altered))["files"], altered)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def cli(self, script, *args, ok=True):
        run = subprocess.run([sys.executable, "-I", "-B", SCRIPTS / (script+".py"), *args],
                             cwd=self.root, capture_output=True, timeout=30)
        self.assertEqual(run.returncode == 0, ok, (run.stdout[:250], run.stderr[:250]))
        return json.loads(run.stdout)

    def test_brief_keeps_warnings_failures_and_unknown_counts(self):
        row = dict(success=True, steps=[dict(tempRefMap=[{"id": "a"}])],
                   changeImpact=dict(objects=dict(samples=[1, 2], omitted=3),
                                     references=dict(samples=[3]), writeImpact=dict(added=1),
                                     reviews=dict(samples=["manual"])))
        before = json.dumps(row)
        small = brief_receipt(row)
        self.assertEqual(json.dumps(row), before)
        self.assertEqual(small["changeImpact"]["objects"], {"omitted": 5})
        self.assertEqual(small["changeImpact"]["references"], {"omitted": 1})
        for key in ("writeImpact", "reviews"):
            self.assertEqual(small["changeImpact"][key], row["changeImpact"][key])
        self.assertEqual(small["steps"], [dict(tempRefCount=None, tempRefOmitted=None)])
        failed = dict(row, success=False)
        self.assertIs(brief_receipt(failed), failed)

    def test_prepared_task_keeps_review_and_complete_local_map(self):
        row = dict(success=True, state="prepared", tasks=[
            dict(tempRefMap={"label": "la1", "meter": "lc1"}, questions=["check"],
                 writeAddressChanged=True)])
        task = brief_receipt(row)["tasks"][0]
        self.assertEqual(task, dict(questions=["check"], writeAddressChanged=True,
                                    tempRefCount=2, tempRefOmitted=2))
        self.assertEqual(row["tasks"][0]["tempRefMap"]["meter"], "lc1")

    def test_unicode_boundaries_and_stale_cursor(self):
        value = {"payload": "量程😀\\\n"*1500}
        cursor, text, count = None, "", 0
        while True:
            raw = render(value, 1024, cursor)
            self.assertLessEqual(len(raw.encode()) + 2, 1024)
            page = json.loads(raw)
            for part in page["parts"]:
                self.assertEqual(part["path"], ["payload"])
                self.assertEqual(part["offset"], len(text))
                text += part["text"]
            count += 1
            cursor = page["nextCursor"]
            if not cursor:
                break
        self.assertGreater(count, 10)
        self.assertEqual(text, value["payload"])
        first = json.loads(render(value, 1024))["nextCursor"]
        for different, budget in (({"payload": text+"!"}, 1024), (value, 2048), (value, 0)):
            with self.assertRaises(ValueError):
                render(different, budget, first)

    def test_subtree_and_page_list(self):
        receipt = self.root/"result.json"
        receipt.write_text(json.dumps({"props.1": [{"text": "ok"}], "private": "NOT_REQUESTED"*800}))
        self.assertEqual(self.cli("response_budget", receipt, "--path", "props.1", "0"), {"text": "ok"})
        self.cli("response_budget", receipt, "--path", "props.1", "-1", ok=False)
        brief = self.cli("response_budget", receipt, "--summary")
        self.assertEqual(brief["keys"]["props.1"], 1)
        self.assertNotIn("NOT_REQUESTED", str(brief))
        receipt.write_bytes(b'{"x":1,"x":2}')
        self.cli("response_budget", receipt, ok=False)
        page = self.root/"overview.tui"
        shutil.copy(SCRIPTS.parent/"assets/examples/local-monitoring/pages/overview.tui", page)
        original = page.read_bytes()
        args = ("--page", page, "--max-bytes", "1024")
        first = self.cli("page_builder", "list", *args)
        self.assertTrue(first["paged"])
        self.cli("page_builder", "list", *args, "--cursor", first["nextCursor"])
        self.cli("page_builder", "update", *args, "--cursor", first["nextCursor"], ok=False)
        self.assertEqual(page.read_bytes(), original)

    def test_query_cursor_and_cache(self):
        site = self.root/"project"
        shutil.copytree(SCRIPTS.parent/"assets/examples/local-monitoring", site)
        cache = self.root/"cache"
        cache.mkdir()
        args = ("focus", site, "--point", "1001", "--cache-dir", cache, "--max-bytes", "1024")
        page = self.cli("hmi", *args)
        self.assertTrue(page["paged"])
        cursor = page["nextCursor"]
        more = self.cli("hmi", *args, "--cursor", cursor)
        self.assertEqual(page["sha256"], more["sha256"])
        page_file = site/"pages/overview.tui"
        page_file.write_bytes(page_file.read_bytes()+b" ")
        self.cli("hmi", *args, "--cursor", cursor, ok=False)
        rejected = subprocess.run([sys.executable, "-I", "-B", SCRIPTS/"hmi.py", "workflow", site,
                                   "advance", "--work-dir", cache, "--cursor", cursor], capture_output=True)
        self.assertEqual(rejected.returncode, 2)
        self.assertIn(b"--cursor", rejected.stderr)

    def test_draft_restart_partial_module_and_drift(self):
        source = self.root/"table.csv"
        source.write_bytes(b"initial")
        job = self.root/"draft"
        def draft(*args, ok=True):
            return self.cli("draft_parts", job, "--source", source, *args, ok=ok)
        draft("--init", "../bad.py", ok=False)
        self.assertFalse(job.exists())
        self.assertEqual(draft("--init", "core.py", "page.json")["next"], "core.py")
        core = job/"core.py"
        core.write_bytes(b"def build(")
        interrupted = draft()
        self.assertEqual(interrupted["state"], "review")
        draft("--seal", "core.py", "--sha256", interrupted["sha256"], ok=False)
        core.write_bytes(b"raise RuntimeError('never run')")
        draft("--seal", "core.py", "--sha256", interrupted["sha256"], ok=False)
        seal = ("--seal", "core.py", "--sha256", draft()["sha256"])
        self.assertEqual(draft(*seal)["next"], "page.json")
        self.assertEqual(draft(*seal)["completed"], 1)
        (job/"page.json").write_bytes(b'{"k":1,"k":2}')
        draft("--seal", "page.json", "--sha256", draft()["sha256"], ok=False)
        (job/"page.json").write_bytes(b'{"k":1}')
        draft("--seal", "page.json", "--sha256", draft()["sha256"])
        self.assertEqual(draft()["state"], "drafts_sealed")
        source.write_bytes(b"changed")
        draft(ok=False)
        source.write_bytes(b"initial")
        core.write_bytes(b"# manual edit")
        draft(ok=False)
        self.assertEqual(core.read_bytes(), b"# manual edit")
