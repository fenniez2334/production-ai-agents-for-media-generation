"""Run Module 3's notebooks on Windows: answer their `nebius` commands with the Python SDK.

The Module 3 code talks to Nebius through one function, `batch_jobs.cli()`, which runs
`subprocess.run(["nebius", ...])` and reads the CLI's JSON. The `nebius` CLI only supports
Ubuntu and macOS. `install()` swaps the `subprocess` that `batch_jobs` uses for a stand-in:
a `nebius ...` command is answered here through the Nebius Python SDK, with the same JSON
the CLI prints, and any other command goes to the real `subprocess.run`. The course code
then runs unchanged.

Sign-in is the Module 2 one (`nebius_login.py`): a Cloud Shell token pasted at a hidden
prompt, plus `NEBIUS_PROJECT_ID`, `BUCKET` and `NEBIUS_API_KEY` from
`02-multi-agent-media-workflows/code/.env`. The Object Storage key is pasted at a hidden
prompt too. Nothing secret is written to disk.

In a notebook, run this before the course's setup cell (the one that creates `SpotBatch`):

    import windows_nebius
    windows_nebius.install()

Free check of the whole path (signs in, finds the bucket, lists Jobs and asks Nebius to
validate Emma's 3.1 Job with --dry-run; nothing is created):

    uv run python 03-batch-media-generation-at-scale/code/windows_nebius.py

Commands answered (everything Module 3's code uses):

    nebius profile current
    nebius config get parent-id
    nebius storage bucket get-by-name --name N --parent-id P
    nebius ai job create ... [--dry-run | --async]
    nebius ai job get ID
    nebius ai job get-by-name --name N --parent-id P
    nebius ai job cancel ID [--async]
    nebius ai job operation list --resource-id ID
"""

from __future__ import annotations

import json
import shlex
import subprocess as _subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
MODULE2_CODE = HERE.parents[1] / "02-multi-agent-media-workflows" / "code"
if str(MODULE2_CODE) not in sys.path:
    sys.path.insert(0, str(MODULE2_CODE))

import nebius_login  # noqa: E402  (Module 2's Windows sign-in, found through the line above)

PROFILE_NAME = "windows-sdk (Cloud Shell token)"
# Flags that take no value. Every other --flag takes the next item as its value.
SWITCHES = {"--preemptible", "--follows-spot-price", "--dry-run", "--async"}
# Flags that may repeat.
REPEATED = {"--inject-file", "--volume"}

_project: str | None = None


class NebiusCommandError(RuntimeError):
    """A command this stand-in can't answer, or that Nebius refused."""


def parse(args: list[str]) -> tuple[list[str], dict[str, Any]]:
    """Split CLI arguments into positional words and {flag: value}.

    A switch maps to True, a repeated flag to a list of values, any other flag to its value.
    """
    words: list[str] = []
    flags: dict[str, Any] = {}
    items = iter(args)
    for item in items:
        if not item.startswith("--"):
            words.append(item)
        elif item in SWITCHES:
            flags[item] = True
        else:
            try:
                value = next(items)
            except StopIteration:
                raise NebiusCommandError(f"{item} needs a value") from None
            if item in REPEATED:
                flags.setdefault(item, []).append(value)
            else:
                flags[item] = value
    return words, flags


def job_spec(flags: dict[str, Any]):
    """The `ns.JobSpec` for the flags of `nebius ai job create`."""
    import nebius_serverless as ns

    restart = flags.get("--restart-policy", "never")
    if restart not in {"never", "on-failure"}:
        raise NebiusCommandError(f"--restart-policy {restart} isn't supported here")
    spot = bool(flags.get("--preemptible") or flags.get("--follows-spot-price"))
    command = [flags["--container-command"], *shlex.split(flags.get("--args", ""))]
    return ns.JobSpec(
        command=command,
        image=flags["--image"],
        timeout=flags["--timeout"],
        platform=flags.get("--platform"),
        preset=flags.get("--preset"),
        pricing="spot" if spot else "on-demand",
        spot_policy=flags.get("--spot-pricing-policy-id"),
        restart_attempts=-1 if restart == "on-failure" else 0,
        volumes=flags.get("--volume", []),
        inject_files=flags.get("--inject-file", []),
        name=flags.get("--name"),
        disk=flags.get("--disk-size"),
        subnet_id=flags.get("--subnet-id"),
        project=flags.get("--parent-id") or project(),
    )


def project() -> str:
    if _project is None:
        raise NebiusCommandError("Run windows_nebius.install() first: it signs in.")
    return _project


def _message_json(message) -> dict[str, Any]:
    return json.loads(message.to_json(preserving_proto_field_name=True))


def _job_client():
    from nebius.api.nebius.ai.v1 import JobServiceClient

    return JobServiceClient(nebius_login._sdk())


def bucket_by_name(name: str, parent: str) -> dict[str, Any]:
    from nebius_serverless.core.buckets import find_bucket

    found = find_bucket(name, project=parent, profile=None)
    if found is None:
        raise NebiusCommandError(f"bucket {name} not found in project {parent}")
    return {
        "metadata": {"id": found.id, "name": name, "parent_id": parent},
        "status": {"region": found.region, "domain_name": found.endpoint.removeprefix("https://")},
    }


