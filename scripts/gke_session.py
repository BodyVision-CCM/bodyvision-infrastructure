"""Defer automatic releases only when the ephemeral dev cluster is absent."""
import json
import os
from pathlib import Path
import re
import subprocess

from release import output


def main():
    result = subprocess.run([
        "gcloud", "container", "clusters", "describe", "bodyvision-dev-gke",
        "--project=bodyvision-509616", "--region=europe-west9", "--format=json"],
        capture_output=True, text=True, timeout=60)
    if result.returncode:
        absent = re.search(r"\bNOT_FOUND\b|\bcode=404\b", result.stderr)
        if os.environ["GITHUB_EVENT_NAME"] == "workflow_run" and absent:
            with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
                stream.write("Dev est éteint : image publiée, déploiement différé. "
                             "Relancer manuellement avec le digest et l'ID du build pendant une session.\n")
            output(ready="false")
            return
        raise RuntimeError(result.stderr)
    if json.loads(result.stdout)["status"] != "RUNNING":
        raise RuntimeError("GKE is not ready")
    output(ready="true")


if __name__ == "__main__":
    main()
