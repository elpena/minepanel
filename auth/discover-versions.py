#!/usr/bin/env python3
"""Discover upstream Minecraft 1.20.x -> latest versions across Paper, Sponge, Fabric, Forge, and NeoForge."""
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

OUT_PATH = Path(__file__).resolve().parent / "versions.json"


def fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "MinePanel/0.2.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_xml_versions(url: str) -> list[str]:
    req = urllib.request.Request(url, headers={"User-Agent": "MinePanel/0.2.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        root = ET.fromstring(r.read())
    return [v.text.strip() for v in root.findall(".//versions/version") if v.text]


def ver_tuple(v: str) -> tuple[int, ...]:
    parts = []
    for p in v.split("."):
        if not p.isdigit():
            return ()
        parts.append(int(p))
    return tuple(parts)


def is_mc_ge_1_20(v: str) -> bool:
    t = ver_tuple(v)
    if not t:
        return False
    return (t[0] == 1 and len(t) >= 2 and t[1] >= 20) or (t[0] >= 26)


def next_mc_upper(v: str) -> str:
    t = list(ver_tuple(v))
    if len(t) == 2:
        return f"{t[0]}.{t[1]}.1"
    t[-1] += 1
    return ".".join(str(x) for x in t)


def gradle_image_for_java(java_ver: int, modern: bool = True) -> str:
    if java_ver >= 25:
        return "gradle:9.9-jdk25"
    if java_ver >= 21:
        return "gradle:8.14-jdk21" if modern else "gradle:8.10.2-jdk21"
    return "gradle:8.8-jdk17"


def main():
    # 1. Mojang version manifest -> Java majorVersion & obfuscation flag per release
    manifest = fetch_json("https://piston-meta.mojang.com/mc/game/version_manifest_v2.json")
    mc_info = {}
    for item in manifest.get("versions", []):
        if item.get("type") != "release":
            continue
        vid = item["id"]
        if not is_mc_ge_1_20(vid):
            continue
        meta = fetch_json(item["url"])
        java_ver = int((meta.get("javaVersion") or {}).get("majorVersion", 17))
        obf = "client_mappings" in (meta.get("downloads") or {})
        mc_info[vid] = {"java": java_ver, "obfuscated": obf}

    targets = []

    # 2. Paper (single forward-compatible plugin JAR for 1.20.1+)
    targets.append({
        "id": "paper-universal",
        "loader": "paper",
        "template": "paper",
        "mc_min": "1.20.1",
        "java": 17,
        "gradle_image": "gradle:8.8-jdk17",
        "client": False,
        "out_jar": "minepanel-paper.jar",
        "props": {},
    })

    # 3. SpongeVanilla (one JAR per SpongeAPI major with recommended releases >= 1.20)
    sponge_apis = [
        v for v in fetch_xml_versions("https://repo.spongepowered.org/repository/maven-public/org/spongepowered/spongeapi/maven-metadata.xml")
        if re.fullmatch(r"\d+\.\d+\.\d+", v)
    ]
    api_latest_by_major = {}
    for v in sponge_apis:
        maj = int(v.split(".")[0])
        if maj >= 11:
            api_latest_by_major[maj] = v

    sv_data = fetch_json("https://dl-api.spongepowered.org/v2/groups/org.spongepowered/artifacts/spongevanilla/versions?recommended=true&limit=60")
    api_to_mcs: dict[int, list[str]] = {}
    api_to_loader_ver: dict[int, str] = {}
    for ver_key in (sv_data.get("artifacts") or {}).keys():
        # Format: <mc>-<apiMajor>.<minor>.<patch>
        m = re.fullmatch(r"(\d+\.\d+(?:\.\d+)?)-(\d+)\.\d+\.\d+.*", ver_key)
        if not m:
            continue
        mc_v, api_maj = m.group(1), int(m.group(2))
        if not is_mc_ge_1_20(mc_v) or api_maj not in api_latest_by_major:
            continue
        api_to_mcs.setdefault(api_maj, [])
        if mc_v not in api_to_mcs[api_maj]:
            api_to_mcs[api_maj].append(mc_v)
        api_to_loader_ver.setdefault(api_maj, ver_key)

    for api_maj in sorted(api_to_mcs.keys()):
        mcs = sorted(api_to_mcs[api_maj], key=ver_tuple)
        min_java = max(mc_info.get(m, {"java": 21})["java"] for m in mcs)
        targets.append({
            "id": f"sponge-api{api_maj}",
            "loader": "sponge",
            "template": "sponge",
            "mc": mcs,
            "api": api_maj,
            "java": min_java,
            "gradle_image": gradle_image_for_java(min_java, modern=False),
            "client": False,
            "loader_version": api_to_loader_ver[api_maj],
            "out_jar": f"minepanel-sponge-api{api_maj}.jar",
            "props": {
                "sponge_api": api_latest_by_major[api_maj],
                "api_major": str(api_maj),
                "java_release": str(min_java),
            },
        })

    # 4. Fabric (all stable game versions >= 1.20 that have a matching fabric-api release)
    fabric_games = [
        g["version"] for g in fetch_json("https://meta.fabricmc.net/v2/versions/game")
        if g.get("stable") and is_mc_ge_1_20(g["version"])
    ]
    fabric_loaders = [l["version"] for l in fetch_json("https://meta.fabricmc.net/v2/versions/loader") if l.get("stable")]
    latest_floader = fabric_loaders[0]
    fapi_all = fetch_xml_versions("https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/maven-metadata.xml")
    fapi_by_mc = {}
    for fv in fapi_all:
        if "+" in fv:
            suffix = fv.split("+", 1)[1]
            fapi_by_mc[suffix] = fv

    for mc_v in sorted(fabric_games, key=ver_tuple):
        fapi_v = fapi_by_mc.get(mc_v)
        if not fapi_v or mc_v not in mc_info:
            continue
        info = mc_info[mc_v]
        jver = info["java"]
        obf = info["obfuscated"]
        is_legacy = ver_tuple(mc_v) <= (1, 20, 4) and ver_tuple(mc_v)[0] == 1
        tmpl = "fabric-legacy" if is_legacy else "fabric-modern"
        loom_v = "1.8.13" if is_legacy else "1.20.2"
        f_gradle_img = "gradle:8.10.2-jdk21" if is_legacy else "gradle:9.9-jdk25"
        fapi_jar = f"fabric-api-{fapi_v}.jar"
        targets.append({
            "id": f"fabric-{mc_v}",
            "loader": "fabric",
            "template": tmpl,
            "mc": [mc_v],
            "java": jver,
            "gradle_image": f_gradle_img,
            "client": True,
            "loader_version": latest_floader,
            "out_jar": f"minepanel-fabric-{mc_v}.jar",
            "extra_jars": [
                {
                    "name": fapi_jar,
                    "url": f"https://maven.fabricmc.net/net/fabricmc/fabric-api/fabric-api/{fapi_v}/{fapi_jar}",
                }
            ],
            "props": {
                "mc_version": mc_v,
                "loader_version": latest_floader,
                "fapi_version": fapi_v,
                "loom_version": loom_v,
                "java_release": str(jver),
                "obfuscated": "true" if obf else "false",
            },
        })

    # 5. Forge (promotions_slim >= 1.20)
    promos = fetch_json("https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json").get("promos", {})
    forge_mcs = sorted({k.rsplit("-", 1)[0] for k in promos if is_mc_ge_1_20(k.rsplit("-", 1)[0])}, key=ver_tuple)
    for mc_v in forge_mcs:
        if mc_v not in mc_info:
            continue
        fver = promos.get(f"{mc_v}-recommended") or promos.get(f"{mc_v}-latest")
        if not fver:
            continue
        info = mc_info[mc_v]
        jver = info["java"]
        is_legacy = ver_tuple(mc_v) <= (1, 20, 3) and ver_tuple(mc_v)[0] == 1
        fmajor = fver.split(".")[0]
        fg_ver = "6.0.54"
        f_img = "gradle:8.8-jdk17" if jver == 17 else ("gradle:8.10.2-jdk21" if jver == 21 else "gradle:9.9-jdk25")
        targets.append({
            "id": f"forge-{mc_v}",
            "loader": "forge",
            "template": "forge-legacy" if is_legacy else "forge-modern",
            "mc": [mc_v],
            "java": jver,
            "gradle_image": f_img,
            "client": True,
            "loader_version": fver,
            "out_jar": f"minepanel-forge-{mc_v}.jar",
            "props": {
                "mc_version": mc_v,
                "mc_next": next_mc_upper(mc_v),
                "forge_version": fver,
                "forge_major": fmajor,
                "fg_version": fg_ver,
                "java_release": str(jver),
            },
        })

    # 6. NeoForge (stable releases mapped to MC >= 1.20.6)
    nf_versions = [
        v for v in fetch_xml_versions("https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml")
        if "-" not in v
    ]
    nf_by_mc = {}
    for nv in nf_versions:
        segs = nv.split(".")
        if len(segs) < 3 or not all(s.isdigit() for s in segs):
            continue
        maj, minor = int(segs[0]), int(segs[1])
        if maj in (20, 21):
            mc_v = f"1.{maj}" if minor == 0 else f"1.{maj}.{minor}"
            if ver_tuple(mc_v) < (1, 20, 6):
                continue
        elif maj >= 26:
            # 26.1.2.130 -> 26.1.2 ; 26.2.0.95 -> 26.2
            patch = int(segs[2]) if len(segs) >= 4 else 0
            mc_v = f"{maj}.{minor}" if patch == 0 else f"{maj}.{minor}.{patch}"
        else:
            continue
        if mc_v in mc_info:
            nf_by_mc[mc_v] = nv

    for mc_v in sorted(nf_by_mc.keys(), key=ver_tuple):
        nv = nf_by_mc[mc_v]
        jver = mc_info[mc_v]["java"]
        nf_major = nv.split(".")[0]
        targets.append({
            "id": f"neoforge-{mc_v}",
            "loader": "neoforge",
            "template": "neoforge-modern",
            "mc": [mc_v],
            "java": jver,
            "gradle_image": gradle_image_for_java(jver, modern=True),
            "client": True,
            "loader_version": nv,
            "out_jar": f"minepanel-neoforge-{mc_v}.jar",
            "props": {
                "mc_version": mc_v,
                "mc_next": next_mc_upper(mc_v),
                "neoforge_version": nv,
                "nf_major": nf_major,
                "mdg_version": "2.0.150",
                "java_release": str(jver),
            },
        })

    OUT_PATH.write_text(json.dumps(targets, indent=2) + "\n")
    print(f"Wrote {len(targets)} targets to {OUT_PATH}")
    by_loader = {}
    for t in targets:
        by_loader[t["loader"]] = by_loader.get(t["loader"], 0) + 1
    print("Breakdown:", by_loader)


if __name__ == "__main__":
    main()
