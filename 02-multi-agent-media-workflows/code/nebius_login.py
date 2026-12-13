"""Sign in to Nebius from Windows without the nebius CLI (my Module 2 / Homework 2 helper).

The course's lesson 2.3 uses the `nebius` CLI profile, but the CLI only supports Ubuntu and
macOS. nebius-serverless can also use a short-lived token from the NEBIUS_IAM_TOKEN
environment variable, plus a project ID. So:

1. In the Nebius web console, open Cloud Shell (its CLI is already signed in) and run
   `nebius iam get-access-token`.
2. Run this script and paste the token at the hidden prompt. It lives only in this
   Python process: it isn't written to .env, to disk, or to the PowerShell history.

Run it on its own to check that everything is ready before a paid run:

    uv run python nebius_login.py

It checks the Nebius token and project, lists Endpoints and Jobs (the Windows stand-in for
`nebius ai endpoint list` and `nebius ai job list`), and checks the Token Factory key.
Nothing is created, so it costs nothing.
"""

import getpass
import os
from pathlib import Path

import dotenv
import requests

HERE = Path(__file__).resolve().parent
TOKEN_FACTORY = "https://api.tokenfactory.nebius.com/v1"
TOKEN_ENV = "NEBIUS_IAM_TOKEN"


def load_env() -> None:
    dotenv.load_dotenv(HERE / ".env", override=True)


def project_id() -> str:
    project = os.environ.get("NEBIUS_PROJECT_ID", "").strip()
    if not project:
        raise SystemExit(
            f"Set NEBIUS_PROJECT_ID in {HERE / '.env'} "
            "(console: project list > ... > Copy project ID)."
        )
    if not project.startswith("project-"):
        raise SystemExit(
            f"NEBIUS_PROJECT_ID starts with {project.split('-')[0]!r}, but an AI Cloud project ID "
            "starts with 'project-'. An 'aiproject-...' ID is a Token Factory project. Copy the ID "
            "from https://console.nebius.com/ (project list > ... > Copy project ID)."
        )
    return project


def login() -> str:
    """Ask for the Cloud Shell token (once per process) and point nebius-serverless at the project.

    Returns the project ID.
    """
    import nebius_serverless as ns

    load_env()
    project = project_id()
    if not os.environ.get(TOKEN_ENV):
        print("In Cloud Shell run:  nebius iam get-access-token")
        token = getpass.getpass("Paste the token (it stays hidden), then press Enter: ").strip()
        if not token:
            raise SystemExit("No token pasted.")
        os.environ[TOKEN_ENV] = token  # this process only
    ns.configure(sdk=_windows_sdk(), project=project)
    return project


def _windows_sdk():
    """A Nebius SDK that signs in with NEBIUS_IAM_TOKEN and trusts certifi's CA list.

    On Windows the Nebius SDK looks for the system certificates with the old
    `certifi-win32` package and fails without it ("Install 'certifi-win32' to access
    Windows certificates"). The `certifi` package is already installed and holds the
    public root certificates the Nebius API uses, so we hand those to the SDK instead.
    nebius-serverless doesn't close an SDK it was given, so we close it at exit.
    """
    import atexit

    import certifi
    from grpc import ssl_channel_credentials
    from nebius.aio.token.static import EnvBearer
    from nebius.sdk import SDK

    sdk = SDK(
        credentials=EnvBearer(TOKEN_ENV),
        tls_credentials=ssl_channel_credentials(Path(certifi.where()).read_bytes()),
        user_agent_prefix="hw2-media-agent",
    )
    atexit.register(sdk.sync_close)
    return sdk


def _sdk():
    from nebius_serverless.core.session import get_sdk

    return get_sdk(None)


def _off_loop(work):
    """Call work() here, or on a worker thread when this thread runs an event loop.

    Jupyter runs every cell inside an event loop, and the Nebius SDK refuses synchronous
    calls there (LoopError). nebius_serverless does the same for its own calls.
    """
    import asyncio
    from concurrent.futures import ThreadPoolExecutor

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return work()
    with ThreadPoolExecutor(1, thread_name_prefix="nebius-login") as pool:
        return pool.submit(work).result()


def _list(client_cls, request_cls, project: str) -> list[dict]:
    """Every item of a List call, as JSON dicts, following the pages."""
    return _off_loop(lambda: _list_here(client_cls, request_cls, project))


def _list_here(client_cls, request_cls, project: str) -> list[dict]:
    import json

    client = client_cls(_sdk())
    items, page_token = [], ""
    while True:
        response = client.list(request_cls(parent_id=project, page_token=page_token)).wait()
        items += [json.loads(i.to_json(preserving_proto_field_name=True)) for i in response.items]
        page_token = response.next_page_token
        if not page_token:
            return items


def _row(record: dict) -> tuple[str, str, str]:
    meta = record.get("metadata") or {}
    status = record.get("status") or {}
    return meta.get("id", "?"), meta.get("name", "?"), status.get("state", "?")


def list_endpoints(project: str) -> list[tuple[str, str, str]]:
    """(id, name, state) of every Endpoint in the project."""
    from nebius.api.nebius.ai.v1 import EndpointServiceClient, ListEndpointsRequest

    return [_row(r) for r in _list(EndpointServiceClient, ListEndpointsRequest, project)]


def list_jobs(project: str) -> list[tuple[str, str, str]]:
    """(id, name, state) of every Job in the project."""
    from nebius.api.nebius.ai.v1 import JobServiceClient, ListJobsRequest

    return [_row(r) for r in _list(JobServiceClient, ListJobsRequest, project)]


