"""小红书爬虫 - 基于 Playwright 无头浏览器"""
import asyncio
import logging
import time
from typing import Optional
from travel.config import Config
from travel.models.schemas import RawSearchResult
from travel.scraper.base import BaseScraper

logger = logging.getLogger(__name__)


class XiaohongshuScraper(BaseScraper):
    """
    小红书爬虫
    使用 Playwright 模拟浏览器访问小红书搜索页面
    提取笔记标题、内容、图片、链接
    """

    XHS_SEARCH_URL = "https://www.xiaohongshu.com/search_result?keyword={keyword}&source=web_search_result_notes"

    def search(self, city: str, category: str) -> list[RawSearchResult]:
        """同步入口"""
        return asyncio.get_event_loop().run_until_complete(self._async_search(city, category))

    async def _async_search(self, city: str, category: str) -> list[RawSearchResult]:
        """异步搜索小红书"""
        query_template = self.config.SEARCH_TEMPLATES.get(category, "{city} 旅游推荐")
        keyword = query_template.format(city=city)

        try:
            from playwright.async_api import async_playwright
        except ImportError:
            logger.error("请安装 playwright: pip install playwright && playwright install chromium")
            return []

        results = []
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                context = await browser.new_context(
                    user_agent=(
                        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    ),
                    viewport={"width": 1440, "height": 900},
                )
                page = await context.new_page()

                url = self.XHS_SEARCH_URL.format(keyword=keyword)
                logger.info(f"小红书搜索: {keyword}")
                await page.goto(url, wait_until="networkidle", timeout=30000)

                # 等待内容加载
                await page.wait_for_timeout(3000)

                # 滚动加载更多内容
                for _ in range(3):
                    await page.evaluate("window.scrollBy(0, 800)")
                    await page.wait_for_timeout(1000)

                # 提取笔记卡片
                notes = await self._extract_notes(page)
                results = notes[:self.config.MAX_RESULTS_PER_CATEGORY]

                await browser.close()

        except Exception as e:
            logger.error(f"小红书爬取失败: {e}")

        logger.info(f"小红书搜索 '{keyword}' 返回 {len(results)} 条结果")
        return results

    async def _extract_notes(self, page) -> list[RawSearchResult]:
        """从页面提取笔记信息"""
        results = []

        try:
            # 小红书搜索结果的笔记卡片选择器
            note_cards = await page.query_selector_all('section.note-item')

            # 备用选择器
            if not note_cards:
                note_cards = await page.query_selector_all('[class*="note-item"]')
            if not note_cards:
                note_cards = await page.query_selector_all('a[href*="/explore/"]')

            for card in note_cards:
                try:
                    result = await self._parse_note_card(card)
                    if result:
                        results.append(result)
                except Exception as e:
                    logger.debug(f"解析笔记卡片失败: {e}")
                    continue

        except Exception as e:
            logger.error(f"提取笔记失败: {e}")

        return results

    async def _parse_note_card(self, card) -> Optional[RawSearchResult]:
        """解析单个笔记卡片"""
        # 提取标题
        title_el = await card.query_selector('[class*="title"]')
        title = await title_el.inner_text() if title_el else ""

        if not title:
            title_el = await card.query_selector("a")
            title = await title_el.inner_text() if title_el else ""

        if not title.strip():
            return None

        # 提取链接
        link_el = await card.query_selector("a[href]")
        href = await link_el.get_attribute("href") if link_el else ""
        url = f"https://www.xiaohongshu.com{href}" if href and not href.startswith("http") else href

        # 提取图片
        img_el = await card.query_selector("img")
        img_src = await img_el.get_attribute("src") if img_el else ""
        image_urls = [img_src] if img_src else []

        # 提取摘要
        desc_el = await card.query_selector('[class*="desc"]')
        snippet = await desc_el.inner_text() if desc_el else ""

        return RawSearchResult(
            title=title.strip(),
            snippet=snippet.strip(),
            url=url,
            image_urls=image_urls,
            platform="小红书",
        )