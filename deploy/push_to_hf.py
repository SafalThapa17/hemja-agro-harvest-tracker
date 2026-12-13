"""
Publish the committed code to a Hugging Face Space as a live public demo.
Note: Hugging Face requires a PRO subscription for Docker Spaces (as of Dec 2026);
render.yaml is the free alternative.

One-time setup (in your own terminal):
    source venv/bin/activate
    pip install huggingface_hub
    hf auth login            # paste a Hugging Face token with "write" access

Then, after committing:
    python deploy/push_to_hf.py                 # Space named hemja-agro-harvest-tracker
    python deploy/push_to_hf.py OWNER/NAME      # or choose the Space

Only files committed to git are uploaded (so the real database, models output
and local notes never go). The Space builds the Dockerfile and runs in public
demo mode (HARVEST_PUBLIC=1).
"""
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parent.parent
SPACE_NAME = "hemja-agro-harvest-tracker"

FRONT_MATTER = """---
title: Hemja Agro Harvest Tracker
emoji: 🥔
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
short_description: Cold-storage app with Nepali voice entry and price forecasts
---

"""


def main():
    api = HfApi()
    user = api.whoami()["name"]
    space_id = sys.argv[1] if len(sys.argv) > 1 else f"{user}/{SPACE_NAME}"

    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                           cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if dirty:
        print("Note: uncommitted changes are NOT uploaded; only the last commit is.\n")

    with tempfile.TemporaryDirectory() as tmp:
        archive = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT,
                                 capture_output=True, check=True).stdout
        with tarfile.open(fileobj=BytesIO(archive)) as t:
            t.extractall(tmp, filter="data")
        readme = Path(tmp) / "README.md"
        readme.write_text(FRONT_MATTER + readme.read_text(encoding="utf-8"), encoding="utf-8")

        api.create_repo(space_id, repo_type="space", space_sdk="docker", exist_ok=True, private=False)
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip()
        api.upload_folder(folder_path=tmp, repo_id=space_id, repo_type="space",
                          commit_message=f"Deploy {commit} from GitHub", delete_patterns="*")

    owner, name = space_id.split("/")
    print(f"Uploaded. The Space is building (2-5 minutes):\n  https://huggingface.co/spaces/{space_id}")
    print(f"App address once built:\n  https://{owner.lower()}-{name.lower().replace('_', '-')}.hf.space")


if __name__ == "__main__":
    main()
