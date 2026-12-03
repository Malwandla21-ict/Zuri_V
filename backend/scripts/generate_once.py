"""
Phase 1: prove the AI works.

Sends ONE image + prompt to a Wan 2.2 image-to-video Hugging Face Space
and saves the resulting video to disk. No web server, no database: just
the smallest possible test that the AI connection works.

Note: each run uses real GPU quota (about 1 of your ~3 free runs a day).

Usage (from the backend/ folder, with the venv active):
    python scripts/generate_once.py path/to/image.jpg "the cat slowly turns its head"
    python scripts/generate_once.py photo.png "waves crash on the shore" --duration 2
"""

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from gradio_client import Client, handle_file

# The .env file lives in the repo root (two folders up from this script).
REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

DEFAULT_SPACE = "zerogpu-aoti/wan2-2-fp8da-aoti-faster"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Turn one image into one short video.")
    parser.add_argument("image", type=Path, help="Path to the input image (jpg/png/webp)")
    parser.add_argument("prompt", help="Describe the motion you want")
    parser.add_argument(
        "--duration",
        type=float,
        default=2.0,
        help="Video length in seconds (shorter = less GPU quota). Default: 2.0",
    )
    parser.add_argument("--steps", type=int, default=6, help="Inference steps. Default: 6")
    return parser.parse_args()


def is_quota_error(message: str) -> bool:
    """Hugging Face ZeroGPU reports quota problems with messages like these."""
    text = message.lower()
    return any(
        phrase in text
        for phrase in ("quota", "exceeded your gpu", "gpu duration", "zerogpu", "retry in")
    )


def main() -> int:
    args = parse_args()

    if not args.image.is_file():
        print(f"Error: image not found: {args.image}")
        return 1

    token = os.getenv("HF_TOKEN")
    if not token or token.startswith("hf_your_token"):
        print("Error: HF_TOKEN is missing. Put your Hugging Face read token in the .env file.")
        return 1

    space_id = os.getenv("HF_SPACE_ID") or DEFAULT_SPACE

    # 1. Connect to the Space. Passing the token makes the GPU time count
    #    against YOUR free quota instead of the much smaller anonymous one.
    print(f"Connecting to {space_id} ...")
    client = Client(space_id, token=token, verbose=False)

    # 2. Call the endpoint we found with client.view_api().
    #    handle_file() uploads the local image so the Space can read it.
    print(f"Generating a {args.duration}s video (this can take 1-5 minutes, plus queue time)...")
    started = time.time()
    try:
        result = client.predict(
            input_image=handle_file(str(args.image)),
            prompt=args.prompt,
            steps=args.steps,
            duration_seconds=args.duration,
            randomize_seed=True,
            api_name="/generate_video",
        )
    except Exception as exc:  # gradio_client raises AppError and others
        message = str(exc)
        if is_quota_error(message):
            print("Your free Hugging Face GPU quota is used up for now.")
            print("   It refills over time (roughly daily). Try again later.")
        else:
            print(f"Error: generation failed: {message}")
        return 1

    elapsed = time.time() - started

    # 3. The Space returns (video, seed). Depending on the gradio version the
    #    video is either a file path string or a dict like {"video": path}.
    video, seed = result
    video_path = video["video"] if isinstance(video, dict) else video

    # 4. gradio_client downloads the file into a temp folder; copy it somewhere we can find it.
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    destination = OUTPUT_DIR / f"{args.image.stem}_{int(time.time())}.mp4"
    shutil.copy(video_path, destination)

    print(f"Done in {elapsed:.0f}s (seed {int(seed)})")
    print(f"Saved to: {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
