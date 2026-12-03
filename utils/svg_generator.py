# utils/svg_generator.py

import json
import os
from pathlib import Path
from typing import Optional
import networkx as nx
import matplotlib
matplotlib.use("Agg")  # Non-interactive backend — no display needed
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches


# ── Visual constants ──────────────────────────────────────────────
NODE_COLOURS = {
    "HIGH":       "#2ecc71",   # Green
    "MEDIUM":     "#f39c12",   # Amber
    "LOW":        "#e74c3c",   # Red
    "REFERENCED": "#95a5a6",   # Grey — prior KB artifact
    "NEW":        "#3498db",   # Blue — generated this run
}

NODE_SHAPES = {
    "brd":          "s",   # Square
    "story":        "o",   # Circle
    "plan":         "o",   # Circle
    "code":         "D",   # Diamond
    "test":         "D",   # Diamond
    "release":      "^",   # Triangle
    "dependency":   "h",   # Hexagon (approximated)
    "default":      "o",   # Circle fallback
}

EDGE_STYLES = {
    "direct": {"style": "solid",  "width": 2.0, "alpha": 0.8},
    "weak":   {"style": "dashed", "width": 1.0, "alpha": 0.5},
}


def generate_context_graph_svg(
    graph_json_path: str,
    output_path: str,
    snapshot_name: str,
    highlight_nodes: Optional[list] = None,
    title: str = "",
):
    """
    Generate a context graph SVG from the knowledge_graph.json.

    Args:
        graph_json_path: Path to knowledge_graph.json
        output_path:     Where to save the SVG file
        snapshot_name:   Label shown in SVG footer (e.g. "Pre-BRD")
        highlight_nodes: List of node IDs to highlight as "NEW this run"
        title:           Title shown at top of SVG
    """
    # Load graph data
    with open(graph_json_path, "r", encoding="utf-8") as f:
        graph_data = json.load(f)

    if not graph_data["nodes"]:
        _generate_empty_graph_svg(output_path, snapshot_name, title)
        return

    # Build NetworkX directed graph
    G = nx.DiGraph()
    node_colours = []
    node_sizes = []
    labels = {}

    for node_id, node in graph_data["nodes"].items():
        G.add_node(node_id)

        # Determine colour
        if highlight_nodes and node_id in highlight_nodes:
            colour = NODE_COLOURS["NEW"]
        else:
            colour = NODE_COLOURS.get(node.get("confidence", "MEDIUM"), NODE_COLOURS["MEDIUM"])

        node_colours.append(colour)
        node_sizes.append(2000)

        # Short label for display
        feature = node.get("feature", node_id)
        epic = node.get("epic", "")
        labels[node_id] = f"{epic}\n{feature}" if epic else feature

    # Add edges
    edge_styles = []
    for edge in graph_data["edges"]:
        if edge["from"] in G.nodes and edge["to"] in G.nodes:
            G.add_edge(edge["from"], edge["to"], relationship=edge.get("relationship", ""))
            strength = edge.get("strength", "direct")
            edge_styles.append(EDGE_STYLES.get(strength, EDGE_STYLES["direct"]))

    # Layout
    if len(G.nodes) == 1:
        pos = {list(G.nodes)[0]: (0, 0)}
    else:
        try:
            pos = nx.spring_layout(G, seed=42, k=2.0)
        except Exception:
            pos = nx.circular_layout(G)

    # Draw
    fig, ax = plt.subplots(figsize=(14, 9))
    ax.set_facecolor("#1a1a2e")
    fig.patch.set_facecolor("#1a1a2e")

    # Draw nodes
    nx.draw_networkx_nodes(
        G, pos, ax=ax,
        node_color=node_colours,
        node_size=node_sizes,
        alpha=0.9,
    )

    # Draw edges — split by style
    direct_edges = [
        (u, v) for i, (u, v) in enumerate(G.edges())
        if i < len(edge_styles) and edge_styles[i]["style"] == "solid"
    ]
    weak_edges = [
        (u, v) for i, (u, v) in enumerate(G.edges())
        if i < len(edge_styles) and edge_styles[i]["style"] == "dashed"
    ]

    if direct_edges:
        nx.draw_networkx_edges(
            G, pos, edgelist=direct_edges, ax=ax,
            edge_color="#ecf0f1", width=2.0, alpha=0.8,
            arrows=True, arrowsize=20,
            connectionstyle="arc3,rad=0.1",
        )
    if weak_edges:
        nx.draw_networkx_edges(
            G, pos, edgelist=weak_edges, ax=ax,
            edge_color="#7f8c8d", width=1.0, alpha=0.5,
            style="dashed", arrows=True, arrowsize=15,
            connectionstyle="arc3,rad=0.1",
        )

    # Draw labels
    nx.draw_networkx_labels(
        G, pos, labels, ax=ax,
        font_size=8, font_color="white", font_weight="bold",
    )

    # Draw edge labels
    edge_labels = {
        (e["from"], e["to"]): e.get("relationship", "")
        for e in graph_data["edges"]
        if e["from"] in G.nodes and e["to"] in G.nodes
    }
    if edge_labels:
        nx.draw_networkx_edge_labels(
            G, pos, edge_labels, ax=ax,
            font_size=6, font_color="#bdc3c7",
        )

    # Title
    display_title = title or f"SDLC Agent — Context Graph ({snapshot_name})"
    ax.set_title(display_title, color="white", fontsize=13, fontweight="bold", pad=15)

    # Legend
    legend_elements = [
        mpatches.Patch(color=NODE_COLOURS["NEW"],       label="Generated this run"),
        mpatches.Patch(color=NODE_COLOURS["HIGH"],      label="HIGH confidence"),
        mpatches.Patch(color=NODE_COLOURS["MEDIUM"],    label="MEDIUM confidence"),
        mpatches.Patch(color=NODE_COLOURS["REFERENCED"],label="Prior KB artifact"),
        plt.Line2D([0], [0], color="#ecf0f1", linewidth=2, label="Direct relationship"),
        plt.Line2D([0], [0], color="#7f8c8d", linewidth=1, linestyle="--", label="Weak relationship"),
    ]
    ax.legend(
        handles=legend_elements,
        loc="lower left",
        facecolor="#2c3e50",
        edgecolor="#7f8c8d",
        labelcolor="white",
        fontsize=8,
    )

    # Footer
    from datetime import datetime
    footer = f"Snapshot: {snapshot_name}  |  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  SDLC Agent v1.0"
    fig.text(0.5, 0.01, footer, ha="center", color="#7f8c8d", fontsize=7)

    ax.axis("off")
    plt.tight_layout()

    # Save as SVG
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output_path, format="svg", bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def _generate_empty_graph_svg(output_path: str, snapshot_name: str, title: str):
    """Generate a placeholder SVG when no graph data exists yet (greenfield run)."""
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.set_facecolor("#1a1a2e")
    fig.patch.set_facecolor("#1a1a2e")
    ax.text(
        0.5, 0.5,
        "No prior KB artifacts found.\nThis is a greenfield run.",
        ha="center", va="center",
        color="white", fontsize=14,
        transform=ax.transAxes,
    )
    ax.set_title(title or f"Context Graph — {snapshot_name}", color="white", fontsize=12)
    ax.axis("off")
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(output_path, format="svg", bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
