"""地理编码服务 - 地址转经纬度"""
import logging
import requests
from typing import Optional
from travel.config import Config
from travel.models.schemas import GeoLocation, PlaceInfo

logger = logging.getLogger(__name__)


class GeoService:
    """地理编码服务，支持高德API + Nominatim fallback"""

    def __init__(self):
        self.config = Config()
        self.amap_key = self.config.AMAP_API_KEY

    def geocode(self, address: str, city: str = "") -> Optional[GeoLocation]:
        """
        地址转经纬度
        优先使用高德API，失败后 fallback 到 Nominatim
        """
        # 优先高德
        if self.amap_key and self.amap_key != "your_amap_api_key_here":
            result = self._geocode_amap(address, city)
            if result:
                return result

        # Fallback: Nominatim (OpenStreetMap)
        result = self._geocode_nominatim(address)
        if result:
            return result

        logger.warning(f"地理编码失败: {address}")
        return None

    def _geocode_amap(self, address: str, city: str = "") -> Optional[GeoLocation]:
        """高德地图地理编码 API"""
        try:
            params = {
                "key": self.amap_key,
                "address": address,
                "output": "json",
            }
            if city:
                params["city"] = city

            resp = requests.get(
                "https://restapi.amap.com/v3/geocode/geo",
                params=params,
                timeout=10,
            )
            data = resp.json()

            if data.get("status") == "1" and data.get("geocodes"):
                geo = data["geocodes"][0]
                location = geo["location"].split(",")
                lng, lat = float(location[0]), float(location[1])
                return GeoLocation(
                    latitude=lat,
                    longitude=lng,
                    formatted_address=geo.get("formatted_address", address),
                )

        except Exception as e:
            logger.debug(f"高德地理编码失败 ({address}): {e}")
        return None

    def _geocode_nominatim(self, address: str) -> Optional[GeoLocation]:
        """Nominatim (OpenStreetMap) 地理编码"""
        try:
            resp = requests.get(
                "https://nominatim.openstreetmap.org/search",
                params={
                    "q": address,
                    "format": "json",
                    "limit": 1,
                    "accept-language": "zh-CN",
                },
                headers={"User-Agent": "TravelExploreAgent/1.0"},
                timeout=10,
            )
            data = resp.json()

            if data:
                item = data[0]
                return GeoLocation(
                    latitude=float(item["lat"]),
                    longitude=float(item["lon"]),
                    formatted_address=item.get("display_name", address),
                )

        except Exception as e:
            logger.debug(f"Nominatim 地理编码失败 ({address}): {e}")
        return None

    def geocode_places(self, places: list[PlaceInfo]) -> list[PlaceInfo]:
        """批量地理编码，为地点列表填充经纬度"""
        success_count = 0
        for place in places:
            if place.latitude is not None and place.longitude is not None:
                success_count += 1
                continue

            # 构造搜索地址: 优先用完整地址，其次用 "城市+名称"
            search_addr = place.address if place.address else f"{place.city} {place.name}"
            geo = self.geocode(search_addr, city=place.city)

            if geo:
                place.latitude = geo.latitude
                place.longitude = geo.longitude
                if not place.address:
                    place.address = geo.formatted_address
                success_count += 1
                logger.info(f"  地理编码成功: {place.name} -> ({geo.latitude}, {geo.longitude})")
            else:
                logger.warning(f"  地理编码失败: {place.name} ({search_addr})")

        logger.info(f"地理编码完成: {success_count}/{len(places)} 成功")
        return places