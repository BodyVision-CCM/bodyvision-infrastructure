import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gke_session


class SessionTests(unittest.TestCase):
    def invoke(self, stderr="", status="RUNNING", event="workflow_run"):
        result = subprocess.CompletedProcess([], bool(stderr), json.dumps({"status": status}), stderr)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            summary = Path(directory) / "summary"
            with patch.dict(os.environ, GITHUB_EVENT_NAME=event, GITHUB_OUTPUT=str(output),
                            GITHUB_STEP_SUMMARY=str(summary)), patch.object(gke_session.subprocess, "run", return_value=result):
                gke_session.main()
            return output.read_text(encoding="utf-8"), summary.read_text(encoding="utf-8") if summary.exists() else ""

    def test_running_session_is_ready(self):
        self.assertEqual(self.invoke()[0], "ready=true\n")

    def test_absent_cluster_defers_automatic_deployment(self):
        for error in ("ResponseError: code=404, message=Not found: projects/p/locations/r/clusters/c.",
                      "ERROR: NOT_FOUND: cluster does not exist"):
            with self.subTest(error=error):
                output, summary = self.invoke(stderr=error)
                self.assertEqual(output, "ready=false\n")
                self.assertIn("différé", summary)

    def test_manual_absence_auth_network_and_non_running_states_fail(self):
        for kwargs in ({"stderr": "ResponseError: code=404, message=Not found", "event": "workflow_dispatch"},
                       {"stderr": "PERMISSION_DENIED: code=403"},
                       {"stderr": "Connection timeout"}, {"status": "RECONCILING"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(RuntimeError):
                self.invoke(**kwargs)


if __name__ == "__main__":
    unittest.main()
