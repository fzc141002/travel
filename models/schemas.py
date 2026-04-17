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
    trace_id: Optional[int] = Field(default=None, description="关联的 Agent Trace ID")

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


class QueryHistory(BaseModel):
    """查询历史记录"""
    id: Optional[int] = None
    city: str = Field(description="查询的城市")
    query_type: str = Field(default="explore", description="查询类型: explore / rag_chat")
    query_text: str = Field(default="", description="RAG对话时的原始问题")
    result_count: int = Field(default=0, description="结果数量")
    created_at: Optional[str] = None


class UserPreference(BaseModel):
    """用户偏好"""
    pref_key: str = Field(description="偏好键名")
    pref_value: str = Field(description="偏好值(JSON)")


class RAGResponse(BaseModel):
    """RAG 问答响应"""
    question: str = Field(description="用户原始问题")
    answer: str = Field(description="LLM 生成的回答")
    source_places: list[PlaceInfo] = Field(default_factory=list, description="检索到的相关地点")
    city: Optional[str] = Field(default=None, description="识别出的城市")
    trace_id: Optional[int] = Field(default=None, description="关联的 Agent Trace ID")


# ==================== 行程规划模型 ====================

class ItineraryActivity(BaseModel):
    """行程中的单项活动"""
    time_slot: str = Field(description="时间段: 上午/下午/晚上")
    activity: str = Field(description="活动描述")
    place_name: str = Field(default="", description="关联地点名称")
    category: str = Field(default="", description="类型: 景点/美食/住宿/交通")


class ItineraryDay(BaseModel):
    """单日行程"""
    day_number: int = Field(description="第几天")
    date: str = Field(description="具体日期 YYYY-MM-DD")
    city: str = Field(description="当天主要所在城市")
    activities: list[ItineraryActivity] = Field(default_factory=list, description="当天活动列表")
    hotel: str = Field(default="", description="当晚住宿推荐")
    notes: str = Field(default="", description="备注，如城市间交通提示")


class TripItinerary(BaseModel):
    """完整多城市行程规划"""
    cities: list[str] = Field(description="涉及的城市列表")
    total_days: int = Field(description="总天数")
    start_date: str = Field(description="出发日期 YYYY-MM-DD")
    city_days: dict[str, float] = Field(default_factory=dict, description="各城市分配天数")
    days: list[ItineraryDay] = Field(default_factory=list, description="每日行程")
    summary: str = Field(default="", description="行程总结")
    trace_id: Optional[int] = Field(default=None, description="关联的 Agent Trace ID")


# ==================== Agent Trace 模型 (RL 训练数据) ====================

class AgentTrace(BaseModel):
    """Agent 交互轨迹 — 用于后续 RL/SFT 训练"""
    id: Optional[int] = None
    trace_type: str = Field(description="交互类型: explore / rag_chat / plan_trip")
    user_input: str = Field(description="用户原始输入 (城市名/问题/行程参数等)")
    agent_output: str = Field(description="Agent 最终输出摘要")
    intermediate_steps: str = Field(default="", description="中间步骤 JSON (LLM调用/检索结果等)")
    result_data: str = Field(default="", description="完整结果 JSON (PlaceInfo列表/行程等)")
    user_rating: Optional[int] = Field(default=None, description="用户评分 1-5, None=未评")
    user_feedback: str = Field(default="", description="用户文字反馈")
    duration_ms: Optional[int] = Field(default=None, description="耗时(毫秒)")
    created_at: Optional[str] = None