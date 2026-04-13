"""Pydantic 数据模型定义"""
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class Category(str, Enum):
    """地点分类"""
    FOOD = "美食"
    ATTRACTION = "景点"
    HOTEL = "住宿"


class PlaceInfo(BaseModel):
    """单个地点的结构化信息"""
    name: str = Field(description="地点名称，如餐厅名、景点名、酒店名")
    category: Category = Field(description="分类: 美食/景点/住宿")
    address: str = Field(default="", description="详细地址")
    city: str = Field(default="", description="所在城市")
    description: str = Field(default="", description="推荐理由或简介")
    rating: Optional[float] = Field(default=None, description="评分 0-5")
    image_url: Optional[str] = Field(default=None, description="图片URL")
    source_url: str = Field(default="", description="信息来源的原始链接")
    source_platform: str = Field(default="", description="来源平台，如小红书、大众点评")
    tags: list[str] = Field(default_factory=list, description="标签列表")
    latitude: Optional[float] = Field(default=None, description="纬度")
    longitude: Optional[float] = Field(default=None, description="经度")
    price_range: Optional[str] = Field(default=None, description="价格区间")


class RawSearchResult(BaseModel):
    """爬虫原始搜索结果"""
    title: str = Field(description="标题")
    snippet: str = Field(default="", description="摘要/正文片段")
    url: str = Field(description="原始链接")
    image_urls: list[str] = Field(default_factory=list, description="图片URL列表")
    platform: str = Field(default="web", description="来源平台")
    full_content: str = Field(default="", description="完整正文内容")


class GeoLocation(BaseModel):
    """地理坐标"""
    latitude: float = Field(description="纬度")
    longitude: float = Field(description="经度")
    formatted_address: str = Field(default="", description="格式化地址")


class DistanceResult(BaseModel):
    """两点间距离计算结果"""
    from_place: str = Field(description="起点名称")
    to_place: str = Field(description="终点名称")
    straight_distance_km: float = Field(description="直线距离(公里)")
    driving_distance_km: Optional[float] = Field(default=None, description="驾车距离(公里)")
    driving_duration_min: Optional[float] = Field(default=None, description="驾车时间(分钟)")
    walking_distance_km: Optional[float] = Field(default=None, description="步行距离(公里)")
    walking_duration_min: Optional[float] = Field(default=None, description="步行时间(分钟)")


class TravelExploreResult(BaseModel):
    """完整的旅游探索结果"""
    city: str = Field(description="探索的城市")
    places: list[PlaceInfo] = Field(default_factory=list, description="所有地点列表")
    map_html_path: Optional[str] = Field(default=None, description="生成的地图HTML文件路径")

    @property
    def food_places(self) -> list[PlaceInfo]:
        return [p for p in self.places if p.category == Category.FOOD]

    @property
    def attraction_places(self) -> list[PlaceInfo]:
        return [p for p in self.places if p.category == Category.ATTRACTION]

    @property
    def hotel_places(self) -> list[PlaceInfo]:
        return [p for p in self.places if p.category == Category.HOTEL]

    @property
    def geocoded_places(self) -> list[PlaceInfo]:
        """已完成地理编码的地点"""
        return [p for p in self.places if p.latitude is not None and p.longitude is not None]