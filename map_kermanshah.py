
import os
import html
import logging
import warnings

import osmnx as ox
import geopandas as gpd
import folium

from folium.plugins import Fullscreen

# =========================================================
# 1. GENERAL SETTINGS
# =========================================================

CENTER = (34.33962, 47.03407)
RADIUS = 3000

OUTPUT_FILE = "map_kermanshah.html"

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s"
)

warnings.filterwarnings("ignore")

ox.settings.use_cache = True
ox.settings.log_console = False
ox.settings.timeout = 180

print("=" * 55)
print("KERMANSHAH INTERACTIVE MAP")
print("=" * 55)

# =========================================================
# 2. HELPER FUNCTIONS
# =========================================================


def safe_value(value):
    """Convert OSM tag values into readable strings."""

    if value is None:
        return ""

    try:
        if value != value:
            return ""
    except (TypeError, ValueError):
        pass

    if isinstance(value, list):
        return ", ".join(str(x) for x in value)

    return str(value)



def get_name(row):
    """Get Persian or English place name."""

    name = safe_value(row.get("name:fa"))

    if not name:
        name = safe_value(row.get("name"))

    if not name:
        name = "بدون نام در OpenStreetMap"

    return name


def get_highway(value):
    value = safe_value(value)

    if "," in value:
        return value.split(",")[0].strip()

    return value


def get_surface(value):
    value = safe_value(value)

    if "," in value:
        return value.split(",")[0].strip()

    return value


# =========================================================
# 3. CREATE BASE MAP
# =========================================================

print("\n[1/5] Creating interactive map...")
m = folium.Map(
    location=CENTER,
    zoom_start=14,
    tiles="https://tile.openstreetmap.de/{z}/{x}/{y}.png",
    attr='© OpenStreetMap contributors',
    control_scale=True,
    prefer_canvas=True
)

folium.Circle(
    location=CENTER,
    radius=RADIUS,
    color="#3388ff",
    weight=2,
    fill=False,
    tooltip="محدوده مطالعاتی با شعاع ۳۰۰۰ متر"
).add_to(m)

Fullscreen(
    position="topright",
    title="نمای تمام صفحه",
    title_cancel="خروج از تمام صفحه"
).add_to(m)

# =========================================================
# 4. DOWNLOAD ROAD NETWORK
# =========================================================

print("\n[2/5] Downloading road network...")

graph = None
edges = None

try:
    graph = ox.graph_from_point(
        CENTER,
        dist=RADIUS,
        network_type="all",
        simplify=True,
        retain_all=True
    )

    edges = ox.graph_to_gdfs(
        graph,
        nodes=False,
        edges=True
    )

    edges = edges.reset_index()

    edges = gpd.GeoDataFrame(
        edges,
        geometry="geometry",
        crs="EPSG:4326"
    )

    print(f"Road segments downloaded: {len(edges)}")

    nodes = ox.graph_to_gdfs(
        graph,
        nodes=True,
        edges=False
    )

    print(f"Road network nodes: {len(nodes)}")

    undirected_graph = ox.convert.to_undirected(graph)

    intersection_nodes = [
        node
        for node, degree in undirected_graph.degree()
        if degree >= 4
    ]

    print(f"Potential intersections: {len(intersection_nodes)}")

except Exception as error:
    print(f"[ERROR] Road download failed: {error}")

# =========================================================
# 5. CLASSIFY ROADS
# =========================================================

print("\n[3/5] Classifying roads...")

road_styles = {
    "main": {
        "name": "خیابان‌های اصلی",
        "color": "red",
        "weight": 5,
        "dashArray": None
    },
    "secondary": {
        "name": "خیابان‌های فرعی",
        "color": "blue",
        "weight": 3,
        "dashArray": None
    },
    "deadend": {
        "name": "بن‌بست‌های احتمالی",
        "color": "orange",
        "weight": 3,
        "dashArray": "6, 5"
    },
    "unpaved": {
        "name": "معابر خاکی",
        "color": "brown",
        "weight": 3,
        "dashArray": "2, 6"
    },
    "other": {
        "name": "سایر معابر",
        "color": "gray",
        "weight": 2,
        "dashArray": None
    }
}

