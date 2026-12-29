"""Is an update signed with the key installed apps know, and for the right version?

    python3 check.py BlitZave.app.tar.gz.sig 0.4.1

Installed apps refuse any other, so a release signed with the wrong key would reach nobody.
This compares the key's ID and the version; the app itself checks the signature.
"""

import base64
import json
import sys
from pathlib import Path


def lines(text: str) -> list[str]:
    """Tauri keeps minisign's small text files base64-encoded."""
    return base64.b64decode(text).decode().splitlines()


def key_id(line: str) -> bytes:
    return base64.b64decode(line)[2:10]  # after two bytes that name the algorithm


signature = lines(Path(sys.argv[1]).read_text())
config = json.loads((Path(__file__).parents[1] / "tauri.conf.json").read_text())
public = lines(config["plugins"]["updater"]["pubkey"])
if key_id(signature[1]) != key_id(public[1]):
    sys.exit("Signed with a different key than the one in app/tauri.conf.json.")
if f"version:{sys.argv[2]}" not in signature[2].removeprefix("trusted comment: ").split("\t"):
    sys.exit(f"The signature isn't for version {sys.argv[2]}.")
print("Signed with the key installed apps know, for this version.")
