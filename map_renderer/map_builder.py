"""Folium 交互式地图构建器"""
import os
import logging
import folium
from folium.plugins import MarkerCluster
from travel.config import Config
from travel.models.schemas import PlaceInfo, Category

logger = logging.getLogger(__name__)

# 分类颜色和图标映射
CATEGORY_STYLE = {
    Category.FOOD: {"color": "orange", "icon": "cutlery", "prefix": "fa", "label": "美食"},
    Category.ATTRACTION: {"color": "green", "icon": "camera", "prefix": "fa", "label": "景点"},
    Category.HOTEL: {"color": "blue", "icon": "bed", "prefix": "fa", "label": "住宿"},
}


class MapBuilder:
    """交互式地图构建器"""

    def __init__(self):
        self.config = Config()

    def build_map(self, places: list[PlaceInfo], city: str = "") -> folium.Map:
        """
        构建包含所有地点的交互式地图
        Args:
            places: 已完成地理编码的地点列表
            city: 城市名(用于标题)
        Returns:
            folium.Map 对象
        """
        # 过滤出有坐标的地点
        valid_places = [p for p in places if p.latitude and p.longitude]
        if not valid_places:
            logger.warning("没有可用于地图的地点(均无坐标)")
            # 返回一个中国中心的默认地图
            return folium.Map(location=[35.86, 104.19], zoom_start=5)

        # 计算中心点
        avg_lat = sum(p.latitude for p in valid_places) / len(valid_places)
        avg_lng = sum(p.longitude for p in valid_places) / len(valid_places)

        # 创建地图 (使用高德瓦片)
        m = folium.Map(
            location=[avg_lat, avg_lng],
            zoom_start=self.config.MAP_DEFAULT_ZOOM,
            tiles=self.config.MAP_TILE,
            attr="高德地图",
        )

        # 添加 OpenStreetMap 作为备选图层
        folium.TileLayer("OpenStreetMap", name="OpenStreetMap").add_to(m)

        # 为每个分类创建图层组
        layer_groups = {}
        for cat, style in CATEGORY_STYLE.items():
            fg = folium.FeatureGroup(name=f"{style['label']} ({style['color']})")
            layer_groups[cat] = fg
            fg.add_to(m)

        # 添加地点标记
        for place in valid_places:
            style = CATEGORY_STYLE.get(place.category, CATEGORY_STYLE[Category.FOOD])
            popup_html = self._build_popup_html(place)
            tooltip = f"{place.name} ({style['label']})"

            marker = folium.Marker(
                location=[place.latitude, place.longitude],
                popup=folium.Popup(popup_html, max_width=350),
                tooltip=tooltip,
                icon=folium.Icon(
                    color=style["color"],
                    icon=style["icon"],
                    prefix=style["prefix"],
                ),
            )

            # 添加到对应分类的图层
            layer = layer_groups.get(place.category)
            if layer:
                marker.add_to(layer)
            else:
                marker.add_to(m)

        # 添加图层控制
        folium.LayerControl(collapsed=False).add_to(m)

        # 添加标题
        if city:
            title_html = f'''
            <div style="position:fixed;top:10px;left:50%;transform:translateX(-50%);
                        z-index:9999;background:white;padding:10px 20px;
                        border-radius:8px;box-shadow:0 2px 6px rgba(0,0,0,0.3);
                        font-size:18px;font-weight:bold;">
                {city} 旅游探索地图
            </div>
            '''
            m.get_root().html.add_child(folium.Element(title_html))

        logger.info(f"地图构建完成: {len(valid_places)} 个地点标记")
        return m

    def _build_popup_html(self, place: PlaceInfo) -> str:
        """构建点击标记时的弹出详情卡片 HTML"""
        style = CATEGORY_STYLE.get(place.category, CATEGORY_STYLE[Category.FOOD])

        # 图片部分
        img_html = ""
        if place.image_url:
            img_html = f'''
            <div style="margin-bottom:8px;">
                <img src="{place.image_url}" 
                     style="width:100%;max-height:180px;object-fit:cover;border-radius:6px;"
                     onerror="this.style.display='none'"/>
            </div>
            '''

        # 评分
        rating_html = ""
        if place.rating:
            stars = "★" * int(place.rating) + "☆" * (5 - int(place.rating))
            rating_html = f'<div style="color:#ff9800;font-size:14px;">{stars} {place.rating}</div>'

        # 标签
        tags_html = ""
        if place.tags:
            tags = " ".join(
                f'<span style="background:#f0f0f0;padding:2px 8px;border-radius:10px;'
                f'font-size:11px;margin-right:4px;">{t}</span>'
                for t in place.tags[:5]
            )
            tags_html = f'<div style="margin:6px 0;">{tags}</div>'

        # 价格
        price_html = ""
        if place.price_range:
            price_html = f'<div style="color:#e53935;font-size:13px;">💰 {place.price_range}</div>'

        # 来源链接
        source_html = ""
        if place.source_url:
            platform_name = place.source_platform or "来源"
            source_html = f'''
            <div style="margin-top:8px;">
                <a href="{place.source_url}" target="_blank" 
                   style="color:#1976d2;text-decoration:none;font-size:13px;">
                   🔗 查看{platform_name}原文 →
                </a>
            </div>
            '''

        html = f'''
        <div style="font-family:'Microsoft YaHei',sans-serif;min-width:250px;">
            {img_html}
            <div style="font-size:16px;font-weight:bold;margin-bottom:4px;">
                {place.name}
                <span style="background:{style['color']};color:white;padding:1px 8px;
                       border-radius:10px;font-size:11px;margin-left:6px;">
                    {style['label']}
                </span>
            </div>
            {rating_html}
            <div style="color:#666;font-size:13px;margin:4px 0;">📍 {place.address or '地址未知'}</div>
            <div style="font-size:13px;margin:6px 0;line-height:1.5;">{place.description}</div>
            {tags_html}
            {price_html}
            {source_html}
        </div>
        '''
        return html

    def save_map(self, m: folium.Map, city: str = "travel") -> str:
        """保存地图到 HTML 文件"""
        os.makedirs(self.config.DATA_DIR, exist_ok=True)
        file_path = os.path.join(self.config.DATA_DIR, f"{city}_map.html")
        m.save(file_path)
        logger.info(f"地图已保存: {file_path}")
        return file_path