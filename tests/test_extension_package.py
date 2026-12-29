"""扩展打包与解压可运行性验证。"""

from __future__ import annotations

import importlib.util
import json
import zipfile
from pathlib import Path


def _load_package_extension_func():
    mod_path = Path("scripts") / "package_extension.py"
    spec = importlib.util.spec_from_file_location("bigo_package_extension", mod_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("failed to load package_extension module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fn = getattr(module, "package_extension", None)
    if fn is None:
        raise RuntimeError("package_extension function not found")
    return fn


def test_package_and_unpacked_structure(tmp_path: Path):
    src_dir = Path("extension")
    out_zip = tmp_path / "bigo-extension.zip"
    unpack_dir = tmp_path / "unpacked"
    package_extension = _load_package_extension_func()

    package_extension(src_dir=src_dir, out_zip=out_zip)
    assert out_zip.exists()

    with zipfile.ZipFile(out_zip, "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        assert "worker.js" in names
        assert "content.js" in names
        assert "style.css" in names
        zf.extractall(unpack_dir)

    manifest_path = unpack_dir / "manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    assert manifest["manifest_version"] == 3
    assert manifest["background"]["service_worker"] == "worker.js"
    assert set(manifest["permissions"]) == {"storage", "activeTab"}
    content_scripts = manifest.get("content_scripts", [])
    assert isinstance(content_scripts, list) and content_scripts
    first = content_scripts[0]
    assert first["js"] == ["content.js"]
    assert first["matches"] == ["https://www.douyin.com/*"]

    for js in first.get("js", []):
        assert (unpack_dir / js).exists()
    for css in first.get("css", []):
        assert (unpack_dir / css).exists()

    icons = manifest.get("icons", {})
    for icon_path in icons.values():
        assert (unpack_dir / str(icon_path)).exists()
