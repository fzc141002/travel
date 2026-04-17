"""旅游探索 Agent - 主编排逻辑
输入一个城市名，自动完成: 搜索 → 结构化提取 → 地理编码 → 地图渲染
"""
import json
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
from travel.database.db_service import DBService
from travel.database.vector_store import VectorStore
from travel.database.rag_engine import RAGEngine
from travel.database.doc_loader import DocumentLoader
from travel.models.schemas import RAGResponse, TripItinerary
from travel.agent.itinerary_planner import ItineraryPlanner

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

        # 数据库 & RAG
        self.db = DBService()
        self.vector_store = VectorStore()
        self.rag_engine = RAGEngine(db_service=self.db, vector_store=self.vector_store)
        self.doc_loader = DocumentLoader(db=self.db, vs=self.vector_store)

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
        _start = time.time()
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

        # ========== Step 5: 持久化存储 ==========
        self._report_progress("正在保存数据到数据库...", 0.92)
        self.db.save_places(all_places)
        self.vector_store.add_places(all_places)
        self.db.save_query_history(
            city=city, query_type="explore", result_count=len(all_places),
        )

        self._report_progress(
            f"探索完成！共找到 {len(all_places)} 个地点 "
            f"(美食{len(result.food_places)} 景点{len(result.attraction_places)} 住宿{len(result.hotel_places)})",
            1.0,
        )

        # ========== Trace 记录 ==========
        duration_ms = int((time.time() - _start) * 1000)
        output_summary = (
            f"探索 {city}: {len(all_places)} 个地点 "
            f"(美食{len(result.food_places)} 景点{len(result.attraction_places)} 住宿{len(result.hotel_places)})"
        )
        trace_id = self.db.save_trace(
            trace_type="explore",
            user_input=city,
            agent_output=output_summary,
            result_data=json.dumps(
                [{"name": p.name, "category": p.category.value, "city": p.city} for p in all_places],
                ensure_ascii=False,
            ),
            duration_ms=duration_ms,
        )
        result.trace_id = trace_id

        return result

    def calc_distance(self, place_a: PlaceInfo, place_b: PlaceInfo):
        """计算两个地点间的距离"""
        return calculate_distance(place_a, place_b)

    def chat(self, question: str) -> RAGResponse:
        """RAG 智能问答"""
        _start = time.time()
        resp = self.rag_engine.chat(question)
        duration_ms = int((time.time() - _start) * 1000)
        trace_id = self.db.save_trace(
            trace_type="rag_chat",
            user_input=question,
            agent_output=resp.answer[:500],
            intermediate_steps=json.dumps(
                {"city": resp.city, "source_count": len(resp.source_places)},
                ensure_ascii=False,
            ),
            duration_ms=duration_ms,
        )
        resp.trace_id = trace_id
        return resp

    def get_history(self, limit: int = 20):
        """获取查询历史"""
        return self.db.get_query_history(limit=limit)

    def get_explored_cities(self) -> list[str]:
        """获取所有已探索过的城市"""
        return self.db.get_all_cities()

    # ======================== 文档导入 ========================

    def load_document(self, file_path: str, city: Optional[str] = None,
                      category: str = "综合攻略", title: Optional[str] = None) -> dict:
        """导入单个文档文件 (.txt / .md / .pdf)"""
        return self.doc_loader.load_file(file_path, city=city,
                                         category=category, title=title)

    def load_document_text(self, title: str, content: str,
                           city: Optional[str] = None,
                           category: str = "综合攻略") -> dict:
        """导入纯文本内容"""
        return self.doc_loader.load_text(title, content, city=city,
                                         category=category)

    def load_document_directory(self, dir_path: str,
                                city: Optional[str] = None,
                                category: str = "综合攻略") -> list[dict]:
        """批量导入目录下所有文档"""
        return self.doc_loader.load_directory(dir_path, city=city,
                                              category=category)

    def list_documents(self) -> list[dict]:
        """列出所有已导入的文档"""
        return self.doc_loader.list_documents()

    def delete_document(self, doc_id: str):
        """删除文档及其向量数据"""
        self.doc_loader.delete_document(doc_id)

    # ======================== 用户偏好 ========================

    def set_preference(self, key: str, value: str):
        """设置用户偏好"""
        self.db.set_preference(key, value)

    def get_preferences(self) -> dict[str, str]:
        """获取所有用户偏好"""
        return self.db.get_all_preferences()

    def load_city_from_db(self, city: str) -> Optional[TravelExploreResult]:
        """从数据库加载历史探索结果（无需重新爬取）"""
        places = self.db.get_places_by_city(city)
        if not places:
            return None
        result = TravelExploreResult(city=city, places=places)
        # 重新生成地图
        travel_map = self.map_builder.build_map(places, city)
        result.map_html_path = self.map_builder.save_map(travel_map, city)
        return result

    def plan_trip(
        self, cities: list[str], total_days: int, start_date: str,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> TripItinerary:
        """
        多城市行程规划
        """
        _start = time.time()

        def _report(msg):
            logger.info(msg)
            if progress_callback:
                progress_callback(msg)

        city_places: dict[str, list] = {}

        for city in cities:
            # 优先从数据库加载
            db_places = self.db.get_places_by_city(city)
            if db_places:
                _report(f"✅ {city}: 从数据库加载 {len(db_places)} 个地点")
                city_places[city] = db_places
            else:
                _report(f"🔍 {city}: 数据库无记录，开始在线探索...")
                result = self.explore(city)
                city_places[city] = result.places
                _report(f"✅ {city}: 探索完成，获取 {len(result.places)} 个地点")

        _report("🗓️ 正在生成行程规划...")
        planner = ItineraryPlanner()
        itinerary = planner.plan(city_places, total_days, start_date)
        _report("✅ 行程规划生成完成！")

        # ========== Trace 记录 ==========
        duration_ms = int((time.time() - _start) * 1000)
        user_input = json.dumps(
            {"cities": cities, "total_days": total_days, "start_date": start_date},
            ensure_ascii=False,
        )
        trace_id = self.db.save_trace(
            trace_type="plan_trip",
            user_input=user_input,
            agent_output=itinerary.summary[:500],
            intermediate_steps=json.dumps(
                {"city_days": itinerary.city_days, "city_order": itinerary.cities},
                ensure_ascii=False,
            ),
            result_data=json.dumps(
                [{"day": d.day_number, "city": d.city, "activities": len(d.activities)} for d in itinerary.days],
                ensure_ascii=False,
            ),
            duration_ms=duration_ms,
        )
        itinerary.trace_id = trace_id
        return itinerary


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