"""打包 Chrome 扩展为 zip。"""

from __future__ import annotations

import argparse
import zipfile
from pathlib import Path


def package_extension(src_dir: Path, out_zip: Path) -> None:
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in src_dir.rglob("*"):
            if path.is_dir():
                continue
            rel = path.relative_to(src_dir)
            zf.write(path, arcname=str(rel).replace("\\", "/"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", default="extension", help="扩展目录")
    parser.add_argument("--out", default="dist/bigo-extension.zip", help="输出zip路径")
    args = parser.parse_args()

    src = Path(args.src)
    out = Path(args.out)
    if not src.exists():
        raise SystemExit(f"扩展目录不存在: {src}")

    package_extension(src, out)
    print(f"打包完成: {out}")


if __name__ == "__main__":
    main()
