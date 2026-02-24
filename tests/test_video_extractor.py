"""
视频帧提取测试
"""

import pytest
import sys
import cv2
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from utils.video_extractor import VideoFrameExtractor, extract_video_frames


class TestVideoFrameExtractor:
    """视频帧提取器测试"""

    def test_init(self):
        """测试初始化"""
        extractor = VideoFrameExtractor("tests/test_output/frames")
        assert extractor.output_dir.exists()

    def test_extract_from_nonexistent_video(self):
        """测试提取不存在的视频"""
        extractor = VideoFrameExtractor("tests/test_output/frames")
        frames = extractor.extract_frames("nonexistent.mp4")
        assert len(frames) == 0

    def test_quality_check(self):
        """测试质量检查"""
        extractor = VideoFrameExtractor()

        # 创建清晰图像
        clear_img = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
        assert extractor._check_quality(clear_img, 0.1) is True

        # 创建模糊图像
        blur_img = cv2.GaussianBlur(clear_img, (21, 21), 0)
        assert extractor._check_quality(blur_img, 0.9) == False

    def test_hash_functions(self):
        """测试哈希函数"""
        extractor = VideoFrameExtractor()

        # 创建两张相似图像
        img1 = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
        img2 = img1.copy()

        hash1 = extractor._compute_hash(img1)
        hash2 = extractor._compute_hash(img2)

        # 相同图像应该完全相似
        assert extractor._is_similar(hash1, hash2) is True

        # 创建不同图像
        img3 = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
        hash3 = extractor._compute_hash(img3)

        # 不同图像应该不相似
        assert extractor._is_similar(hash1, hash3) is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
