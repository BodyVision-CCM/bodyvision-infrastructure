"""Offline security contracts for the public Gateway and internal scraping."""

import argparse
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render_gateway


def load(relative):
    return json.loads((ROOT / relative).read_text())


class GatewayBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.items = render_gateway.render("api.test.invalid", "bodyvision-dev-users-edge")["items"]
        self.gateway = next(x for x in self.items if x["kind"] == "Gateway")
        self.routes = [x for x in self.items if x["kind"] == "HTTPRoute"]

    def test_only_public_segments_reach_a_backend(self):
        paths = []
        for route in self.routes:
            for rule in route["spec"]["rules"]:
                if "backendRefs" in rule:
                    self.assertEqual(route["spec"]["parentRefs"][0]["sectionName"], "https")
                    self.assertEqual(rule["backendRefs"], [{"group": "", "kind": "Service", "name": "users", "port": 80, "weight": 1}])
                    paths.extend(m["path"] for m in rule["matches"])
        self.assertEqual({(p["type"], p["value"]) for p in paths}, {("PathPrefix", "/v1/auth"), ("PathPrefix", "/v1/users")})
        # Gateway API PathPrefix matches complete path segments, unlike startswith.
        def routed(path):
            return any(path == p["value"] or path.startswith(p["value"] + "/") for p in paths)
        for path in ["/v1/auth/login", "/v1/auth/register", "/v1/users/me"]:
            self.assertTrue(routed(path), path)
        for path in ["/", "/metrics", "/readyz", "/healthz", "/docs", "/openapi.json", "/.well-known/jwks.json", "/v1/internal/users/1/morphology", "/v1/authz", "/v1/users-admin", "/v1/ingestion"]:
            self.assertFalse(routed(path), path)

    def test_http_only_redirects_and_never_forwards_authentication(self):
        redirect = next(r for r in self.routes if r["spec"]["parentRefs"][0]["sectionName"] == "http")
        # GKE rejects an explicit RequestRedirect port although the generic CRD accepts it.
        self.assertEqual(redirect["spec"]["rules"], [{"filters": [{"type": "RequestRedirect", "requestRedirect": {"scheme": "https", "statusCode": 301}}]}])
        https = next(l for l in self.gateway["spec"]["listeners"] if l["name"] == "https")
        self.assertEqual((https["protocol"], https["port"], https["tls"]["mode"]), ("HTTPS", 443, "Terminate"))
        self.assertEqual(https["tls"]["certificateRefs"][0]["name"], "bodyvision-api-tls")
        for listener in self.gateway["spec"]["listeners"]:
            self.assertEqual(listener["allowedRoutes"]["namespaces"]["from"], "Same")

    def test_health_check_uses_readyz_and_real_container_port(self):
        deployment = next(x for x in load("infra/kubernetes/users/users.json")["items"] if x["kind"] == "Deployment")
        container = deployment["spec"]["template"]["spec"]["containers"][0]
        policy = next(x for x in self.items if x["kind"] == "HealthCheckPolicy")
        check = policy["spec"]["default"]["config"]["httpHealthCheck"]
        self.assertEqual(check["requestPath"], container["readinessProbe"]["httpGet"]["path"])
        self.assertIn(check["port"], [p["containerPort"] for p in container["ports"]])

    def test_rendered_hostname_and_policy_are_consistent(self):
        for item in self.items:
            if item["kind"] == "Gateway":
                self.assertEqual({l["hostname"] for l in item["spec"]["listeners"]}, {"api.test.invalid"})
            elif item["kind"] == "HTTPRoute":
                self.assertEqual(item["spec"]["hostnames"], ["api.test.invalid"])
            elif item["kind"] == "GCPBackendPolicy":
                self.assertEqual(item["spec"]["default"]["securityPolicy"], "bodyvision-dev-users-edge")

    def test_rejects_urls_ips_wildcards_and_command_text_as_hostname(self):
        for value in ["http://api.example.fr", "127.0.0.1", "::1", "*.example.fr", "api.example.fr/path", "api.example.fr:443", "api.example.fr;whoami", "api..fr", "-api.example.fr"]:
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                render_gateway.hostname(value)
        self.assertEqual(render_gateway.hostname("API.EXAMPLE.FR"), "api.example.fr")


class MonitoringBoundaryTests(unittest.TestCase):
    def test_scrapes_only_users_by_named_container_port(self):
        monitor = load("infra/kubernetes/monitoring-dev/users-pod-monitoring.json")
        deployment = next(x for x in load("infra/kubernetes/users/users.json")["items"] if x["kind"] == "Deployment")
        pod = deployment["spec"]["template"]
        for label, value in monitor["spec"]["selector"]["matchLabels"].items():
            self.assertEqual(pod["metadata"]["labels"][label], value)
        self.assertEqual(monitor["metadata"]["namespace"], deployment["metadata"]["namespace"])
        endpoint = monitor["spec"]["endpoints"][0]
        self.assertEqual(endpoint["path"], "/metrics")
        self.assertEqual(endpoint["interval"], "60s")
        self.assertIn(endpoint["port"], [p["name"] for c in pod["spec"]["containers"] for p in c["ports"]])

    def test_gmp_peer_requires_both_namespace_and_collector_label(self):
        policy = next(x for x in load("infra/kubernetes/network-policies/policies.json")["items"] if x["metadata"]["name"] == "allow-metrics-scraping")
        peers = policy["spec"]["ingress"][0]["from"]
        gmp = [p for p in peers if p.get("namespaceSelector", {}).get("matchLabels", {}).get("kubernetes.io/metadata.name") == "gmp-system"]
        self.assertEqual(len(gmp), 1)
        self.assertEqual(gmp[0]["podSelector"]["matchLabels"], {"app.kubernetes.io/name": "collector"})
        self.assertEqual(policy["spec"]["ingress"][0]["ports"], [{"protocol": "TCP", "port": "http"}])


if __name__ == "__main__":
    unittest.main()
