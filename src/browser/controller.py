"""
浏览器自动化模块
使用Playwright控制浏览器访问短视频平台
"""

from pathlib import Path
from typing import Optional
from playwright.sync_api import sync_playwright, Page, Browser
from loguru import logger


class BrowserController:
    """
    浏览器控制器
    负责打开浏览器、访问网页、截图、点击等操作
    """

    def __init__(self, headless: bool = False, viewport: dict = None):
        """
        初始化浏览器控制器

        Args:
            headless: 是否无头模式（True=不显示浏览器窗口）
            viewport: 视窗大小，默认1280x720
        """
        self.headless = headless
        self.viewport = viewport or {"width": 1280, "height": 720}
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self.playwright = None

        logger.info(f"浏览器控制器初始化: headless={headless}, viewport={viewport}")

    def start(self) -> bool:
        """
        启动浏览器

        Returns:
            是否启动成功
        """
        try:
            self.playwright = sync_playwright().start()
            self.browser = self.playwright.chromium.launch(headless=self.headless)
            context = self.browser.new_context(viewport=self.viewport)
            self.page = context.new_page()

            logger.info("浏览器启动成功")
            return True

        except Exception as e:
            logger.error(f"浏览器启动失败: {e}")
            return False

    def navigate(self, url: str, timeout: int = 30000) -> bool:
        """
        导航到指定网址

        Args:
            url: 目标网址
            timeout: 超时时间（毫秒）

        Returns:
            是否导航成功
        """
        if not self.page:
            logger.error("浏览器未启动")
            return False

        try:
            logger.info(f"正在访问: {url}")
            self.page.goto(url, timeout=timeout)
            logger.info(f"成功访问: {url}")
            return True

        except Exception as e:
            logger.error(f"导航失败: {e}")
            return False

    def screenshot(self, output_path: str, full_page: bool = False) -> bool:
        """
        截取屏幕截图

        Args:
            output_path: 截图保存路径
            full_page: 是否截取整个页面

        Returns:
            是否截图成功
        """
        if not self.page:
            logger.error("浏览器未启动")
            return False

        try:
            # 确保目录存在
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)

            self.page.screenshot(path=output_path, full_page=full_page)
            logger.info(f"截图已保存: {output_path}")
            return True

        except Exception as e:
            logger.error(f"截图失败: {e}")
            return False

    def click(self, selector: str, timeout: int = 5000) -> bool:
        """
        点击页面元素

        Args:
            selector: CSS选择器
            timeout: 超时时间（毫秒）

        Returns:
            是否点击成功
        """
        if not self.page:
            logger.error("浏览器未启动")
            return False

        try:
            self.page.click(selector, timeout=timeout)
            logger.info(f"点击成功: {selector}")
            return True

        except Exception as e:
            logger.error(f"点击失败: {e}")
            return False

    def wait_for_selector(self, selector: str, timeout: int = 10000) -> bool:
        """
        等待页面元素出现

        Args:
            selector: CSS选择器
            timeout: 超时时间（毫秒）

        Returns:
            是否找到元素
        """
        if not self.page:
            logger.error("浏览器未启动")
            return False

        try:
            self.page.wait_for_selector(selector, timeout=timeout)
            logger.debug(f"找到元素: {selector}")
            return True

        except Exception as e:
            logger.warning(f"未找到元素: {selector}")
            return False

    def close(self):
        """关闭浏览器"""
        if self.browser:
            self.browser.close()
            logger.info("浏览器已关闭")

        if self.playwright:
            self.playwright.stop()

    def __enter__(self):
        """上下文管理器入口"""
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.close()
