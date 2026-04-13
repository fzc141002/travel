"""旅游探索 Agent - 主编排逻辑
输入一个城市名，自动完成: 搜索 → 结构化提取 → 地理编码 → 地图渲染
"""
import logging
import time
from typing import Optional, Callable
from travel.config import Config
from travel.models.schemas import PlaceInfo, TravelExploreResult, Category
from travel.scraper.web_search import SerpAPISearcher, DuckDuckGoSearcher
from travel.scraper.xiaohongshu import XiaohongshuScraper
from travel.extractor.llm_extractor import LLMExtractor
from travel.geocoder.geo_service import GeoService
from travel.map_renderer.map_builder import MapBuilder
from travel.utils.distance import calculate_distance

logger = logging.getLogger(__name__)


class TravelAgent:
    """
    旅游探索 Agent
    输入城市名 → 自动搜索、提取、编码、渲染地图
    """

    def __init__(self, progress_callback: Optional[Callable[[str, float], None]] = None):
        """
        Args:
            progress_callback: 进度回调函数 (message, progress_pct)
        """
        self.config = Config()
        self.extractor = LLMExtractor()
        self.geo_service = GeoService()
        self.map_builder = MapBuilder()
        self.progress_callback = progress_callback

        # 根据配置选择搜索器
        if self.config.SERPAPI_KEY and self.config.SERPAPI_KEY != "your_serpapi_key_here":
            self.web_searcher = SerpAPISearcher()
        else:
            self.web_searcher = DuckDuckGoSearcher()
            logger.info("未配置 SerpAPI Key，使用 DuckDuckGo 搜索")

        # 小红书爬虫 (可选)
        self.xhs_scraper = XiaohongshuScraper()

    def _report_progress(self, message: str, pct: float):
        """报告进度"""
        logger.info(f"[{pct:.0%}] {message}")
        if self.progress_callback:
            self.progress_callback(message, pct)

    def explore(self, city: str, use_xhs: bool = False) -> TravelExploreResult:
        """
        完整的旅游探索流程
        Args:
            city: 城市名称
            use_xhs: 是否启用小红书爬虫 (默认关闭，因反爬较严)
        Returns:
            TravelExploreResult 包含所有地点和地图
        """
        result = TravelExploreResult(city=city)
        all_places: list[PlaceInfo] = []

        # ========== Step 1: 搜索采集 ==========
        self._report_progress(f"正在搜索 {city} 的美食、景点、住宿信息...", 0.1)

        for category in ["food", "attraction", "hotel"]:
            category_cn = {"food": "美食", "attraction": "景点", "hotel": "住宿"}[category]
            self._report_progress(f"搜索 {city} {category_cn}...", 0.1 + 0.05 * ["food", "attraction", "hotel"].index(category))

            # 网页搜索
            web_results = self.web_searcher.search(city, category)
            logger.info(f"网页搜索 [{category_cn}] 获取 {len(web_results)} 条结果")

            # 小红书搜索 (可选)
            xhs_results = []
            if use_xhs:
                try:
                    xhs_results = self.xhs_scraper.search(city, category)
                    logger.info(f"小红书搜索 [{category_cn}] 获取 {len(xhs_results)} 条结果")
                except Exception as e:
                    logger.warning(f"小红书搜索失败: {e}")

            # 合并结果
            raw_results = web_results + xhs_results

            # ========== Step 2: LLM 结构化提取 ==========
            self._report_progress(f"AI 分析 {category_cn} 信息...", 0.3 + 0.1 * ["food", "attraction", "hotel"].index(category))

            if raw_results:
                places = self.extractor.extract_places(city, category, raw_results)
                all_places.extend(places)
                logger.info(f"[{category_cn}] 提取出 {len(places)} 个地点")
            else:
                logger.warning(f"[{category_cn}] 无搜索结果，跳过提取")

            time.sleep(0.5)

        # 去重 (按名称去重)
        seen_names = set()
        unique_places = []
        for p in all_places:
            if p.name not in seen_names:
                seen_names.add(p.name)
                unique_places.append(p)
        all_places = unique_places
        logger.info(f"去重后共 {len(all_places)} 个地点")

        # ========== Step 3: 地理编码 ==========
        self._report_progress(f"正在进行地理编码 ({len(all_places)} 个地点)...", 0.6)
        all_places = self.geo_service.geocode_places(all_places)

        geocoded = [p for p in all_places if p.latitude and p.longitude]
        logger.info(f"地理编码完成: {len(geocoded)}/{len(all_places)} 成功")

        # ========== Step 4: 地图渲染 ==========
        self._report_progress("正在生成交互式地图...", 0.85)
        travel_map = self.map_builder.build_map(all_places, city)
        map_path = self.map_builder.save_map(travel_map, city)

        # 组装结果
        result.places = all_places
        result.map_html_path = map_path

        self._report_progress(
            f"探索完成！共找到 {len(all_places)} 个地点 "
            f"(美食{len(result.food_places)} 景点{len(result.attraction_places)} 住宿{len(result.hotel_places)})",
            1.0,
        )

        return result

    def calc_distance(self, place_a: PlaceInfo, place_b: PlaceInfo):
        """计算两个地点间的距离"""
        return calculate_distance(place_a, place_b)


def run_cli(city: str):
    """命令行直接运行"""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    print(f"\n{'='*50}")
    print(f"  旅游探索 Agent - 探索 {city}")
    print(f"{'='*50}\n")

    agent = TravelAgent()
    result = agent.explore(city)

    print(f"\n{'='*50}")
    print(f"  探索结果: {city}")
    print(f"{'='*50}")
    print(f"  美食: {len(result.food_places)} 个")
    print(f"  景点: {len(result.attraction_places)} 个")
    print(f"  住宿: {len(result.hotel_places)} 个")
    print(f"  地图: {result.map_html_path}")
    print(f"{'='*50}\n")

    for place in result.places:
        coord = f"({place.latitude}, {place.longitude})" if place.latitude else "(未定位)"
        print(f"  [{place.category.value}] {place.name} - {place.address} {coord}")
        if place.description:
            print(f"         {place.description}")
        if place.source_url:
            print(f"         🔗 {place.source_url}")
        print()

    return result


if __name__ == "__main__":
    import sys
    city_name = sys.argv[1] if len(sys.argv) > 1 else "成都"
    run_cli(city_name)