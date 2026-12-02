import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release


class ApplicationCITests(unittest.TestCase):
    def setUp(self):
        self.sha = "b" * 40
        self.run = {"id": 456, "run_number": 12, "run_attempt": 1,
                    "head_sha": self.sha, "head_branch": "main", "event": "push",
                    "head_repository": {"full_name": release.SOURCE_REPO},
                    "path": ".github/workflows/ci.yml", "status": "completed", "conclusion": "success"}
        self.jobs = [{"name": name, "conclusion": "success"} for name in ("Lint", "Tests (make test)")]

    def invoke(self, runs=None, jobs=None):
        with patch.object(release, "github_api", side_effect=[
                {"workflow_runs": [self.run] if runs is None else runs},
                {"jobs": self.jobs if jobs is None else jobs}]) as api:
            result = release.check_ci(self.sha)
        self.assertIn(f"head_sha={self.sha}&branch=main&event=push", api.call_args_list[0].args[0])
        return result

    def test_exact_main_commit_requires_both_successful_jobs(self):
        self.assertEqual(self.invoke()["id"], 456)

    def test_missing_failed_pending_cancelled_or_untrusted_ci_blocks(self):
        with self.assertRaises(ValueError):
            self.invoke(runs=[])
        for field, value in (("head_sha", "c" * 40), ("head_branch", "other"),
                             ("event", "pull_request"), ("head_repository", {"full_name": "attacker/fork"}),
                             ("path", ".github/workflows/security.yml"), ("status", "in_progress"),
                             ("conclusion", "failure"), ("conclusion", "cancelled")):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.invoke(runs=[{**self.run, field: value}])

    def test_latest_failure_does_not_fall_back_to_older_success(self):
        for newer in ({"id": 789, "run_number": 13}, {"run_attempt": 2}):
            failed = {**self.run, **newer, "conclusion": "failure"}
            with self.subTest(newer=newer), self.assertRaises(ValueError):
                self.invoke(runs=[self.run, failed])

    def test_skipped_failed_or_missing_test_or_lint_is_rejected(self):
        for name in ("Lint", "Tests (make test)"):
            for conclusion in ("skipped", "failure", None):
                jobs = copy.deepcopy(self.jobs)
                next(job for job in jobs if job["name"] == name)["conclusion"] = conclusion
                with self.subTest(name=name, conclusion=conclusion), self.assertRaises(ValueError):
                    self.invoke(jobs=jobs)
            with self.assertRaises(ValueError):
                self.invoke(jobs=[job for job in self.jobs if job["name"] != name])


class ReleasePipelineTests(unittest.TestCase):
    def exercise(self, event_name="workflow_run", digest=None, conclusion="success", labels_sha=None, ci_fails=False,
                 newer_build=False):
        image = release.IMAGE + "@sha256:" + "c" * 64
        run = {"id": 123, "workflow_id": 407357922, "run_number": 12, "run_attempt": 2, "head_sha": "a" * 40, "conclusion": conclusion,
               "head_branch": "main", "event": "workflow_dispatch",
               "head_repository": {"full_name": release.REPO}, "path": ".github/workflows/build-images.yml"}
        artifact = {"image": image, "source_sha": "b" * 40, "run_id": 123,
                    "run_attempt": 2, "infrastructure_sha": "a" * 40}
        event = {"workflow_run": {"id": 123}, "inputs": {"build_run_id": "123", "image_digest": digest or "sha256:" + "c" * 64}}
        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            try:
                os.chdir(directory)
                Path("event.json").write_text(json.dumps(event))
                Path("release").mkdir()
                Path("release/users-release.json").write_text(json.dumps(artifact))
                with patch.dict(os.environ, GITHUB_EVENT_NAME=event_name, GITHUB_EVENT_PATH="event.json", GITHUB_OUTPUT="outputs"), \
                        patch.object(release, "github_api", side_effect=lambda path: {"workflow_runs": [
                            {**run, "id": 456, "run_number": 13} if newer_build else run]} if "?" in path else run), \
                        patch.object(release, "check_ci", side_effect=ValueError("CI failed") if ci_fails else None) as ci, \
                        patch.object(release.subprocess, "run") as docker, \
                        patch.object(release.subprocess, "check_output", return_value=json.dumps({
                            "org.opencontainers.image.revision": labels_sha or "b" * 40,
                            "org.opencontainers.image.source": release.SOURCE})):
                    release.prepare()
                    release.manifest()
                    release.verify()
                    ci.assert_called_once_with("b" * 40)
                    docker.assert_called_once_with(["docker", "pull", image], check=True)
                    self.assertEqual(json.loads(Path(".release.json").read_text()), artifact)
            finally:
                os.chdir(previous)

    def test_workflow_run_resolves_and_verifies_its_artifact(self):
        self.exercise()

    def test_manual_rollback_requires_a_successful_scanned_build_artifact(self):
        self.exercise(event_name="workflow_dispatch", newer_build=True)
        for kwargs in ({"conclusion": "failure"}, {"digest": "sha256:" + "d" * 64}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.exercise(event_name="workflow_dispatch", **kwargs)

    def test_late_automatic_event_is_rejected_before_image_verification(self):
        with self.assertRaisesRegex(ValueError, "superseded"):
            self.exercise(newer_build=True)

    def test_ci_failure_and_mismatched_image_labels_block_verification(self):
        for kwargs in ({"ci_fails": True}, {"labels_sha": "d" * 40}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.exercise(**kwargs)


if __name__ == "__main__":
    unittest.main()
