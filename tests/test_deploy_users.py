import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import deploy_users
from release import IMAGE


class DeploymentFailureTests(unittest.TestCase):
    def setUp(self):
        self.documents = Path("infra/kubernetes/users/users.json").read_text()
        self.release = json.dumps({"image": IMAGE + "@sha256:" + "c" * 64, "source_sha": "b" * 40})
        self.calls = []

    def invoke(self, migration_fails=False, smoke_fails=False, previous=False, apply_fails=False,
               rollout_fails=False, pod_fails=False):
        def fake(*args, document=None, check=True):
            self.calls.append((args, document))
            if args[0] == "apply" and apply_fails:
                raise subprocess.CalledProcessError(1, args, stderr="partial apply failed")
            if args[:2] == ("rollout", "status") and rollout_fails:
                # Only fail the new rollout; allow the restored revision to become ready.
                if sum(call[0][:2] == ("rollout", "status") for call in self.calls) == 1:
                    raise subprocess.CalledProcessError(1, args, stderr="rollout failed")
            stdout = ""
            if args[0] == "get" and previous:
                stdout = json.dumps({"metadata": {"annotations": {"deployment.kubernetes.io/revision": "3"}}})
            return subprocess.CompletedProcess(args, 1 if args[0] == "wait" and migration_fails else 0, stdout, "")
        with patch.object(Path, "read_text", side_effect=[self.release, self.documents]), \
                patch.object(deploy_users, "kubectl", side_effect=fake), \
                patch.object(deploy_users, "check_pods", side_effect=RuntimeError("pod failed") if pod_fails else None), \
                patch.object(deploy_users, "smoke", side_effect=RuntimeError("smoke failed") if smoke_fails else None), \
                patch.dict("os.environ", {"GITHUB_STEP_SUMMARY": ""}):
            deploy_users.main()

    def test_failed_migration_never_changes_deployment(self):
        with self.assertRaisesRegex(RuntimeError, "Migration failed"):
            self.invoke(migration_fails=True)
        self.assertFalse(any(args[0] == "apply" for args, _ in self.calls))
        self.assertEqual(self.calls[-1][0][0], "delete")

    def test_failed_smoke_restores_the_exact_previous_revision(self):
        with self.assertRaisesRegex(RuntimeError, "smoke failed"):
            self.invoke(smoke_fails=True, previous=True)
        self.assertIn(("rollout", "undo", "deployment/users", "--to-revision=3"), [args for args, _ in self.calls])

    def test_migration_uses_same_image_and_stops_with_native_sidecar(self):
        self.invoke()
        job = next(document for args, document in self.calls if args[0] == "create")
        pod = job["spec"]["template"]["spec"]
        self.assertEqual(pod["containers"][0]["args"][3:], ["sh", "-ec", "alembic upgrade head && alembic current"])
        self.assertEqual(pod["restartPolicy"], "Never")
        self.assertEqual(pod["initContainers"][0]["restartPolicy"], "Always")
        self.assertEqual(pod["containers"][0]["image"], IMAGE + "@sha256:" + "c" * 64)

    def test_partial_apply_failure_restores_previous_deployment(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.invoke(apply_fails=True, previous=True)
        self.assertIn(("rollout", "undo", "deployment/users", "--to-revision=3"), [args for args, _ in self.calls])

    def test_rollout_or_pod_failure_restores_previous_revision(self):
        for kwargs in ({"rollout_fails": True}, {"pod_fails": True}):
            self.calls = []
            with self.subTest(kwargs=kwargs), self.assertRaises((RuntimeError, subprocess.CalledProcessError)):
                self.invoke(previous=True, **kwargs)
            self.assertIn(("rollout", "undo", "deployment/users", "--to-revision=3"), [args for args, _ in self.calls])

    def test_first_deployment_failure_has_no_revision_to_restore(self):
        with self.assertRaisesRegex(RuntimeError, "smoke failed"):
            self.invoke(smoke_fails=True)
        self.assertFalse(any(args[:2] == ("rollout", "undo") for args, _ in self.calls))
        self.assertEqual(self.calls[-1][0][0], "delete")


class SmokeTests(unittest.TestCase):
    def invoke(self, bodies):
        responses = [io.StringIO(json.dumps(body)) for body in bodies]
        with patch.object(deploy_users.subprocess, "Popen") as popen, \
                patch.object(deploy_users.urllib.request, "urlopen", side_effect=responses) as http:
            try:
                deploy_users.smoke()
            finally:
                popen.return_value.terminate.assert_called_once()
                popen.return_value.wait.assert_called_once_with(timeout=5)
        return [call.args[0] for call in http.call_args_list]

    def test_checks_all_three_endpoints_through_local_forward(self):
        self.assertEqual(self.invoke([{"status": "ok"}, {"database": "up"}, {"keys": [{"alg": "RS256"}]}]),
                         ["http://127.0.0.1:18080" + path for path in ("/healthz", "/readyz", "/.well-known/jwks.json")])

    def test_invalid_health_database_or_jwks_fails_and_closes_forward(self):
        for bodies in ([{"status": "bad"}], [{"status": "ok"}, {"database": "down"}],
                       [{"status": "ok"}, {"database": "up"}, {"keys": []}],
                       [{"status": "ok"}, {"database": "up"}, {"keys": [{"alg": "HS256"}]}]):
            with self.subTest(bodies=bodies), self.assertRaises(AssertionError):
                self.invoke(bodies)


class PodVerificationTests(unittest.TestCase):
    def setUp(self):
        self.image = IMAGE + "@sha256:" + "c" * 64
        self.pod = {"metadata": {"name": "users-new", "ownerReferences": [{"kind": "ReplicaSet"}]},
                    "spec": {"containers": [{"name": "users", "image": self.image, "resources": {"limits": {"memory": "512Mi"}}}],
                             "initContainers": [{"name": "cloud-sql-proxy", "resources": {}}]},
                    "status": {"phase": "Running", "containerStatuses": [{"name": "users", "ready": True, "restartCount": 0}],
                               "initContainerStatuses": [{"name": "cloud-sql-proxy", "ready": True, "restartCount": 0}]}}

    def invoke(self, pods):
        with patch.object(deploy_users, "kubectl", return_value=subprocess.CompletedProcess([], 0, json.dumps({"items": pods}))):
            deploy_users.check_pods(self.image)

    def test_checks_users_and_proxy_ignoring_terminating_and_migration_pods(self):
        terminating = {**self.pod, "metadata": {**self.pod["metadata"], "deletionTimestamp": "now"}}
        migration = {**self.pod, "metadata": {"ownerReferences": [{"kind": "Job"}]}}
        self.invoke([self.pod, terminating, migration])

    def test_missing_unready_or_wrong_image_pods_fail(self):
        with self.assertRaises(RuntimeError):
            self.invoke([])
        for field in ("image", "proxy", "users", "phase"):
            pod = copy.deepcopy(self.pod)
            if field == "image":
                pod["spec"]["containers"][0]["image"] = "wrong"
            elif field == "phase":
                pod["status"]["phase"] = "Pending"
            else:
                key = "initContainerStatuses" if field == "proxy" else "containerStatuses"
                pod["status"][key][0]["ready"] = False
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                self.invoke([pod])


if __name__ == "__main__":
    unittest.main()
