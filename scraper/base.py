"""爬虫基类"""
import time
import logging
from abc import ABC, abstractmethod
from travel.config import Config
from travel.models.schemas import RawSearchResult

logger = logging.getLogger(__name__)


class BaseScraper(ABC):
    """爬虫基类，定义统一接口"""

    def __init__(self):
        self.config = Config()
        self.delay = self.config.SCRAPE_DELAY

    @abstractmethod
    def search(self, city: str, category: str) -> list[RawSearchResult]:
        """
        搜索指定城市和分类的信息
        Args:
            city: 城市名称
            category: 分类 (food/attraction/hotel)
        Returns:
            原始搜索结果列表
        """
        pass

    def search_all(self, city: str) -> list[RawSearchResult]:
        """搜索所有分类"""
        all_results = []
        for category in ["food", "attraction", "hotel"]:
            logger.info(f"正在搜索: {city} - {category}")
            results = self.search(city, category)
            all_results.extend(results)
            time.sleep(self.delay)
            logger.info(f"  找到 {len(results)} 条结果")
        return all_results