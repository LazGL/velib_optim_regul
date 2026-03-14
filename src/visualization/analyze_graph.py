import networkx as nx
import matplotlib.pyplot as plt
import numpy as np
import os
import folium


def load_graph(file_path):
    """
    Load the graph from a GML file.
    
    Parameters:
        file_path (str): Path to the GML file.
    
    Returns:
        networkx.Graph: The loaded graph.
    """
    return nx.read_gml(file_path)

def create_map(G):
    """
    Create a Folium map with nodes and edges from the graph.
    
    Parameters:
        G (networkx.Graph): The graph to visualize.
    
    Returns:
        folium.Map: The generated map.
    """
    # Get the geographical center of the graph to center the map
    latitudes = [data['coords'][0] for _, data in G.nodes(data=True)]
    longitudes = [data['coords'][1] for _, data in G.nodes(data=True)]
    center_lat = sum(latitudes) / len(latitudes)
    center_lon = sum(longitudes) / len(longitudes)

    # Create a map centered on the geographical center
    m = folium.Map(location=[center_lat, center_lon], zoom_start=14)

    # Add nodes to the map
    for node, data in G.nodes(data=True):
        folium.Marker(
            location=data['coords'],
            popup=f"Station: {data['name']}\nCapacity: {data['capacity']}",
            icon=folium.Icon(color='blue', icon='info-sign')
        ).add_to(m)
    
    # Add edges to the map
    for u, v, data in G.edges(data=True):
        coords_u = G.nodes[u]['coords']
        coords_v = G.nodes[v]['coords']
        folium.PolyLine(
            locations=[coords_u, coords_v],
            weight=1,
            color='black'
        ).add_to(m)
    
    return m

def save_map(m, file_path):
    """
    Save the generated map to an HTML file.
    
    Parameters:
        m (folium.Map): The map to save.
        file_path (str): Path to the output HTML file.
    """
    m.save(file_path)


def display_graph(G):
    """Display the graph."""
    plt.figure(figsize=(12, 8))
    pos = nx.spring_layout(G, seed=42)  # Positions des nœuds
    nx.draw(G, pos, with_labels=True, node_size=700, node_color='skyblue', font_size=10, font_weight='bold')
    plt.title("Graphe des Stations Vélib")
    plt.show()

def print_node_attributes(G, node_id):
    """Print attributes of a specific node."""
    node_attributes = G.nodes[str(node_id)]
    print(f"Attributs du nœud {node_id} :", node_attributes)

def print_edge_attributes(G, node1_id, node2_id):
    """Print attributes of a specific edge."""
    edge_attributes = G.edges[(str(node1_id), str(node2_id))]
    print(f"Attributs de l'arête ({node1_id}, {node2_id}) :", edge_attributes)


def plot_imbalance_evolution(imbalance_totals: list, output_path: str = 'reports/imbalance_evolution.png') -> None:
    """Line chart of total absolute imbalance per iteration."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(range(1, len(imbalance_totals) + 1), imbalance_totals, marker='o', color='steelblue')
    ax.set_xlabel("Itération")
    ax.set_ylabel("Déséquilibre total absolu (vélos)")
    ax.set_title("Évolution du déséquilibre réseau")
    ax.grid(True, linestyle='--', alpha=0.6)
    ax.set_xticks(range(1, len(imbalance_totals) + 1))
    plt.tight_layout()
    plt.savefig(output_path, dpi=120)
    plt.close()


def plot_bikes_moved(bikes_per_iteration: list, output_path: str = 'reports/bikes_moved.png') -> None:
    """Bar chart of bikes moved per iteration."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4))
    x = range(1, len(bikes_per_iteration) + 1)
    bars = ax.bar(x, bikes_per_iteration, color='coral')
    ax.bar_label(bars, padding=2)
    ax.set_xlabel("Itération")
    ax.set_ylabel("Vélos déplacés")
    ax.set_title("Vélos déplacés par itération")
    ax.set_xticks(x)
    plt.tight_layout()
    plt.savefig(output_path, dpi=120)
    plt.close()


def plot_imbalance_distribution(imbalances_before: dict, imbalances_after: dict,
                                output_path: str = 'reports/imbalance_distribution.png') -> None:
    """Overlaid histogram of imbalance distribution before vs. after."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    values_before = list(imbalances_before.values())
    values_after = list(imbalances_after.values())
    all_values = values_before + values_after
    bins = np.linspace(min(all_values), max(all_values), 40)
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.hist(values_before, bins=bins, alpha=0.6, label='Avant', color='steelblue')
    ax.hist(values_after, bins=bins, alpha=0.6, label='Après', color='coral')
    ax.set_xlabel("Déséquilibre (vélos)")
    ax.set_ylabel("Nombre de stations")
    ax.set_title("Distribution du déséquilibre avant / après optimisation")
    ax.legend()
    plt.tight_layout()
    plt.savefig(output_path, dpi=120)
    plt.close()


def print_summary_table(run_data: list) -> None:
    """Print a plain-text summary table of all iterations."""
    col_widths = [10, 16, 16, 16, 18]
    headers = ["Itération", "Départ", "Arrivée", "Vélos déplacés", "Longueur trajet"]
    sep = "-" * (sum(col_widths) + len(col_widths) - 1)
    print("\n" + sep)
    header_row = " ".join(h.ljust(w) for h, w in zip(headers, col_widths))
    print(header_row)
    print(sep)
    for row in run_data:
        cells = [
            str(row.get('iteration', '')).ljust(col_widths[0]),
            str(row.get('start', '-')).ljust(col_widths[1]),
            str(row.get('end', '-')).ljust(col_widths[2]),
            str(row.get('bikes_moved', 0)).ljust(col_widths[3]),
            str(row.get('path_length', 0)).ljust(col_widths[4]),
        ]
        print(" ".join(cells))
    print(sep + "\n")


if __name__ == "__main__":
    input_file = 'graphs/graph.gml'
    output_file = 'graphs/graph_map.html'

    print("Loading graph...")
    G = load_graph(input_file)
    print("Graph loaded successfully.")

    print("Creating map...")
    m = create_map(G)
    print("Map created successfully.")
    print("Saving map...")
    save_map(m, output_file)
    print(f"Map saved to {output_file}")
    
    # display_graph(G)
    
    # Example usage
    print("Examples:")
    print_node_attributes(G, 32017)
    print_edge_attributes(G, 32017, 17048)