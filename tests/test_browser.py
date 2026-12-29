"""
浏览器自动化测试
"""

import pytest
import sys
from pathlib import Path

# 添加src到路径
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from browser.controller import BrowserController


@pytest.fixture
def local_page(tmp_path):
    page = tmp_path / "player.html"
    page.write_text('<title>BigO</title><main style="height:1800px">Player</main><footer>End</footer>', encoding="utf-8")
    return page.as_uri()


class TestBrowserController:
    """浏览器控制器测试类"""

    def test_browser_start(self):
        """测试浏览器能否正常启动"""
        controller = BrowserController(headless=True)
        result = controller.start()
        assert result is True, "浏览器启动失败"
        controller.close()

    def test_navigate_local(self, local_page):
        with BrowserController(headless=True) as controller:
            assert controller.navigate(local_page)
            assert controller.page.url == local_page
            assert controller.page.title() == "BigO"

    @pytest.mark.browser_slow
    def test_navigate_to_baidu(self):
        """测试能否访问百度（国内可访问）"""
        with BrowserController(headless=True) as controller:
            result = controller.navigate("https://www.baidu.com")
            assert result is True, "导航到百度失败"
            assert "baidu" in controller.page.url

    def test_screenshot(self, local_page):
        """测试截图功能"""
        with BrowserController(headless=True) as controller:
            assert controller.navigate(local_page)

            # 截图保存路径
            screenshot_path = Path("tests/test_output/test_screenshot.png")
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)

            result = controller.screenshot(str(screenshot_path))
            assert result is True, "截图失败"
            assert screenshot_path.exists(), "截图文件未创建"

            # 清理测试文件
            screenshot_path.unlink(missing_ok=True)

    @pytest.mark.skip(
        reason="百度有反爬虫检测，headless模式无法找到搜索框，环境依赖不稳定"
    )
    def test_search_input(self):
        """测试搜索框输入（可选，用于验证元素交互）"""
        with BrowserController(headless=True) as controller:
            controller.navigate("https://www.baidu.com")

            # 等待页面完全加载后再查找搜索框
            controller.page.wait_for_load_state("networkidle", timeout=10000)
            # 百度搜索框选择器可能变化，尝试多个可能的选择器
            found = (
                controller.wait_for_selector("#kw", timeout=8000)
                or controller.wait_for_selector("[name='wd']", timeout=5000)
                or controller.wait_for_selector(".s_ipt", timeout=5000)
            )
            assert found, "未找到搜索框"

    def test_full_page_screenshot(self, local_page):
        """测试整页截图"""
        with BrowserController(headless=True) as controller:
            assert controller.navigate(local_page)

            screenshot_path = Path("tests/test_output/test_fullpage.png")
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)

            result = controller.screenshot(str(screenshot_path), full_page=True)
            assert result is True, "整页截图失败"
            assert screenshot_path.exists(), "截图文件未创建"

            # 检查文件大小（整页截图应该比普通截图大）
            file_size = screenshot_path.stat().st_size
            assert file_size > 1000, "截图文件可能损坏（太小）"

            # 清理
            screenshot_path.unlink(missing_ok=True)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