if edges is not None:

    try:
        # Calculate node degrees for potential dead-end detection.

        undirected_graph = graph.to_undirected()

        node_degrees = dict(undirected_graph.degree())

        noexit_nodes = set()

        for node, data in graph.nodes(data=True):

            if safe_value(data.get("noexit")).lower() == "yes":
                noexit_nodes.add(node)

        def classify_road(row):

            highway = get_highway(row.get("highway"))
            surface = get_surface(row.get("surface"))

            u = row.get("u")
            v = row.get("v")

            # Unpaved roads have highest classification priority.

            if surface in ["unpaved", "dirt", "gravel"]:
                return "unpaved"

            # Main roads.

            if highway in ["primary", "secondary"]:
                return "main"

            # Potential dead ends.

            if (
                u in noexit_nodes
                or v in noexit_nodes
                or node_degrees.get(u, 0) == 1
                or node_degrees.get(v, 0) == 1
            ):
                return "deadend"

            # Secondary roads.

            if highway in ["residential", "tertiary"]:
                return "secondary"

            return "other"

        edges["road_class"] = edges.apply(
            classify_road,
            axis=1
        )

        for road_class, style in road_styles.items():

            subset = edges[
                edges["road_class"] == road_class
            ].copy()

            if subset.empty:
                print(f"No roads found: {style['name']}")
                continue

            layer_data = gpd.GeoDataFrame(
                {
                    "name": subset["name"].apply(safe_value)
                    if "name" in subset.columns
                    else "",
                    "highway": subset["highway"].apply(safe_value),
                    "surface": subset["surface"].apply(safe_value)
                    if "surface" in subset.columns
                    else "",
                    "geometry": subset.geometry
                },
                geometry="geometry",
                crs="EPSG:4326"
            )

            def road_style(feature, current_style=style):

                result = {
                    "color": current_style["color"],
                    "weight": current_style["weight"],
                    "opacity": 0.9
                }

                if current_style["dashArray"]:
                    result["dashArray"] = current_style["dashArray"]

                return result

            folium.GeoJson(
                layer_data.to_json(),
                name=style["name"],
                style_function=road_style,
                tooltip=folium.GeoJsonTooltip(
                    fields=["name", "highway", "surface"],
                    aliases=["نام معبر:", "نوع معبر:", "سطح:"],
                    localize=True
                )
            ).add_to(m)

            print(
                f"{style['name']}: {len(subset)} segments"
            )

    except Exception as error:
        print(f"[WARNING] Road classification error: {error}")


# =========================================================
# 6. DOWNLOAD POINTS OF INTEREST
# =========================================================

print("\n[4/5] Downloading important places...")

poi_tags = {
    "amenity": [
        "bank",
        "atm",
        "place_of_worship",
        "townhall",
        "police",
        "hospital",
        "clinic",
        "doctors",
        "dentist",
        "pharmacy",
        "school",
        "university",
        "college",
        "kindergarten",
        "healthcare",
        "fire_station"
    ],
    "healthcare": True,
    "office": "government",
    "government": True,
    "landuse": "military",
    "military": True,
    "shop": "chemist",
    "junction": "roundabout",
    
}

features = None

try:

    features = ox.features_from_point(
        CENTER,
        tags=poi_tags,
        dist=RADIUS
    )

    if features is None or features.empty:
        print("No POIs found in this area.")
    else:
        features = gpd.GeoDataFrame(
            features,
            geometry="geometry",
            crs="EPSG:4326"
        )

        print(f"Total POIs found: {len(features)}")

except Exception as error:

    print(f"[WARNING] POI download failed: {error}")

# Download public traffic signals separately

print("\nDownloading traffic signals...")

traffic_features = None

try:
    traffic_features = ox.features_from_point(
        CENTER,
        tags={"highway": "traffic_signals"},
        dist=RADIUS
    )

    traffic_layer = folium.FeatureGroup(
        name="چراغ‌های راهنمایی",
        show=True
    )

    if traffic_features is not None and not traffic_features.empty:

        for _, row in traffic_features.iterrows():

            geom = row.geometry

            if geom is None or geom.geom_type != "Point":
                continue

            name = safe_value(row.get("name"))

            if not name:
                name = "چراغ راهنمایی"

            folium.CircleMarker(
                location=[geom.y, geom.x],
                radius=5,
                color="red",
                fill=True,
                fill_color="red",
                fill_opacity=0.9,
                tooltip=name,
                popup=name
            ).add_to(traffic_layer)

        print(
            f"Traffic signals found: {len(traffic_features)}"
        )

    else:
        print("No traffic signals found.")

    traffic_layer.add_to(m)

except Exception as error:
    print(f"[WARNING] Traffic signal download failed: {error}")


# =========================================================
# DISPLAY POTENTIAL INTERSECTIONS
# =========================================================

intersection_layer = folium.FeatureGroup(
    name="تقاطع‌های احتمالی خیابان‌ها",
    show=True
)

for node_id in intersection_nodes:

    node = nodes.loc[node_id]

    geom = node.geometry

    folium.CircleMarker(
        location=[geom.y, geom.x],
        radius=4,
        color="orange",
        fill=True,
        fill_color="orange",
        fill_opacity=0.8,
        tooltip="تقاطع احتمالی خیابان‌ها",
        popup=f"شناسه گره: {node_id}"
    ).add_to(intersection_layer)

print(
    f"Potential intersections displayed: {len(intersection_nodes)}"
)

intersection_layer.add_to(m)


# =========================================================
# 7. CLASSIFY AND DISPLAY POIs
# =========================================================

