import json
from pathlib import Path

CACHE_PATH = Path(r"C:\Users\qkk666\Desktop\新建文件夹 (2)\UnityAssetsCache.json")
TARGET_NAMES = ("M_bb", "M_aa", "M_cc")


cache = json.loads(CACHE_PATH.read_text(encoding="utf-8-sig"))
materials = cache.get("materials", [])
cached_names = {
    item.get("name")
    for item in materials
        if isinstance(item, dict) and isinstance(item.get("name"), str)
}

for name in TARGET_NAMES:
    result = "在" if name in cached_names else "不在"
    print(f"{name}: {result}")