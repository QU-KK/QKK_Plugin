#!/usr/bin/env python3
"""Build a JSON cache of Unity materials and texture assets."""

from datetime import datetime, timezone
import json
import re
from pathlib import Path

print('----开始缓存----')

PROJECT_ROOT = Path(r"G:\V2D4\qukuikui_DM42.Beyond_Beyond_v2d4_project\Assets\Beyond\Arts\Environment\SceneAssets") #扫描路径
ASSETS_DIR = PROJECT_ROOT / "" #拼接
OUTPUT_DIR = Path(r"D:\QKK_Plugin\BlenderPlugin\Blender_Script\09-ZMD\addons\自研") #输出路径
OUTPUT_FILE = OUTPUT_DIR / "UnityAssetsCache.json" #缓存名称

TEXTURE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".tga", ".psd", ".tif", ".tiff",
    ".bmp", ".gif", ".exr", ".hdr", ".dds",
}


def material_name(path: Path) -> str: 
    """Read Unity's serialized material name, falling back to the filename."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return path.stem

    match = re.search(r"^\s*m_Name:\s*(.*?)\s*$", text, flags=re.MULTILINE)
    if not match:
        return path.stem

    name = match.group(1).strip()
    if len(name) >= 2 and name[0] == name[-1] and name[0] in "\"'":
        name = name[1:-1]
    return name


def texture_guid(path: Path):    
    """Read a texture's Unity GUID from its neighboring .meta file."""
    meta_path = Path(str(path) + ".meta")
    try:
        text = meta_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    match = re.search(r"^guid:\s*([0-9a-fA-F]+)\s*$", text, flags=re.MULTILINE)
    return match.group(1) if match else None


def main() -> None:
    if not ASSETS_DIR.is_dir():
        raise FileNotFoundError(f"Unity Assets directory not found: {ASSETS_DIR}")

    materials = []
    mat = 0
    for path in sorted(
        (p for p in ASSETS_DIR.rglob("*") if p.is_file() and p.suffix.lower() == ".mat"),
        key=lambda p: str(p).casefold(),
    ):
        mat += 1
        print('材质'+ str(mat))
        materials.append({
            "name": material_name(path),
            "localPath": str(path.resolve()),
        })

    textures = []
    tex = 0
    for path in sorted(
        (p for p in ASSETS_DIR.rglob("*") if p.is_file() and p.suffix.lower() in TEXTURE_EXTENSIONS),
        key=lambda p: str(p).casefold(),
    ):
        tex += 1
        print('贴图'+ str(tex))
        textures.append({
            "name": path.stem,
            "guid": texture_guid(path),
            "localPath": str(path.resolve()),
        })

    cache = {
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
        "materials": materials,
        "textures": textures,
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    #print(f"Saved: {OUTPUT_FILE}")
    print(f"Materials: {len(materials)}; Textures: {len(textures)}")


if __name__ == "__main__":
    main()