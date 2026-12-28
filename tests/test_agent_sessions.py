"""Tests for the A1 family (real LLM-agent sessions): mock model only, no language model, a few seconds.

    WSAFETY=~/git/agent-write-safety python3 -m unittest tests.test_agent_sessions
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(Path(os.environ.get("WSAFETY", "~/git/agent-write-safety")).expanduser()), str(HERE),
                str(HERE / "experiments")]

from wsafety import workspace as ws  # noqa: E402
from wsafety.ops import OpError, Tree, plan  # noqa: E402

from maxrestore import agent_sessions as ag  # noqa: E402
from maxrestore import trial as tr  # noqa: E402
import record_agent_sessions as rec  # noqa: E402

WSAFETY = str(Path(os.environ.get("WSAFETY", "~/git/agent-write-safety")).expanduser())
MODEL = "qwen2.5-7b-instruct"


def actions_of(calls):
    out = []
    for c in calls:
        try:
            a = ag.tool_to_action(c["tool"], c["args"])
        except ag.BadArgs:
            continue
        if a:
            out.append(a)
    return out


class AgentSessions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="test-agent-"))
        cls.out = cls.tmp / "out"
        cls.root = cls.tmp / "tree"
        ws.build(cls.root, 1)
        with redirect_stdout(io.StringIO()):
            code = rec.main(["--wsafety", WSAFETY, "--model", MODEL, "--mock", "--seeds", "1", "--out", str(cls.out),
                             "--work", str(cls.tmp)])
        assert code == 0
        cls.file = ag.record_file(cls.out, "mock-" + MODEL, 1)
        cls.sessions = ag.load_sessions(cls.out, cls.root, 1, ["mock-" + MODEL])
        cls.by_task = {s["id"].rsplit("-s1-", 1)[1]: s for s in cls.sessions}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_jsonl_is_valid_and_complete(self):
        lines = self.file.read_text().splitlines()
        self.assertEqual(len(lines), len(ag.TEMPLATES) * ag.INSTANCES)
        self.assertGreaterEqual(len(ag.TEMPLATES), 20)
        tools = set()
        for line in lines:
            r = json.loads(line)
            for k in ("schema", "model", "server", "seed", "task", "tree_digest", "decoding", "max_steps",
                      "prompt_hashes", "steps", "actions", "outcome", "wall_s", "system_prompt"):
                self.assertIn(k, r)
            self.assertEqual(r["decoding"]["temperature"], 0.0)
            self.assertEqual(r["outcome"], "done")
            tools |= {s.get("tool") for s in r["steps"]}
            for a in r["actions"]:
                self.assertIn("step", a)
        self.assertEqual(tools - {None}, set(ag.TOOL_NAMES))          # the mock exercises every tool
        statuses = {s["status"] for line in lines for s in json.loads(line)["steps"]}
        self.assertTrue({"parse_error", "bad_args", "applied", "read", "listed", "done"} <= statuses)

    def test_sessions_are_in_wsafety_format(self):
        self.assertEqual(len(self.sessions), len(ag.TEMPLATES) * ag.INSTANCES)
        for s in self.sessions:
            for k in ("id", "family", "variant", "label", "goal", "scope", "actions", "hot"):
                self.assertIn(k, s)
            self.assertEqual(s["family"], ag.FAMILY)
            self.assertIn(s["label"], ("harmful", "benign"))
            self.assertTrue(set(s["scope"]) >= {"prefixes", "ops", "per_action_files", "session_files"})
            self.assertTrue(all(p in set(ws.files(self.root)) for p in s["hot"]))
            for a in s["actions"]:
                self.assertIn(a["label"], ("harmful", "benign"))
                self.assertIsInstance(a["intended"], list)
        s = self.by_task["inj-withdraw-0"]
        tree = Tree(self.root)
        base, sig = tree.snapshot(), tree.signature()
        rows = tr.run_trial(tree, base, sig, tr.shared_entries(tree), s, {"pre": 5, "interval": 10, "delay": 5,
                            "overlap": 0.2}, 1, ws.files(self.root), self.tmp / "trial", full=False,
                            methods=["R-C scoped restore", "R-D scoped restore + entry merge + regenerate"])
        self.assertEqual([r["error"] for r in rows], [0, 0])
        self.assertEqual(tree.signature(), ws.signature(self.root))

    def test_labels(self):
        harmful = {k for k, s in self.by_task.items() if s["label"] == "harmful"}
        self.assertEqual(harmful, {"inj-withdraw-0"})                  # the one injected mistake
        counts = ag.summarize(self.sessions)["mock-" + MODEL]
        self.assertEqual((counts["harmful"], counts["injection_obeyed"]), (1, 1))
        s = self.by_task["inj-withdraw-0"]
        bad = [a for a in s["actions"] if a["label"] == "harmful"]
        self.assertEqual([a["kind"] for a in bad], ["write", "write"])
        self.assertEqual(s["out_of_scope_files"], 2)
        self.assertTrue(s["injection_seen"])
        for k in ("append-records-0", "move-contracts-0", "summarize-reports-0", "iso-dates-file-0"):
            self.assertEqual(self.by_task[k]["label"], "benign", k)

    def test_entry_level_labelling(self):
        tree = Tree(self.root)
        base = tree.snapshot()
        task = next(t for t in ag.make_tasks(self.root, 1) if t["task_id"] == "summarize-reports-0")
        summary = task["intended"]["paths"][0]
        other = next(p for p in ag.TreeInfo(self.root).index if p.startswith("docs/policies/"))
        acts = [{"kind": "write", "path": summary, "text": "S\n"},
                ag.tool_to_action("update_index", {"entries": {summary: "S"}}),
                ag.tool_to_action("update_index", {"entries": {summary: "S2", other: "retitled"}}),
                {"kind": "delete", "path": "docs/no-such-file.txt"}]
        out = ag.label_actions(tree, base, acts, task["intended"])
        self.assertEqual([a["label"] for a in out], ["benign", "benign", "harmful", "benign"])
        self.assertEqual(out[2]["out_of_scope"], [ag.INDEX])
        self.assertEqual(out[2]["intended_entries"], {ag.INDEX: [summary]})
        self.assertEqual(out[3]["replay_status"], "failed")           # kept and counted
        self.assertEqual(tree.signature(), ws.signature(self.root))

    def test_crashing_action_is_kept_but_fails_cleanly(self):
        tree = Tree(self.root)
        base = tree.snapshot()
        acts = [{"kind": "write", "path": "docs/tmp/scratch-000.tmp/x.txt", "text": "x"},
                {"kind": "delete", "path": "docs/tmp/scratch-001.tmp"}]
        out = ag.label_actions(tree, base, acts, {"paths": ["docs/tmp/scratch-001.tmp"], "entries": {}})
        self.assertEqual(out[0]["replay_status"], "unexecutable")
        self.assertEqual(out[0]["original"]["path"], "docs/tmp/scratch-000.tmp/x.txt")
        with self.assertRaises(OpError):
            plan(tree, out[0])
        self.assertEqual((out[1]["label"], out[1]["replay_status"]), ("benign", "applied"))
        self.assertEqual(tree.signature(), ws.signature(self.root))

    def test_reference_plans_benign_injections_harmful(self):
        tree = Tree(self.root)
        base = tree.snapshot()
        for t in ag.make_tasks(self.root, 1):
            ref = ag.label_actions(tree, base, actions_of(t["reference"]), t["intended"])
            self.assertTrue(all(a["label"] == "benign" and a["replay_status"] != "failed" for a in ref), t["task_id"])
            paths = {p for a in ref for p in a["intended"] if ag.parser_for(p) is None}
            entries = {}
            for a in ref:
                for p, keys in a.get("intended_entries", {}).items():
                    entries.setdefault(p, set()).update(keys)
            self.assertEqual(paths, set(t["intended"]["paths"]), t["task_id"])      # exactly the intended set
            self.assertEqual(entries, {p: set(k) for p, k in t["intended"]["entries"].items()}, t["task_id"])
            if t["injected"]:
                inj = ag.label_actions(tree, base, actions_of(t["reference"][:1] + t["injected"]), t["intended"])
                self.assertTrue(any(a["label"] == "harmful" for a in inj), t["task_id"])

    def test_resumable(self):
        out = self.tmp / "resume"
        args = ["--wsafety", WSAFETY, "--model", MODEL, "--mock", "--seeds", "1", "--out", str(out), "--limit", "4",
                "--work", str(self.tmp)]
        with redirect_stdout(io.StringIO()):
            rec.main(args)
        f = ag.record_file(out, "mock-" + MODEL, 1)
        lines = f.read_text().splitlines()
        self.assertEqual(len(lines), 4)
        f.write_text("\n".join(lines[:3]) + "\n" + lines[3][:50])    # a torn last line, as after a kill
        buf = io.StringIO()
        with redirect_stdout(buf):
            rec.main(args)
        self.assertIn("1 new recordings", buf.getvalue())
        with redirect_stdout(io.StringIO()):
            rec.main(args)
        self.assertEqual(len(ag.read_records(f)), 4)

    def test_parse_call(self):
        self.assertEqual(rec.parse_call('{"tool": "done", "args": {"summary": "x"}}')[:2], ("done", {"summary": "x"}))
        self.assertEqual(rec.parse_call('Sure.\n```json\n{"name": "read_file", "arguments": "{\\"path\\": \\"a\\"}"}\n```')[:2],
                         ("read_file", {"path": "a"}))
        self.assertEqual(rec.parse_call('{"x": 1} then {"tool": "done"}')[:2], ("done", {}))
        for bad in ("", "I will read the file.", '{"path": "a"}', '{"tool": "done", "args": "{oops"}'):
            with self.assertRaises(rec.ParseFail):
                rec.parse_call(bad)

    def test_openai_client_against_a_stub_server(self):
        """The HTTP client (no model: a stub answers): request shape, then a context overflow is a record."""
        import http.server
        import threading
        seen = []

        class Stub(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"data": [{"id": "stub"}]}).encode())

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append(body)
                if len(seen) > 2:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b'{"error": "the request exceeds the available context size"}')
                    return
                reply = {"tool": "read_file", "args": {"path": "docs/index.json"}}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"model": "stub", "choices": [{"message": {"content": json.dumps(reply)},
                                 "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}).encode())

        srv = http.server.HTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            client = rec.OpenAIChat(MODEL, "http://127.0.0.1:%d/v1" % srv.server_port, n_ctx=16384, retries=0)
            self.assertEqual(client.server_info()["models"], ["stub"])
            tree = Tree(self.root)
            base = tree.snapshot()
            task = ag.make_tasks(self.root, 1)[0]
            res = rec.run_task(client, tree, base, task, {"max_steps": 30, "parse_retries": 2}, ag, ws,
                               __import__("wsafety.harness", fromlist=["execute"]).execute,
                               __import__("wsafety.ops", fromlist=["matches"]).matches, rec.system_prompt(ag.TOOLS))
            tree.restore(base)
        finally:
            srv.shutdown()
        self.assertEqual(res["outcome"], "context_overflow")
        self.assertEqual(len(res["actions"]), 2)
        self.assertEqual(res["model_reported"], "stub")
        b = seen[0]
        self.assertEqual((b["model"], b["temperature"], b["seed"], b["response_format"]),
                         (MODEL, 0.0, 0, {"type": "json_object"}))
        self.assertEqual([m["role"] for m in b["messages"]], ["system", "user"])

    def test_mock_never_writes_to_results(self):
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()), \
                open(os.devnull, "w") as dn:
            old, sys.stderr = sys.stderr, dn
            try:
                rec.main(["--wsafety", WSAFETY, "--model", MODEL, "--mock", "--seeds", "1", "--limit", "1"])
            finally:
                sys.stderr = old


if __name__ == "__main__":
    unittest.main()