def job_by_name(name: str, parent: str) -> dict[str, Any]:
    from nebius.api.nebius.ai.v1 import GetJobByNameRequest

    request = GetJobByNameRequest(parent_id=parent, name=name)
    return _message_json(_job_client().get_by_name(request).wait())


def job_operations(job_id: str) -> dict[str, Any]:
    from nebius.api.nebius.common.v1 import ListOperationsRequest

    client = _job_client().operation_service()
    operations, token = [], ""
    while True:
        page = client.list(ListOperationsRequest(resource_id=job_id, page_token=token)).wait()
        operations += _message_json(page).get("operations", [])
        token = page.next_page_token
        if not token:
            return {"operations": operations}


def answer(args: list[str]) -> str:
    """What `nebius <args>` would print, for the commands Module 3 uses."""
    import nebius_serverless as ns

    words, flags = parse(args)
    match words:
        case ["profile", "current"]:
            return PROFILE_NAME
        case ["config", "get", "parent-id"]:
            return project()
        case ["storage", "bucket", "get-by-name"]:
            result: Any = bucket_by_name(flags["--name"], flags.get("--parent-id") or project())
        case ["ai", "job", "create"]:
            job = ns.Job(job_spec(flags))
            if flags.get("--dry-run"):
                result = job.dry_run(server=True)  # Nebius validates it; nothing is created
            else:
                job.create(quiet=True)  # returns once Nebius has accepted it, like --async
                result = {"resource_id": job.id}
        case ["ai", "job", "get", job_id]:
            result = ns.jobs.get(job_id, quiet=True).record
        case ["ai", "job", "get-by-name"]:
            result = job_by_name(flags["--name"], flags.get("--parent-id") or project())
        case ["ai", "job", "cancel", job_id]:
            result = ns.jobs.get(job_id, quiet=True).cancel(quiet=True)  # doesn't wait
        case ["ai", "job", "operation", "list"]:
            result = job_operations(flags["--resource-id"])
        case _:
            raise NebiusCommandError(f"`nebius {shlex.join(args)}` isn't supported on Windows")
    return json.dumps(result, indent=2, default=str)


def run(command, *args, **kwargs):
    """`subprocess.run`, except that `nebius ...` is answered by `answer()`."""
    if isinstance(command, (list, tuple)) and command and command[0] == "nebius":
        try:
            output = nebius_login._off_loop(lambda: answer(list(command[1:])))
        except Exception as error:  # noqa: BLE001 - report it the way a failed CLI would
            return _subprocess.CompletedProcess(command, 1, "", f"{type(error).__name__}: {error}")
        return _subprocess.CompletedProcess(command, 0, output + "\n", "")
    return _subprocess.run(command, *args, **kwargs)


class _Subprocess:
    """The `subprocess` module with `run` replaced."""

    run = staticmethod(run)

    def __getattr__(self, name: str):
        return getattr(_subprocess, name)


def install(*, storage: bool = True) -> str:
    """Sign in, then make `batch_jobs` use the stand-in. Returns the project ID.

    With storage=True (default), also asks for the Object Storage key the notebook needs.
    Safe to run twice: the token and key are only asked for once per kernel.
    """
    global _project
    _project = nebius_login.login()  # loads Module 2's .env: project, BUCKET, judge key
    if storage:
        nebius_login.s3_login()
    import batch_jobs

    batch_jobs.subprocess = _Subprocess()
    print(f"Windows stand-in for the nebius CLI is on. Project: {_project}")
    return _project


def check() -> None:
    """Free end-to-end check: the course's own SpotBatch, the bucket, and a dry-run Job."""
    import os

    import batch_jobs
    from batch_jobs import SpotBatch

    install()
    bucket = os.environ.get("BUCKET", "").strip()
    if not bucket:
        raise SystemExit(f"Set BUCKET in {MODULE2_CODE / '.env'}")
    batch = SpotBatch(bucket, run_id="windows-check")  # profile, project, bucket, S3 access
    batch.show_account()
    jobs = nebius_login.list_jobs(project())
    unfinished = [j for j in jobs if j[2] not in batch_jobs.TERMINAL]
    print(f"Jobs in the project: {len(jobs)}, unfinished: {unfinished or 'none'}")

    # Emma's 3.1 request, validated by Nebius with --dry-run. The real submission step is
    # replaced so nothing is created, and no receipt is written.
    kids = batch_jobs.read_rows(
        HERE.parents[1] / "01-consistent-media-generation-on-serverless-gpus/assets/kids.csv"
    )
    original_submit = batch_jobs.submit_once
    batch_jobs.submit_once = lambda request, receipt: "(dry run only: nothing created)"
    try:
        print("Dry-run of Emma's Job:", batch.submit("emma-dry-run", kids[:1]))
    finally:
        batch_jobs.submit_once = original_submit
    print("OK: the Module 3 code can reach Nebius and the bucket from Windows.")


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    check()
