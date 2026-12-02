import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release
from release import IMAGE, REPO, validate_image, validate_manifest, validate_run


class ReleaseTrustTests(unittest.TestCase):
    def setUp(self):
        self.run = {"id": 123, "workflow_id": 407357922, "head_sha": "a" * 40, "conclusion": "success",
                    "head_branch": "main", "event": "workflow_dispatch",
                    "head_repository": {"full_name": REPO}, "path": ".github/workflows/build-images.yml"}
        self.manifest = {"run_id": 123, "infrastructure_sha": "a" * 40,
                         "source_sha": "b" * 40, "image": IMAGE + "@sha256:" + "c" * 64}

    def test_accepts_scanned_main_release(self):
        self.assertEqual(validate_manifest(self.manifest, self.run), self.manifest)

    def test_rejects_pr_fork_failure_and_other_workflow(self):
        for field, value in [("event", "pull_request"), ("head_branch", "untrusted"),
                             ("conclusion", "failure"), ("path", ".github/workflows/other.yml"),
                             ("head_repository", {"full_name": "attacker/fork"})]:
            run = {**self.run, field: value}
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_run(run)

    def test_rejects_mismatched_artifact(self):
        for field, value in [("run_id", 456), ("infrastructure_sha", "d" * 40), ("source_sha", "main")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_manifest({**self.manifest, field: value}, self.run)

    def test_rejects_artifact_from_a_previous_build_attempt(self):
        with self.assertRaises(ValueError):
            validate_manifest(self.manifest, {**self.run, "run_attempt": 2})

    def test_requires_exact_registry_package_and_digest(self):
        for image in [IMAGE + ":latest", "attacker/image@sha256:" + "c" * 64,
                      self.manifest["image"] + "\nattack", IMAGE.replace("user-service", "other") + "@sha256:" + "c" * 64]:
            with self.subTest(image=image), self.assertRaises(ValueError):
                validate_image(image)

    def test_late_automatic_release_cannot_overwrite_a_newer_successful_build(self):
        older = {**self.run, "run_number": 4}
        newer = {**self.run, "id": 456, "run_number": 5}
        with patch.object(release, "github_api", return_value={"workflow_runs": [older, newer]}):
            with self.assertRaisesRegex(ValueError, "superseded"):
                release.check_latest_build(older)
            release.check_latest_build(newer)

    def test_untrusted_or_missing_latest_build_is_rejected(self):
        run = {**self.run, "run_number": 4}
        untrusted = {**run, "id": 456, "run_number": 5, "event": "pull_request"}
        with patch.object(release, "github_api", return_value={"workflow_runs": [run, untrusted]}):
            release.check_latest_build(run)
        with patch.object(release, "github_api", return_value={"workflow_runs": [untrusted]}):
            with self.assertRaises(ValueError):
                release.check_latest_build(run)

    def test_completed_rerun_invalidates_the_cached_previous_attempt(self):
        run = {**self.run, "run_number": 4, "run_attempt": 1}
        rerun = {**run, "run_attempt": 2}
        with patch.object(release, "github_api", return_value={"workflow_runs": [rerun]}):
            with self.assertRaisesRegex(ValueError, "superseded"):
                release.check_latest_build(run)
            release.check_latest_build(rerun)

    def test_numeric_workflow_listing_with_local_filters(self):
        run = {**self.run, "run_number": 26}
        older = {**run, "id": 456, "run_number": 24}
        pr = {**run, "id": 789, "run_number": 27,
              "event": "pull_request"}
        failed = {**run, "id": 790, "run_number": 28,
                  "conclusion": "failure"}
        with patch.object(release, "github_api", return_value={
                "workflow_runs": [failed, pr, run, older]}) as api:
            release.check_latest_build(run)
            api.assert_called_once_with(
                f"{REPO}/actions/workflows/407357922/runs?per_page=100")

    def test_missing_current_build_fails_closed(self):
        run = {**self.run, "run_number": 26}
        older = {**run, "id": 456, "run_number": 24}
        for runs in ([], [older]):
            with patch.object(release, "github_api",
                              return_value={"workflow_runs": runs}):
                with self.assertRaisesRegex(ValueError, "Cannot establish"):
                    release.check_latest_build(run)

    def test_latest_build_checks_following_pages(self):
        run = {**self.run, "run_number": 26}
        newer = {**run, "id": 456, "run_number": 27}
        first_page = [run] + [
            {**run, "id": 1000 + i, "event": "pull_request"}
            for i in range(99)
        ]
        with patch.object(release, "github_api", side_effect=[
                {"workflow_runs": first_page},
                {"workflow_runs": [newer]}]) as api:
            with self.assertRaisesRegex(ValueError, "superseded"):
                release.check_latest_build(run)
            self.assertIn("&page=2", api.call_args.args[0])

    def test_ephemeral_token_is_limited_to_the_two_expected_repositories(self):
        with patch.dict("os.environ", {"GITHUB_TOKEN": "test-only-token"}), \
                patch.object(release.urllib.request, "urlopen") as request:
            request.return_value.__enter__.return_value.read.return_value = "{}"
            release.github_api(release.SOURCE_REPO + "/actions/workflows/ci.yml/runs")
            self.assertEqual(request.call_args.args[0].headers["Authorization"], "Bearer test-only-token")
            release.github_api(REPO + "/actions/runs/123")
            self.assertEqual(request.call_args.args[0].headers["Authorization"], "Bearer test-only-token")
            release.github_api("attacker/other/actions/runs/123")
            self.assertNotIn("Authorization", request.call_args.args[0].headers)

    def test_manual_provenance_rechecks_the_live_run_after_artifact_download(self):
        event = {"inputs": {"image_digest": "sha256:" + "c" * 64}}
        for update in ({"conclusion": "failure"}, {"run_attempt": 2}):
            live = {**self.run, **update}
            with self.subTest(update=update), \
                    patch.dict("os.environ", {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_EVENT_PATH": "event.json"}), \
                    patch.object(Path, "read_text", side_effect=[json.dumps(self.run), json.dumps(self.manifest), json.dumps(event)]), \
                    patch.object(release, "github_api", return_value=live):
                with self.assertRaises(ValueError):
                    release.read_manifest()


class KubernetesContractTests(unittest.TestCase):
    def test_namespace_enforces_restricted_pods(self):
        namespace = Path("infra/kubernetes/network-policies/namespace.yaml").read_text()
        self.assertIn("    pod-security.kubernetes.io/enforce: restricted", namespace.splitlines())
        pod = json.loads(Path("infra/kubernetes/users/users.json").read_text())["items"][0]["spec"]["template"]["spec"]
        self.assertTrue(pod["securityContext"]["runAsNonRoot"])
        self.assertEqual(pod["securityContext"]["seccompProfile"]["type"], "RuntimeDefault")
        for container in pod["containers"] + pod["initContainers"]:
            self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
            self.assertIn("ALL", container["securityContext"]["capabilities"]["drop"])


    def test_native_sidecar_secrets_probes_and_no_public_service(self):
        resources = json.loads(Path("infra/kubernetes/users/users.json").read_text())["items"]
        pod = resources[0]["spec"]["template"]["spec"]
        self.assertEqual(pod["initContainers"][0]["restartPolicy"], "Always")
        self.assertIn("--private-ip", pod["initContainers"][0]["args"])
        self.assertEqual(pod["volumes"][0]["csi"]["driver"], "secrets-store-gke.csi.k8s.io")
        env = {e["name"]: e["value"] for e in pod["containers"][0]["env"]}
        self.assertEqual(env["RUN_MIGRATIONS"], "false")
        self.assertEqual(env["ARGON2_MAX_CONCURRENT"], "2")
        self.assertEqual(pod["containers"][0]["resources"]["limits"]["memory"], "512Mi")
        self.assertEqual(env["JWT_AUTOGENERATE_KEYS"], "false")
        self.assertEqual(pod["containers"][0]["readinessProbe"]["httpGet"]["path"], "/readyz")
        self.assertEqual(resources[1]["spec"]["type"], "ClusterIP")

    def test_ci_cannot_read_secrets_or_change_authorization(self):
        resources = json.loads(Path("infra/kubernetes/bootstrap-dev/users-access.json").read_text())["items"]
        role = next(r for r in resources if r["kind"] == "Role")
        permitted = {name for rule in role["rules"] for name in rule["resources"]}
        self.assertFalse(permitted & {"*", "secrets", "roles", "rolebindings", "serviceaccounts", "namespaces", "pods/exec"})
        self.assertTrue(all("*" not in rule["verbs"] for rule in role["rules"]))


if __name__ == "__main__":
    unittest.main()
