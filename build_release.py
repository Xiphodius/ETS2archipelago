"""Build everything for a GitHub release.

    python build_release.py                 # dist/ETS2-Archipelago-<version>.zip (for players)
    python build_release.py --upload DIR    # also a clean copy of the repository in DIR
"""
import html
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = json.loads((ROOT / "worlds/ets2/archipelago.json").read_text("utf-8"))["world_version"]
YAML = "Euro Truck Simulator 2.yaml"
REPO_FILES = ["README.md", "INSTALL.md", "CHANGELOG.md", "LICENSE", "THIRD_PARTY_NOTICES.md", ".gitignore", YAML,
              "build_apworld.py", "build_release.py", "installer", "third_party", "tools", "worlds"]
STYLE = """body{font:16px/1.6 'Segoe UI',sans-serif;max-width:820px;margin:40px auto;padding:0 20px;color:#1d2327}
h1,h2{line-height:1.25}h2{margin-top:2em;border-bottom:2px solid #0b4a9e;padding-bottom:4px}
code{background:#eef1f4;padding:1px 5px;border-radius:3px;overflow-wrap:anywhere}a{color:#0b4a9e}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #cfd6dd;padding:7px 10px;text-align:left;vertical-align:top}
li{margin:4px 0}"""


def inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)


def to_html(markdown: str) -> str:
    """Just the Markdown that INSTALL.md uses: headings, lists, tables and paragraphs, one line per item."""
    out, open_tag = [], ""
    for line in markdown.splitlines() + [""]:
        item = re.match(r"(?:(-)|\d+\.) (.*)", line)
        tag = ("ul" if item.group(1) else "ol") if item else "table" if line.startswith("|") else ""
        if tag != open_tag:
            out += [f"</{open_tag}>"] * bool(open_tag) + [f"<{tag}>"] * bool(tag)
            header, open_tag = True, tag
        if item:
            out.append(f"<li>{inline(item.group(2))}</li>")
        elif tag == "table":
            if not set(line) <= set("|- "):
                cell = "th" if header else "td"
                out.append("<tr>" + "".join(f"<{cell}>{inline(c.strip())}</{cell}>" for c in line.strip("|").split("|"))
                           + "</tr>")
                header = False
        elif line.startswith("#"):
            level, title = len(line) - len(line.lstrip("#")), line.lstrip("# ")
            anchor = re.sub(r"[^a-z0-9 -]", "", title.lower()).replace(" ", "-")
            out.append(f'<h{level} id="{anchor}">{inline(title)}</h{level}>')
        elif line:
            out.append(f"<p>{inline(line)}</p>")
    return (f'<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>ETS2 Archipelago: installation manual</title>'
            f"<style>{STYLE}</style><body>" + "\n".join(out) + "</body></html>")


def main() -> None:
    subprocess.run([sys.executable, str(ROOT / "build_apworld.py")], check=True)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    top = f"ETS2-Archipelago-{VERSION}"
    target = dist / f"{top}.zip"
    manual = to_html((ROOT / "INSTALL.md").read_text("utf-8").replace("VERSION", VERSION))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(ROOT / "installer/Install.bat", f"{top}/Install.bat")
        zf.writestr(f"{top}/Installation manual.html", manual)
        for source in ("installer/install.ps1", "ets2.apworld", "third_party/scs-telemetry.dll", YAML, "LICENSE",
                       "THIRD_PARTY_NOTICES.md"):
            zf.write(ROOT / source, f"{top}/files/{Path(source).name}")
    print(f"Built {target}")

    if "--upload" in sys.argv:
        upload = Path(sys.argv[sys.argv.index("--upload") + 1])
        upload.mkdir(parents=True)  # refuses to overwrite an existing folder
        for name in REPO_FILES:
            source = ROOT / name
            if source.is_dir():
                shutil.copytree(source, upload / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            else:
                shutil.copy2(source, upload / name)
        print(f"Copied the repository to {upload}")


if __name__ == "__main__":
    main()
