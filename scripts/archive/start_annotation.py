#!/usr/bin/env python
# -*- coding: utf-8 -*-
import sys
from pathlib import Path

# 添加虚拟环境路径
sys.path.insert(0, r"D:\opencvbigoo\venv\Lib\site-packages")

# 设置环境变量
import os

os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = (
    r"D:\opencvbigoo\venv\Lib\site-packages\PyQt5\Qt5\plugins"
)

try:
    print("正在启动LabelImg...")
    from labelImg.labelImg import main

    main()
except Exception as e:
    print(f"错误: {e}")
    import traceback

    traceback.print_exc()
    input("\n按回车键退出...")
