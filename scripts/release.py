"""Resolve tested images only from successful scanned main builds."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.request

REPO = "BodyVision-CCM/bodyvision-infrastructure"
IMAGE = "europe-west9-docker.pkg.dev/bodyvision-509616/bodyvision-dev-docker/user-service"
SOURCE = "https://github.com/BodyVision-CCM/bodyvision-user-service"
SOURCE_REPO = "BodyVision-CCM/bodyvision-user-service"


def github_api(path):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "BodyVision-release"}
    if path.startswith((REPO + "/", SOURCE_REPO + "/")) and os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    request = urllib.request.Request(f"https://api.github.com/repos/{path}", headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def check_ci(sha):
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Expected a full application commit SHA")
    runs = github_api(f"{SOURCE_REPO}/actions/workflows/ci.yml/runs?head_sha={sha}&branch=main&event=push&per_page=100")["workflow_runs"]
    if not runs:
        raise ValueError("No main CI run for the application commit; retry after CI succeeds")
    # Do not fall back to an older success after a failed or pending rerun.
    run = max(runs, key=lambda item: (item["run_number"], item["run_attempt"]))
    if not (run["head_sha"] == sha and run["head_branch"] == "main" and run["event"] == "push"
            and run["head_repository"]["full_name"] == SOURCE_REPO
            and run["path"] == ".github/workflows/ci.yml"
            and run["status"] == "completed" and run["conclusion"] == "success"):
        raise ValueError("The latest main CI run for this application commit must succeed")
    jobs = []
    page = 1
    while True:
        batch = github_api(f"{SOURCE_REPO}/actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100&page={page}")["jobs"]
        jobs.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    for name in ("Lint", "Tests (make test)"):
        matches = [job for job in jobs if job["name"] == name]
        if len(matches) != 1 or matches[0]["conclusion"] != "success":
            raise ValueError(f"Application CI job must succeed: {name}")
    print(f"APPLICATION_CI_OK sha={sha} run={run['id']} attempt={run['run_attempt']}")
    return run


def validate_image(image):
    if not re.fullmatch(re.escape(IMAGE) + r"@sha256:[0-9a-f]{64}", image):
        raise ValueError("Expected an immutable user-service image from the BodyVision registry")
    return image


def validate_run(run):
    if not (run["conclusion"] == "success" and run["head_branch"] == "main"
            and run["event"] in ("push", "workflow_dispatch")
            and run["head_repository"]["full_name"] == REPO
            and run["path"] == ".github/workflows/build-images.yml"):
        raise ValueError("Only successful main builds from the Infrastructure repository may deploy")


def validate_manifest(manifest, run):
    validate_run(run)
    validate_image(manifest["image"])
    if not (manifest["run_id"] == run["id"]
            and manifest["infrastructure_sha"] == run["head_sha"]
            and manifest.get("run_attempt", 1) == run.get("run_attempt", 1)
            and re.fullmatch(r"[0-9a-f]{40}", manifest["source_sha"])):
        raise ValueError("Release artifact does not match its build run")
    return manifest


def check_latest_build(run):
    validate_run(run)
    workflow_id = run["workflow_id"]
    trusted = []
    page = 1

    # Use the numeric workflow ID and filter locally.
    # GitHub's filtered listing may omit a completed build.
    while True:
        path = f"{REPO}/actions/workflows/{workflow_id}/runs?per_page=100"
        if page > 1:
            path += f"&page={page}"

        runs = github_api(path)["workflow_runs"]

        for candidate in runs:
            if candidate.get("workflow_id") != workflow_id:
                continue
            try:
                validate_run(candidate)
            except ValueError:
                continue
            trusted.append(candidate)

        if len(runs) < 100:
            break

        page += 1
        if page > 20:
            raise ValueError("Cannot establish build freshness: pagination limit")

    def order(item):
        return item["run_number"], item.get("run_attempt", 1)

    latest = max(trusted, key=order) if trusted else None

    if latest is not None and order(latest) > order(run):
        raise ValueError(
            "Automatic release superseded by a newer successful main build"
        )

    if (latest is None
            or latest["id"] != run["id"]
            or latest["head_sha"] != run["head_sha"]
            or order(latest) != order(run)):
        raise ValueError(
            "Cannot establish build freshness: current build missing or inconsistent"
        )


def output(**values):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        for key, value in values.items():
            stream.write(f"{key}={value}\n")


def prepare():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    if os.environ["GITHUB_EVENT_NAME"] == "workflow_run":
        run_id = int(event["workflow_run"]["id"])
    else:
        if os.environ["GITHUB_EVENT_NAME"] != "workflow_dispatch":
            raise ValueError("Unsupported deployment event")
        validate_image(f"{IMAGE}@{event['inputs']['image_digest']}")
        run_id = int(event["inputs"]["build_run_id"])
    run = github_api(f"{REPO}/actions/runs/{run_id}")
    validate_run(run)
    Path(".release-run.json").write_text(json.dumps(run))
    output(run_id=run_id)


def read_manifest():
    recorded = json.loads(Path(".release-run.json").read_text())
    run = github_api(f"{REPO}/actions/runs/{int(recorded['id'])}")
    release = validate_manifest(json.loads(Path("release/users-release.json").read_text()), run)
    if os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch":
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        if release["image"] != f"{IMAGE}@{event['inputs']['image_digest']}":
            raise ValueError("Requested digest differs from the successful build artifact")
    else:
        # The deployment lock serializes runs but does not guarantee their order.
        check_latest_build(run)
    return release


def manifest():
    release = read_manifest()
    Path(".release.json").write_text(json.dumps(release))
    print(f"RELEASE_ARTIFACT_OK run={release['run_id']} image={release['image']}")


def verify():
    release = read_manifest()
    check_ci(release["source_sha"])
    image = validate_image(release["image"])
    subprocess.run(["docker", "pull", image], check=True)
    labels = json.loads(subprocess.check_output([
        "docker", "image", "inspect", image, "--format", "{{json .Config.Labels}}"], text=True))
    sha = labels.get("org.opencontainers.image.revision", "")
    if labels.get("org.opencontainers.image.source") != SOURCE or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Image source labels are invalid")
    if release["source_sha"] != sha:
        raise ValueError("Image revision differs from the release artifact")
    print(f"VERIFIED_IMAGE={image}\nSOURCE_SHA={sha}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "manifest", "verify", "check-ci"])
    {"prepare": prepare, "manifest": manifest, "verify": verify,
     "check-ci": lambda: check_ci(os.environ["SOURCE_SHA"])}[parser.parse_args().action]()
