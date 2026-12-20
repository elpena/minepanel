#!/usr/bin/env bash
# Build MinePanel authentication mods/plugins across versions.json and update catalog.json.
# Usage: PANEL_DATA=/srv/minepanel bash auth/build-matrix.sh [regex_filter] [--cleanup-volume]
set -euo pipefail
cd "$(dirname "$0")/.."

FILTER="${1:-}"
CLEAN_VOL="${2:-}"
ROOT="${PANEL_DATA:-/srv/minepanel}"
JARS_DIR="$ROOT/artifacts/jars"
CATALOG="$ROOT/artifacts/catalog.json"
mkdir -p "$JARS_DIR"

python3 - "$FILTER" "$CLEAN_VOL" "$ROOT" << 'PY'
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

flt = sys.argv[1]
clean_vol = sys.argv[2] == "--cleanup-volume"
root = Path(sys.argv[3])
auth_dir = Path("auth").resolve()
jars_dir = root / "artifacts" / "jars"
catalog_path = root / "artifacts" / "catalog.json"

versions = json.loads((auth_dir / "versions.json").read_text())
if flt:
    rx = re.compile(flt)
    selected = [v for v in versions if rx.search(v["id"])]
else:
    selected = versions

print(f"Selected {len(selected)} build target(s) (filter={flt!r})", flush=True)

if catalog_path.is_file():
    cat = json.loads(catalog_path.read_text())
else:
    cat = {"entries": [], "unsupported": []}

entries_by_key = {}
for e in cat.get("entries", []):
    key = (e["loader"], tuple(e.get("mc") or []), e.get("mc_min") or "", e.get("api") or 0)
    entries_by_key[key] = e

unsupported_by_key = {}
for u in cat.get("unsupported", []):
    unsupported_by_key[(u["loader"], u["mc"])] = u


def save_catalog():
    out = {
        "entries": list(entries_by_key.values()),
        "unsupported": list(unsupported_by_key.values()),
    }
    tmp = catalog_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=2) + "\n")
    tmp.replace(catalog_path)


def check_free_gb() -> float:
    return shutil.disk_usage("/").free / (1024 ** 3)


uid = os.getuid()
gid = os.getgid()
current_loader = None

