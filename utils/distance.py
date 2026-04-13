"""距离计算工具"""
import math
import logging
import requests
from typing import Optional
from travel.config import Config
from travel.models.schemas import PlaceInfo, DistanceResult

logger = logging.getLogger(__name__)


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    使用 Haversine 公式计算两点间的直线距离(公里)
    """
    R = 6371.0  # 地球半径(公里)
    lat1_r, lat2_r = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)

    a = math.sin(dlat / 2) ** 2 + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(dlon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return round(R * c, 2)


def calculate_distance(
    place_a: PlaceInfo, place_b: PlaceInfo, use_amap: bool = True
) -> Optional[DistanceResult]:
    """
    计算两个地点之间的距离
    Args:
        place_a: 起点
        place_b: 终点
        use_amap: 是否使用高德API计算驾车/步行距离
    """
    if not all([place_a.latitude, place_a.longitude, place_b.latitude, place_b.longitude]):
        logger.warning(f"地点缺少坐标: {place_a.name} 或 {place_b.name}")
        return None

    straight = haversine_distance(
        place_a.latitude, place_a.longitude,
        place_b.latitude, place_b.longitude,
    )

    result = DistanceResult(
        from_place=place_a.name,
        to_place=place_b.name,
        straight_distance_km=straight,
    )

    # 使用高德路线规划API获取驾车/步行距离
    if use_amap:
        config = Config()
        if config.AMAP_API_KEY and config.AMAP_API_KEY != "your_amap_api_key_here":
            _fill_amap_route(result, place_a, place_b, config.AMAP_API_KEY)

    return result


def _fill_amap_route(
    result: DistanceResult, place_a: PlaceInfo, place_b: PlaceInfo, api_key: str
):
    """使用高德路线规划API填充驾车/步行距离"""
    origin = f"{place_a.longitude},{place_a.latitude}"
    destination = f"{place_b.longitude},{place_b.latitude}"

    # 驾车路线
    try:
        resp = requests.get(
            "https://restapi.amap.com/v3/direction/driving",
            params={"key": api_key, "origin": origin, "destination": destination},
            timeout=10,
        )
        data = resp.json()
        if data.get("status") == "1" and data.get("route", {}).get("paths"):
            path = data["route"]["paths"][0]
            result.driving_distance_km = round(int(path["distance"]) / 1000, 2)
            result.driving_duration_min = round(int(path["duration"]) / 60, 1)
    except Exception as e:
        logger.debug(f"高德驾车路线查询失败: {e}")

    # 步行路线
    try:
        resp = requests.get(
            "https://restapi.amap.com/v3/direction/walking",
            params={"key": api_key, "origin": origin, "destination": destination},
            timeout=10,
        )
        data = resp.json()
        if data.get("status") == "1" and data.get("route", {}).get("paths"):
            path = data["route"]["paths"][0]
            result.walking_distance_km = round(int(path["distance"]) / 1000, 2)
            result.walking_duration_min = round(int(path["duration"]) / 60, 1)
    except Exception as e:
        logger.debug(f"高德步行路线查询失败: {e}")