poi_styles = {
    "healthcare": {
        "name": "مراکز درمانی و داروخانه‌ها",
        "icon": "plus-square",
        "color": "red"
    },
    "education": {
        "name": "مدارس و مراکز آموزشی",
        "icon": "graduation-cap",
        "color": "cadetblue"
    },
    "bank": {
        "name": "بانک‌ها و خودپردازها",
        "icon": "bank",
        "color": "green"
    },
    "mosque": {
        "name": "مساجد و مراکز مذهبی",
        "icon": "home",
        "color": "purple"
    },
    "government": {
        "name": "ادارات دولتی و شهرداری",
        "icon": "building",
        "color": "blue"
    },
    "police": {
        "name": "مراکز انتظامی",
        "icon": "shield",
        "color": "darkred"
    },
    "military": {
        "name": "مراکز و محدوده‌های نظامی",
        "icon": "flag",
        "color": "black"
    },
    "traffic_signals": {
    "name": "چراغ‌های راهنمایی",
    "icon": "traffic-light",
    "color": "red"
    },
    "roundabout": {
        "name": "میدان‌ها و میدان‌های گرد",
        "icon": "refresh",
        "color": "orange"
    }
}



def classify_poi(row):

    amenity = safe_value(row.get("amenity")).lower()
    office = safe_value(row.get("office")).lower()
    landuse = safe_value(row.get("landuse")).lower()
    junction = safe_value(row.get("junction")).lower()
    healthcare = safe_value(row.get("healthcare")).lower()
    military = safe_value(row.get("military")).lower()
    government = safe_value(row.get("government")).lower()
    shop = safe_value(row.get("shop")).lower()
    highway = safe_value(row.get("highway")).lower()

    # Healthcare
    if (
        amenity in [
            "hospital",
            "clinic",
            "doctors",
            "dentist",
            "pharmacy",
            "healthcare"
        ]
        or healthcare not in ["", "no", "none"]
        or shop == "chemist"
    ):
        return "healthcare"

    # Education
    if amenity in [
        "school",
        "university",
        "college",
        "kindergarten"
    ]:
        return "education"

    # Banking
    if amenity in ["bank", "atm"]:
        return "bank"

    # Religious places
    if amenity == "place_of_worship":
        return "mosque"

    # Police
    if amenity == "police":
        return "police"

    # Government
    if (
        amenity == "townhall"
        or office == "government"
        or government not in ["", "no", "none"]
    ):
        return "government"

    # Military
    if landuse == "military" or military not in ["", "no", "none"]:
        return "military"

    # Traffic signals
    if highway == "traffic_signals":
        return "traffic_signals"

    # Roundabouts
    if junction == "roundabout":
        return "roundabout"

    return None


if features is not None and not features.empty:

    try:

        features["poi_type"] = features.apply(
            classify_poi,
            axis=1
        )

        for poi_type, style in poi_styles.items():

            subset = features[
                features["poi_type"] == poi_type
            ]

            if subset.empty:
                print(f"No POIs found: {style['name']}")
                continue

            layer = folium.FeatureGroup(
                name=style["name"],
                show=True
            )

            for _, row in subset.iterrows():

                try:

                    geometry = row.geometry

                    if geometry is None or geometry.is_empty:
                        continue

                    point = geometry.representative_point()

                    name = get_name(row)

                    address_parts = [
                        safe_value(row.get("addr:street")),
                        safe_value(row.get("addr:housenumber")),
                        safe_value(row.get("addr:suburb")),
                        safe_value(row.get("addr:city")),
                        safe_value(row.get("addr:postcode"))
                    ]

                    address = "، ".join(
                        part for part in address_parts if part
                    )

                    if not address:
                        address = "آدرس ثبت نشده است"

                    popup_content = f"""
                    <div style="width:240px;direction:rtl;text-align:right">
                        <h4>{html.escape(name)}</h4>
                        <p>{html.escape(style['name'])}</p>
                        <p>{html.escape(address)}</p>
                    </div>
                    """

                    folium.Marker(
                        location=[point.y, point.x],
                        tooltip=name,
                        popup=folium.Popup(
                            popup_content,
                            max_width=300
                        ),
                        icon=folium.Icon(
                            color=style["color"],
                            icon=style["icon"],
                            prefix="fa"
                        )
                    ).add_to(layer)

                except Exception as error:
                    logging.warning(
                        f"POI skipped: {error}"
                    )

            layer.add_to(m)

            print(
                f"{style['name']}: {len(subset)} objects"
            )

    except Exception as error:
        print(f"[WARNING] POI classification error: {error}")


# =========================================================
# 8. LAYER CONTROL
# =========================================================

print("\n[5/5] Finalizing map...")

folium.LayerControl(
    position="topright",
    collapsed=False
).add_to(m)

# =========================================================
# 9. SAVE HTML MAP
# =========================================================

try:

    m.save(OUTPUT_FILE)

    print("\n" + "=" * 55)
    print("MAP CREATED SUCCESSFULLY!")
    print("=" * 55)

    print(f"Output file: {os.path.abspath(OUTPUT_FILE)}")

    if edges is not None:
        print(f"Road segments: {len(edges)}")

    if features is not None:
        print(f"POI objects: {len(features)}")

    print("\nOpen the HTML file to view your map.")

except Exception as error:

    print(f"[FATAL ERROR] Could not save map: {error}")
