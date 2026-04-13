"""项目配置管理"""
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    """全局配置"""

    # LLM 配置
    GLM_API_KEY: str = os.getenv("GLM_API_KEY", "")
    DEEPSEEK_API_KEY: str = os.getenv("DEEPSEEK_API_KEY", "")
    LLM_MODEL: str = "glm-4-flash"  # 默认使用 GLM-4-Flash (免费)

    # 高德地图
    AMAP_API_KEY: str = os.getenv("AMAP_API_KEY", "")

    # SerpAPI
    SERPAPI_KEY: str = os.getenv("SERPAPI_KEY", "")

    # 爬虫配置
    SCRAPE_DELAY: float = 2.0  # 请求间隔(秒)
    MAX_RESULTS_PER_CATEGORY: int = 10  # 每个分类最多爬取条数
    REQUEST_TIMEOUT: int = 30  # 请求超时(秒)

    # 搜索关键词模板
    SEARCH_TEMPLATES = {
        "food": "{city} 美食推荐 必吃",
        "attraction": "{city} 景点推荐 必去",
        "hotel": "{city} 住宿推荐 酒店民宿",
    }

    # 数据缓存目录
    DATA_DIR: str = os.path.join(os.path.dirname(__file__), "data")

    # 地图配置
    MAP_DEFAULT_ZOOM: int = 13
    MAP_TILE: str = "https://webrd02.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=1&style=8&x={x}&y={y}&z={z}"