for item in selected:
    tid = item["id"]
    loader = item["loader"]
    if current_loader and current_loader != loader and clean_vol:
        subprocess.run(["docker", "volume", "rm", "-f", f"mp-gradle-{current_loader}"], check=False)
    current_loader = loader

    free_gb = check_free_gb()
    print(f"\n=== [{tid}] free_disk={free_gb:.1f} GiB ===", flush=True)
    if free_gb < 6.0:
        print(f"ERROR: Free disk space ({free_gb:.1f} GiB) below 6 GiB safety floor; stopping!", file=sys.stderr, flush=True)
        sys.exit(2)

    work = Path(f"/tmp/mpbuild/{tid}")
    if work.exists():
        shutil.rmtree(work)
    tmpl_dir = auth_dir / "targets" / item["template"]
    shutil.copytree(tmpl_dir, work)
    shutil.copytree(auth_dir / "common", work / "common")

    # Apply unobf, range, or per-version overrides if present
    mc_list = item.get("mc") or []
    mc_single = mc_list[0] if len(mc_list) == 1 else ""
    mc_t = tuple(int(p) for p in mc_single.split(".") if p.isdigit()) if mc_single else ()
    if item.get("props", {}).get("obfuscated") == "false" and (tmpl_dir / "overrides" / "unobf").is_dir():
        shutil.copytree(tmpl_dir / "overrides" / "unobf", work, dirs_exist_ok=True)
    elif len(mc_t) >= 3 and mc_t[0] == 1 and mc_t >= (1, 21, 9) and (tmpl_dir / "overrides" / "1.21.11").is_dir():
        shutil.copytree(tmpl_dir / "overrides" / "1.21.11", work, dirs_exist_ok=True)
    if mc_single and (tmpl_dir / "overrides" / mc_single).is_dir():
        shutil.copytree(tmpl_dir / "overrides" / mc_single, work, dirs_exist_ok=True)

    props_lines = ["org.gradle.jvmargs=-Xmx3G -XX:MaxMetaspaceSize=768m"]
    for pk, pv in (item.get("props") or {}).items():
        props_lines.append(f"{pk}={pv}")
    (work / "gradle.properties").write_text("\n".join(props_lines) + "\n")

    vol = f"mp-gradle-{loader}"
    # Ensure gradle volume directory is writable by uid:gid
    subprocess.run(
        ["docker", "run", "--rm", "-v", f"{vol}:/gradle", "alpine", "chown", f"{uid}:{gid}", "/gradle"],
        check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    cmd = [
        "docker", "run", "--rm",
        "-u", f"{uid}:{gid}",
        "-e", "GRADLE_USER_HOME=/gradle",
        "-v", f"{vol}:/gradle",
        "-v", f"{work}:/w",
        "-w", "/w",
        item["gradle_image"],
        "gradle", "build", "--no-daemon", "--console=plain",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if proc.returncode != 0:
        tail = "\n".join(proc.stdout.splitlines()[-30:])
        print(f"FAIL [{tid}]:\n{tail}", flush=True)
        reason_line = next(
            (l.strip() for l in reversed(proc.stdout.splitlines()) if "error:" in l or "Exception" in l or "Could not" in l),
            "Gradle build failed",
        )[:220]
        for m in (mc_list or [item.get("mc_min", "unknown")]):
            unsupported_by_key[(loader, m)] = {"loader": loader, "mc": m, "reason": reason_line}
            entries_by_key.pop((loader, (m,), "", item.get("api") or 0), None)
        save_catalog()
        shutil.rmtree(work, ignore_errors=True)
        continue

    libs = sorted((work / "build" / "libs").glob("*.jar"))
    built = [p for p in libs if not p.name.endswith("-sources.jar") and not p.name.endswith("-dev.jar")]
    if not built:
        print(f"FAIL [{tid}]: No output JAR found in build/libs", flush=True)
        shutil.rmtree(work, ignore_errors=True)
        continue

    out_jar = item["out_jar"]
    shutil.copyfile(built[0], jars_dir / out_jar)
    jar_names = [out_jar]

    extra_ok = True
    for extra in item.get("extra_jars") or []:
        edst = jars_dir / extra["name"]
        if not edst.is_file():
            try:
                req = urllib.request.Request(extra["url"], headers={"User-Agent": "MinePanel/0.2.0"})
                with urllib.request.urlopen(req, timeout=30) as resp, edst.open("wb") as out_f:
                    shutil.copyfileobj(resp, out_f)
            except Exception as exc:
                print(f"FAIL [{tid}] downloading {extra['name']}: {exc}", flush=True)
                extra_ok = False
                break
        jar_names.append(extra["name"])

    shutil.rmtree(work, ignore_errors=True)
    if not extra_ok:
        continue

    entry = {
        "loader": loader,
        "jars": jar_names,
        "client": bool(item["client"]),
        "min_java": int(item["java"]),
    }
    if "mc" in item:
        entry["mc"] = item["mc"]
        for m in item["mc"]:
            unsupported_by_key.pop((loader, m), None)
    if "mc_min" in item:
        entry["mc_min"] = item["mc_min"]
    if "api" in item:
        entry["api"] = item["api"]
    if item.get("loader_version"):
        entry["loader_version"] = item["loader_version"]

    key = (loader, tuple(entry.get("mc") or []), entry.get("mc_min") or "", entry.get("api") or 0)
    entries_by_key[key] = entry
    save_catalog()
    print(f"OK [{tid}] -> {jar_names}", flush=True)

if current_loader and clean_vol:
    subprocess.run(["docker", "volume", "rm", "-f", f"mp-gradle-{current_loader}"], check=False)

print("\nBuild pass finished.", flush=True)
PY
