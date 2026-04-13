"""基于 SerpAPI 的网页搜索采集"""
import logging
import requests
from travel.config import Config
from travel.models.schemas import RawSearchResult
from travel.scraper.base import BaseScraper

logger = logging.getLogger(__name__)


class SerpAPISearcher(BaseScraper):
    """使用 SerpAPI 进行网页搜索"""

    def __init__(self):
        super().__init__()
        self.api_key = self.config.SERPAPI_KEY
        self.base_url = "https://serpapi.com/search"

    def search(self, city: str, category: str) -> list[RawSearchResult]:
        """通过 SerpAPI 搜索"""
        query_template = self.config.SEARCH_TEMPLATES.get(category, "{city} 旅游推荐")
        query = query_template.format(city=city)

        try:
            params = {
                "q": query,
                "api_key": self.api_key,
                "engine": "google",
                "hl": "zh-CN",
                "gl": "cn",
                "num": self.config.MAX_RESULTS_PER_CATEGORY,
            }
            resp = requests.get(self.base_url, params=params, timeout=self.config.REQUEST_TIMEOUT)
            resp.raise_for_status()
            data = resp.json()

            results = []
            for item in data.get("organic_results", []):
                result = RawSearchResult(
                    title=item.get("title", ""),
                    snippet=item.get("snippet", ""),
                    url=item.get("link", ""),
                    image_urls=[item["thumbnail"]] if item.get("thumbnail") else [],
                    platform=self._detect_platform(item.get("link", "")),
                    full_content=item.get("snippet", ""),
                )
                results.append(result)

            logger.info(f"SerpAPI 搜索 '{query}' 返回 {len(results)} 条结果")
            return results

        except Exception as e:
            logger.error(f"SerpAPI 搜索失败: {e}")
            return []

    @staticmethod
    def _detect_platform(url: str) -> str:
        """根据URL识别平台"""
        platform_map = {
            "xiaohongshu.com": "小红书",
            "dianping.com": "大众点评",
            "mafengwo.cn": "马蜂窝",
            "ctrip.com": "携程",
            "tripadvisor": "猫途鹰",
            "douyin.com": "抖音",
        }
        for domain, name in platform_map.items():
            if domain in url:
                return name
        return "网页"


class DuckDuckGoSearcher(BaseScraper):
    """使用 DuckDuckGo 搜索 (免费备选方案)"""

    def search(self, city: str, category: str) -> list[RawSearchResult]:
        """通过 DuckDuckGo HTML 搜索"""
        query_template = self.config.SEARCH_TEMPLATES.get(category, "{city} 旅游推荐")
        query = query_template.format(city=city)

        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
            resp = requests.get(
                "https://html.duckduckgo.com/html/",
                params={"q": query},
                headers=headers,
                timeout=self.config.REQUEST_TIMEOUT,
            )
            resp.raise_for_status()

            from bs4 import BeautifulSoup
            soup = BeautifulSoup(resp.text, "lxml")
            results = []

            for item in soup.select(".result")[:self.config.MAX_RESULTS_PER_CATEGORY]:
                title_tag = item.select_one(".result__title a")
                snippet_tag = item.select_one(".result__snippet")
                if title_tag:
                    url = title_tag.get("href", "")
                    results.append(RawSearchResult(
                        title=title_tag.get_text(strip=True),
                        snippet=snippet_tag.get_text(strip=True) if snippet_tag else "",
                        url=url,
                        platform=SerpAPISearcher._detect_platform(url),
                    ))

            logger.info(f"DuckDuckGo 搜索 '{query}' 返回 {len(results)} 条结果")
            return results

        except Exception as e:
            logger.error(f"DuckDuckGo 搜索失败: {e}")
            return []