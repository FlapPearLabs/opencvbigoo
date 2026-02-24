"""
Labelme JSON 转 YOLO 格式转换器
将Labelme标注的JSON文件转换为YOLO训练格式
"""

import json
import os
from pathlib import Path
from loguru import logger


def labelme_to_yolo(json_dir: str, output_dir: str, class_names: list = None):
    """
    将Labelme JSON标注转换为YOLO格式

    Args:
        json_dir: JSON文件目录
        output_dir: 输出目录
        class_names: 类别名称列表
    """
    if class_names is None:
        class_names = ["breast"]

    json_dir = Path(json_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 创建labels子目录
    labels_dir = output_dir / "labels"
    labels_dir.mkdir(exist_ok=True)

    # 创建images子目录（复制图片）
    images_dir = output_dir / "images"
    images_dir.mkdir(exist_ok=True)

    json_files = list(json_dir.glob("*.json"))
    logger.info(f"找到 {len(json_files)} 个JSON文件")

    converted = 0
    skipped = 0

    for json_file in json_files:
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            # 获取图像尺寸
            image_width = data.get("imageWidth", 0)
            image_height = data.get("imageHeight", 0)

            if image_width == 0 or image_height == 0:
                logger.warning(f"跳过 {json_file.name}: 无效的图像尺寸")
                skipped += 1
                continue

            # 获取标注
            shapes = data.get("shapes", [])

            if not shapes:
                logger.warning(f"跳过 {json_file.name}: 无标注")
                skipped += 1
                continue

            # 转换为YOLO格式
            yolo_lines = []
            for shape in shapes:
                label = shape.get("label", "")
                points = shape.get("points", [])
                shape_type = shape.get("shape_type", "rectangle")

                # 获取类别ID
                if label not in class_names:
                    class_names.append(label)
                class_id = class_names.index(label)

                # 转换坐标
                if shape_type == "rectangle" and len(points) == 2:
                    # 矩形标注
                    x1, y1 = points[0]
                    x2, y2 = points[1]

                    # 转换为YOLO格式 (中心点 + 宽高，归一化)
                    x_center = (x1 + x2) / 2 / image_width
                    y_center = (y1 + y2) / 2 / image_height
                    width = abs(x2 - x1) / image_width
                    height = abs(y2 - y1) / image_height

                    yolo_lines.append(
                        f"{class_id} {x_center:.6f} {y_center:.6f} {width:.6f} {height:.6f}"
                    )

                elif shape_type == "polygon" and len(points) >= 3:
                    # 多边形标注 - 转换为边界框
                    xs = [p[0] for p in points]
                    ys = [p[1] for p in points]
                    x1, x2 = min(xs), max(xs)
                    y1, y2 = min(ys), max(ys)

                    x_center = (x1 + x2) / 2 / image_width
                    y_center = (y1 + y2) / 2 / image_height
                    width = (x2 - x1) / image_width
                    height = (y2 - y1) / image_height

                    yolo_lines.append(
                        f"{class_id} {x_center:.6f} {y_center:.6f} {width:.6f} {height:.6f}"
                    )

            if yolo_lines:
                # 保存YOLO标注文件
                txt_file = labels_dir / f"{json_file.stem}.txt"
                with open(txt_file, "w") as f:
                    f.write("\n".join(yolo_lines))

                # 复制图片
                image_path = json_dir / data.get("imagePath", f"{json_file.stem}.jpg")
                if image_path.exists():
                    import shutil

                    shutil.copy(image_path, images_dir / image_path.name)

                converted += 1
                if converted % 50 == 0:
                    logger.info(f"已转换 {converted} 个文件...")

        except Exception as e:
            logger.error(f"转换失败 {json_file.name}: {e}")
            skipped += 1

    # 保存类别文件
    classes_file = output_dir / "classes.txt"
    with open(classes_file, "w") as f:
        f.write("\n".join(class_names))

    logger.info(f"转换完成:")
    logger.info(f"  成功: {converted}")
    logger.info(f"  跳过: {skipped}")
    logger.info(f"  输出目录: {output_dir}")
    logger.info(f"  类别: {class_names}")

    return converted, skipped


if __name__ == "__main__":
    import sys

    # 默认路径
    json_dir = "D:/opencvbigoo/data/annotated"
    output_dir = "D:/opencvbigoo/data/yolo_dataset"

    if len(sys.argv) > 1:
        json_dir = sys.argv[1]
    if len(sys.argv) > 2:
        output_dir = sys.argv[2]

    print("=" * 50)
    print("Labelme JSON 转 YOLO 格式")
    print("=" * 50)
    print(f"输入目录: {json_dir}")
    print(f"输出目录: {output_dir}")
    print("=" * 50)

    converted, skipped = labelme_to_yolo(json_dir, output_dir)

    print("\n转换完成！")
    print(f"成功转换: {converted} 个文件")
    print(f"跳过: {skipped} 个文件")