S3_ENDPOINT = os.getenv("S3_ENDPOINT_URL", "https://storage.eu-north1.nebius.cloud")
S3_KEY_ENV = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")


def s3_login() -> None:
    """Ask for the Object Storage access key (once per process). Never written anywhere.

    Cloud Shell prints the key ID and the secret (see the study guide); they live only in
    this process's environment, where boto3 finds them.
    """
    for name, label in zip(S3_KEY_ENV, ("access key ID", "secret access key"), strict=True):
        if not os.environ.get(name):
            value = getpass.getpass(f"Paste the {label} (it stays hidden), then press Enter: ")
            if not value.strip():
                raise SystemExit(f"No {label} pasted.")
            os.environ[name] = value.strip()


def _s3_client():
    import boto3

    region = S3_ENDPOINT.removeprefix("https://storage.").split(".")[0]  # e.g. eu-north1
    return boto3.client("s3", endpoint_url=S3_ENDPOINT, region_name=region)


def check_bucket(bucket: str) -> None:
    """Check, for free, that the key can reach the bucket: before a Job costs anything."""
    keys = _s3_client().list_objects_v2(Bucket=bucket, MaxKeys=5).get("KeyCount", 0)
    print(f"OK: the access key can read s3://{bucket} ({keys} objects listed)")


def s3(*args: str) -> None:
    """`aws s3 cp s3://bucket/key local-path` without the AWS CLI: gpu_utils.s3 for Windows."""
    if len(args) != 3 or args[0] != "cp" or not args[1].startswith("s3://"):
        raise ValueError(f"Only 'cp s3://bucket/key local-path' is supported, not {args}")
    bucket, key = args[1].removeprefix("s3://").split("/", 1)
    Path(args[2]).parent.mkdir(parents=True, exist_ok=True)
    _s3_client().download_file(bucket, key, args[2])


AGENT_PREFIX = "agent-"  # the 2.3 notebook names every Endpoint it creates agent-<model>-<time>


def agent_endpoints(project: str) -> list[tuple[str, str, str]]:
    """(id, name, state) of every agent-... Endpoint: gpu_utils.agent_endpoints without the CLI."""
    return [row for row in list_endpoints(project) if row[1].startswith(AGENT_PREFIX)]


def delete_agent_endpoints(project: str, timeout_s: int = 600, every_s: int = 15) -> None:
    """Delete every agent-... Endpoint and wait until none is left, without the nebius CLI.

    The Windows version of gpu_utils.delete_agent_endpoints: same steps, through the SDK.
    It also finds Endpoints the notebook lost track of after a kernel restart. Never raises:
    a refused request is printed and sent again at the next check.
    """
    import time

    import nebius_serverless as ns

    deadline = time.monotonic() + timeout_s
    asked, last = set(), None
    while True:
        try:
            left = agent_endpoints(project)
        except Exception as e:  # noqa: BLE001 - keep checking, as the course's version does
            print(f"couldn't list the Endpoints, checking again: {e}")
            left = last
        if left == []:
            print("no agent-... Endpoint left")
            return
        for endpoint_id, name, state in left or []:
            if state == "DELETING" or endpoint_id in asked:
                continue
            try:
                ns.endpoints.get(endpoint_id, quiet=True).delete(quiet=True)
                asked.add(endpoint_id)
                print(f"deleting {name}")
            except Exception as e:  # noqa: BLE001 - e.g. an operation still running on it
                print(f"{name}: delete refused, asking again later: {e}")
        states = ", ".join(f"{name} {state}" for _, name, state in left or [])
        if time.monotonic() > deadline:
            print(f"still there after {timeout_s} s: {states}. Run this again in a few minutes")
            return
        if left != last:
            print(f"waiting: {states}")
        last = left
        time.sleep(every_s)


def print_resources(project: str) -> None:
    """Print every Endpoint and Job, and warn about any that may still bill."""
    endpoints, jobs = list_endpoints(project), list_jobs(project)
    print(f"Endpoints ({len(endpoints)}):")
    for row in endpoints:
        print("  ", *row)
    print(f"Jobs ({len(jobs)}):")
    for row in jobs:
        print("  ", *row)
    job_done = {"COMPLETED", "FAILED", "ERROR", "CANCELLED"}
    busy = [r for r in endpoints if r[2] != "STOPPED"] + [r for r in jobs if r[2] not in job_done]
    if busy:
        print("WARNING: these may still bill:", ", ".join(f"{name} ({state})" for _, name, state in busy))
    else:
        print("OK: no Endpoint is running and no Job is unfinished.")


def check_token_factory() -> None:
    """List Token Factory models with the API key: free, no tokens used."""
    from agent_utils import FALLBACK_NAMES, MODEL_NAME

    key = os.environ.get("NEBIUS_API_KEY", "").strip()
    if not key:
        raise SystemExit(f"Set NEBIUS_API_KEY in {HERE / '.env'}.")
    response = requests.get(
        f"{TOKEN_FACTORY}/models", headers={"Authorization": f"Bearer {key}"}, timeout=30
    )
    if response.status_code == 401:
        raise SystemExit("Token Factory refused the key (401): copy NEBIUS_API_KEY again.")
    response.raise_for_status()
    names = {m["id"] for m in response.json().get("data", [])}
    print(f"Token Factory key works: {len(names)} models available.")
    for name in (MODEL_NAME, *FALLBACK_NAMES):
        print(f"   {'OK     ' if name in names else 'MISSING'} {name}")


def main() -> None:
    import nebius_serverless as ns

    project = login()
    print()
    ns.whoami()  # prints who the token belongs to and where Endpoints go
    print()
    print_resources(project)
    print()
    check_token_factory()


if __name__ == "__main__":
    main()
