"""Zip worlds/ets2 into ets2.apworld (and optionally copy it into your Archipelago install).

    python build_apworld.py                 # build ./ets2.apworld
    python build_apworld.py --install       # also copy into C:/ProgramData/Archipelago/custom_worlds
"""
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
SOURCE = ROOT / "worlds" / "ets2"
OUTPUT = ROOT / "ets2.apworld"
AP_CUSTOM_WORLDS = Path("C:/ProgramData/Archipelago/custom_worlds")

with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as zf:
    for path in SOURCE.rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:
            zf.write(path, Path("ets2") / path.relative_to(SOURCE))
print(f"Built {OUTPUT}")

if "--install" in sys.argv:
    shutil.copy2(OUTPUT, AP_CUSTOM_WORLDS / OUTPUT.name)
    print(f"Copied to {AP_CUSTOM_WORLDS}")
