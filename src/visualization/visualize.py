import math
import os

import folium
import networkx as nx


def _imbalance_color(imbalance: float) -> str:
    if imbalance > 0:
        return 'red'
    elif imbalance < 0:
        return 'blue'
    return 'green'


def _marker_radius(capacity: int, cap_min: int, cap_max: int, min_r: int = 6, max_r: int = 18) -> int:
    if cap_max == cap_min:
        return (min_r + max_r) // 2
    ratio = (capacity - cap_min) / (cap_max - cap_min)
    return math.floor(min_r + ratio * (max_r - min_r))


def build_final_map(G, imbalances: dict, routes: list, output_path: str = 'reports/final_map.html') -> folium.Map:
    """Build an interactive map showing station imbalances and all truck routes."""
    map_paris = folium.Map(location=[48.8566, 2.3522], zoom_start=12)

    capacities = [data['capacity'] for _, data in G.nodes(data=True)]
    cap_min, cap_max = min(capacities), max(capacities)

    for node, data in G.nodes(data=True):
        imbalance = imbalances.get(node, 0)
        color = _imbalance_color(imbalance)
        radius = _marker_radius(data['capacity'], cap_min, cap_max)
        popup_html = (
            f"<b>{data['name']}</b><br>"
            f"Capacité : {data['capacity']}<br>"
            f"Vélos : {data['velos']}<br>"
            f"Bornes libres : {data['bornes']}<br>"
            f"Déséquilibre : {imbalance:+.0f}"
        )
        folium.CircleMarker(
            location=data['coords'],
            radius=radius,
            color=color,
            fill=True,
            fill_color=color,
            fill_opacity=0.7,
            popup=folium.Popup(popup_html, max_width=200),
        ).add_to(map_paris)

    route_colors = ['orange', 'purple', 'darkgreen', 'cadetblue', 'darkred',
                    'black', 'pink', 'lightred', 'beige', 'darkblue']
    for idx, path in enumerate(routes):
        color = route_colors[idx % len(route_colors)]
        edges = list(zip(path, path[1:]))
        for u, v in edges:
            coords = [G.nodes[u]['coords'], G.nodes[v]['coords']]
            folium.PolyLine(locations=coords, color=color, weight=3, opacity=0.8).add_to(map_paris)

    os.makedirs(os.path.dirname(output_path) if os.path.dirname(output_path) else '.', exist_ok=True)
    map_paris.save(output_path)
    return map_paris


def visualize_path(G, path, map_name='map_paris.html'):
    """Visualize the path on a map of Paris."""
    # Create a map centered on Paris
    map_paris = folium.Map(location=[48.8566, 2.3522], zoom_start=12)

    # Add markers for each station
    for node, data in G.nodes(data=True):
        folium.Marker(
            location=data['coords'],
            popup=f"Station: {data['name']}<br>Capacity: {data['capacity']}<br>Bikes: {data['velos']}<br>Docks: {data['bornes']}",
            icon=folium.Icon(color='blue', icon='bicycle', prefix='fa')
        ).add_to(map_paris)

    # Add lines for each edge in the path
    if path:
        edges = list(zip(path, path[1:]))
        for edge in edges:
            coords = [G.nodes[edge[0]]['coords'], G.nodes[edge[1]]['coords']]
            folium.PolyLine(locations=coords, color='red', weight=2.5, opacity=1).add_to(map_paris)

    return map_paris