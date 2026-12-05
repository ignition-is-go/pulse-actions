"""Check the release provenance of remote reusable workflows before publishing a caller."""
import argparse
import re
import subprocess
import sys
from urllib.parse import quote

import yaml


PIN = re.compile(r"([\w.-]+/[\w.-]+)/(\.github/workflows/[\w.-]+\.ya?ml)@([0-9a-fA-F]{40})")


def api(endpoint, projection):
    result = subprocess.run(
        ["gh", "api", endpoint, "--jq", projection],
        capture_output=True, text=True, timeout=15,
    )
    if result.returncode:
        raise ValueError(f"GitHub API request failed for {endpoint} (gh exit {result.returncode})")
    return result.stdout.strip()


def verify(pin, retained_tags, read=api):
    match = PIN.fullmatch(pin)
    if not match:
        raise ValueError(f"Expected a remote reusable workflow pinned to a full commit SHA: {pin}")
    repo, path, sha = match.groups()
    sha = sha.lower()
    base = f"repos/{repo}"
    if read(f"{base}/contents/{path}?ref={sha}", ".type") != "file":
        raise ValueError(f"Workflow file missing at {pin}")
    for tag in retained_tags:
        target = read(f"{base}/git/ref/tags/{quote(tag, safe='/')}", '.object | [.type, .sha] | @tsv')
        for _ in range(8):
            kind, oid = target.split("\t")
            if not re.fullmatch(r"[0-9a-f]{40}", oid):
                raise ValueError(f"Invalid tag object for {repo}@{tag}")
            if kind != "tag":
                break
            target = read(f"{base}/git/tags/{oid}", '.object | [.type, .sha] | @tsv')
        else:
            raise ValueError(f"Too many annotated tag objects for {repo}@{tag}")
        if kind == "commit" and oid == sha:
            return f"tag {tag}"
    branch = read(base, ".default_branch")
    if not branch:
        raise ValueError(f"Missing default branch for {repo}")
    status = read(f"{base}/compare/{quote(branch, safe='')}...{sha}?per_page=1&page=2", ".status")
    if status in ("identical", "behind"):
        return f"default branch {branch}"
    raise ValueError(f"{pin} lacks a matching retained tag or ancestry on {branch} ({status})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workflow", nargs="+", type=argparse.FileType("r"))
    parser.add_argument("--retained-tag", metavar="OWNER/REPO=TAG", action="append", default=[])
    args = parser.parse_args()
    tags = {}
    for item in args.retained_tag:
        repo, separator, tag = item.partition("=")
        if not separator or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not tag:
            parser.error("--retained-tag requires OWNER/REPO=TAG")
        tags.setdefault(repo.lower(), []).append(tag)
    pins = set()
    for workflow in args.workflow:
        for job in yaml.safe_load(workflow)["jobs"].values():
            pin = job.get("uses")
            if pin and not pin.startswith(("./", "$/")):
                pins.add(pin)
    for pin in sorted(pins):
        print(f"{pin} verified against {verify(pin, tags.get('/'.join(pin.split('/')[:2]).lower(), []))}")
    print(f"Checked {len(pins)} remote reusable workflow pins.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, yaml.YAMLError, subprocess.TimeoutExpired) as error:
        sys.exit(str(error))
