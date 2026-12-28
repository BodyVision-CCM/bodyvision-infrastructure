"""Render the dev Gateway offline; never contacts GCP or Kubernetes."""

import argparse
import ipaddress
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]


def hostname(value):
    value = value.lower()
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        raise argparse.ArgumentTypeError("Provide a DNS name, not an IP address")
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(value) > 253 or not re.fullmatch(rf"{label}(?:\.{label})+", value):
        raise argparse.ArgumentTypeError("Provide a DNS name without scheme, wildcard, path or port")
    return value


def policy_name(value):
    if not re.fullmatch(r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?", value):
        raise argparse.ArgumentTypeError("Invalid Cloud Armor policy name")
    return value


def render(api_hostname, security_policy):
    document = json.loads((ROOT / "infra/kubernetes/gateway-dev/gateway.json").read_text())
    for item in document["items"]:
        if item["kind"] == "Gateway":
            for listener in item["spec"]["listeners"]:
                listener["hostname"] = api_hostname
        elif item["kind"] == "HTTPRoute":
            item["spec"]["hostnames"] = [api_hostname]
        elif item["kind"] == "GCPBackendPolicy":
            item["spec"]["default"]["securityPolicy"] = security_policy
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hostname", required=True, type=hostname)
    parser.add_argument("--security-policy", required=True, type=policy_name)
    args = parser.parse_args()
    print(json.dumps(render(args.hostname, args.security_policy), indent=2))


if __name__ == "__main__":
    main()
