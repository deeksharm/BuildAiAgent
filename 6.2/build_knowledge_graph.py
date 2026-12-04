import os
import json
import pandas as pd
from dotenv import load_dotenv
from gremlin_python.driver import client, serializer

load_dotenv()

ONELAKE_DIR = os.getenv("ONELAKE_GRAPH_DIR", "onelake_graph_tables")
DOCS_PATH = os.getenv("DOCS_PATH", "shopping_incident_reports.json")

COSMOS_ENDPOINT = os.getenv("COSMOS_GREMLIN_ENDPOINT")
COSMOS_PORT = int(os.getenv("COSMOS_GREMLIN_PORT", "443"))
COSMOS_DB = os.getenv("COSMOS_GREMLIN_DATABASE", "ShoppingGraphDB")
COSMOS_GRAPH = os.getenv("COSMOS_GREMLIN_GRAPH", "SupplyChainGraph")
COSMOS_KEY = os.getenv("COSMOS_GREMLIN_KEY")


def export_onelake_graph_tables():
    """
    Defines the supply chain ontology and exports it as OneLake-compatible
    Vertex & Edge Parquet tables.

    Ontology:
        Product  --SOLD_BY-->      Seller
        Seller   --SHIPS_FROM-->   Warehouse
        Product  --COVERED_BY-->   Policy
        Product  --BUNDLED_WITH--> Product   (the hidden multi-hop link!)
    """
    os.makedirs(ONELAKE_DIR, exist_ok=True)

    # --- 10 Vertices across 4 entity types ---
    vertices = [
        {"id": "Laptop-Pro-15",           "label": "Product",   "pk": "electronics", "category": "Laptops",      "doc_ref": "DOC-1"},
        {"id": "Wireless-Headphones",      "label": "Product",   "pk": "electronics", "category": "Audio",        "doc_ref": "DOC-2"},
        {"id": "Smart-Watch-X",            "label": "Product",   "pk": "electronics", "category": "Wearables",    "doc_ref": "DOC-3"},
        {"id": "TechWorld Store",          "label": "Seller",    "pk": "electronics", "category": "Top-Seller",   "doc_ref": "DOC-1"},
        {"id": "GadgetHub",                "label": "Seller",    "pk": "electronics", "category": "Top-Seller",   "doc_ref": "DOC-2"},
        {"id": "SoundMax Electronics",     "label": "Seller",    "pk": "electronics", "category": "New-Seller",   "doc_ref": "DOC-3"},
        {"id": "Mumbai-Central-WH",        "label": "Warehouse", "pk": "electronics", "category": "Mega-Hub",     "doc_ref": "DOC-2"},
        {"id": "Consumer-Protection-Act",  "label": "Policy",    "pk": "electronics", "category": "Government",   "doc_ref": "DOC-4"},
        {"id": "E-Commerce-Rules-2020",    "label": "Policy",    "pk": "electronics", "category": "Government",   "doc_ref": "DOC-2"},
        {"id": "Return-Policy-30Day",      "label": "Policy",    "pk": "electronics", "category": "Platform",     "doc_ref": "DOC-3"},
    ]

    # --- 9 Directed Edges ---
    edges = [
        {"src": "Laptop-Pro-15",       "edge": "SOLD_BY",       "dst": "TechWorld Store",         "note": "Primary seller for laptops"},
        {"src": "Wireless-Headphones",  "edge": "SOLD_BY",       "dst": "GadgetHub",               "note": "Exclusive audio seller"},
        {"src": "Smart-Watch-X",        "edge": "SOLD_BY",       "dst": "SoundMax Electronics",    "note": "Wearables specialist"},
        {"src": "TechWorld Store",      "edge": "SHIPS_FROM",    "dst": "Mumbai-Central-WH",       "note": "Main dispatch warehouse"},
        {"src": "GadgetHub",            "edge": "SHIPS_FROM",    "dst": "Mumbai-Central-WH",       "note": "Shared mega-hub"},
        {"src": "Laptop-Pro-15",        "edge": "COVERED_BY",    "dst": "Consumer-Protection-Act",  "note": "High-value electronics rule"},
        {"src": "Wireless-Headphones",  "edge": "COVERED_BY",    "dst": "E-Commerce-Rules-2020",    "note": "Refund processing rule"},
        {"src": "Smart-Watch-X",        "edge": "COVERED_BY",    "dst": "Return-Policy-30Day",      "note": "30-day return window"},
        {"src": "Smart-Watch-X",        "edge": "BUNDLED_WITH",  "dst": "Laptop-Pro-15",            "note": "Combo offer - must ship together"},
    ]

    v_df = pd.DataFrame(vertices)
    e_df = pd.DataFrame(edges)
    v_df.to_parquet(os.path.join(ONELAKE_DIR, "vertices.parquet"), index=False)
    e_df.to_parquet(os.path.join(ONELAKE_DIR, "edges.parquet"), index=False)
    print(f"[OK] Exported OneLake-pattern Parquet tables: {len(v_df)} vertices, {len(e_df)} edges in '{ONELAKE_DIR}/'.")
    return vertices, edges


def load_into_cosmos_gremlin(vertices: list[dict], edges: list[dict]):
    """Connects to Cosmos DB Gremlin and loads the supply chain graph."""
    if not COSMOS_ENDPOINT or "<your-cosmos" in COSMOS_ENDPOINT:
        raise ValueError("Please populate COSMOS_GREMLIN_ENDPOINT and COSMOS_GREMLIN_KEY in .env first.")

    gremlin_client = client.Client(
        url=f"wss://{COSMOS_ENDPOINT}:{COSMOS_PORT}/",
        traversal_source="g",
        username=f"/dbs/{COSMOS_DB}/colls/{COSMOS_GRAPH}",
        password=COSMOS_KEY,
        message_serializer=serializer.GraphSONSerializersV2d0(),
    )

    try:
        # Clear existing graph for a clean lab run
        gremlin_client.submit("g.V().drop()").all().result()

        for v in vertices:
            query = (
                f"g.addV('{v['label']}')"
                f".property('id', '{v['id']}')"
                f".property('pk', '{v['pk']}')"
                f".property('category', '{v['category']}')"
                f".property('doc_ref', '{v['doc_ref']}')"
            )
            gremlin_client.submit(query).all().result()

        for e in edges:
            query = (
                f"g.V('{e['src']}').addE('{e['edge']}')"
                f".to(g.V('{e['dst']}'))"
                f".property('note', '{e['note']}')"
            )
            gremlin_client.submit(query).all().result()

        v_count = gremlin_client.submit("g.V().count()").all().result()[0]
        e_count = gremlin_client.submit("g.E().count()").all().result()[0]
        print(f"[OK] Cosmos DB Gremlin Graph '{COSMOS_GRAPH}' populated: {v_count} Vertices, {e_count} Edges.")
    finally:
        gremlin_client.close()


if __name__ == "__main__":
    verts, edgs = export_onelake_graph_tables()
    load_into_cosmos_gremlin(verts, edgs)
