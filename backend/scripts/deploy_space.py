"""
Deploy the backend to a Hugging Face Docker Space.

Uploads Dockerfile, requirements.txt, app/ and space/README.md (as the Space's
README) in a single commit. Hugging Face then rebuilds and restarts the Space.

Needs a WRITE token, saved once with:   hf auth login
(This is separate from HF_TOKEN in .env, which is read-only and only used by
the running app to call Wan 2.2.)

Usage, from backend/ with the venv active:
    python scripts/deploy_space.py                 # deploys to <you>/zuri-v-api
    python scripts/deploy_space.py --space me/my-space
"""

import argparse
import os
import sys
from pathlib import Path

from huggingface_hub import CommitOperationAdd, CommitOperationDelete, HfApi, constants

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SPACE_NAME = "zuri-v-api"
TOP_LEVEL_FILES = ["Dockerfile", "requirements.txt"]


def saved_login_token() -> str | None:
    """
    The token from `hf auth login`. Read from its file on purpose: huggingface_hub
    would otherwise prefer an HF_TOKEN environment variable, which is the read-only one.
    """
    path = Path(constants.HF_TOKEN_PATH)
    return path.read_text().strip() if path.is_file() else None


def local_files() -> dict[str, Path]:
    """Space path -> local file, for everything the Docker image needs."""
    files = {name: BACKEND_DIR / name for name in TOP_LEVEL_FILES}
    for path in sorted((BACKEND_DIR / "app").rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            files[path.relative_to(BACKEND_DIR).as_posix()] = path
    files["README.md"] = BACKEND_DIR / "space" / "README.md"
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy the backend to a Hugging Face Docker Space.")
    parser.add_argument("--space", help=f"Space id, e.g. you/{DEFAULT_SPACE_NAME}")
    args = parser.parse_args()

    token = os.getenv("HF_DEPLOY_TOKEN") or saved_login_token()
    if not token:
        print("Error: no write token found. Run `hf auth login` and paste a token with WRITE access.")
        return 1

    api = HfApi(token=token)
    try:
        username = api.whoami()["name"]
    except Exception as exc:
        print(f"Error: the saved token was rejected ({exc}). Run `hf auth login` again.")
        return 1

    space_id = args.space or f"{username}/{DEFAULT_SPACE_NAME}"

    # Create the Space the first time (public, Docker, free CPU hardware).
    api.create_repo(space_id, repo_type="space", space_sdk="docker", private=False, exist_ok=True)

    files = local_files()
    operations: list[CommitOperationAdd | CommitOperationDelete] = [
        CommitOperationAdd(path_in_repo=repo_path, path_or_fileobj=str(local_path))
        for repo_path, local_path in files.items()
    ]
    # Remove app files that were deleted or renamed locally, so the Space matches the repo.
    remote = api.list_repo_files(space_id, repo_type="space")
    operations += [
        CommitOperationDelete(path_in_repo=path)
        for path in remote
        if path.startswith("app/") and path not in files
    ]

    print(f"Uploading {len(files)} files to {space_id} ...")
    api.create_commit(
        repo_id=space_id,
        repo_type="space",
        operations=operations,
        commit_message="Deploy backend from GitHub repo",
    )

    subdomain = space_id.replace("/", "-").replace("_", "-").replace(".", "-").lower()
    print("Done. Hugging Face is now building the container (usually 2-5 minutes).")
    print(f"  Build logs: https://huggingface.co/spaces/{space_id}?logs=build")
    print(f"  API URL:    https://{subdomain}.hf.space")
    return 0


if __name__ == "__main__":
    sys.exit(main())
