import os
import json
import chromadb
from dotenv import load_dotenv
from openai import OpenAI
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from gremlin_python.driver import client, serializer

load_dotenv()

ENDPOINT = os.getenv("AZURE_AI_FOUNDRY_ENDPOINT")
CHAT_MODEL = os.getenv("CHAT_MODEL_DEPLOYMENT", "gpt-5.4-mini")
EMBED_MODEL = os.getenv("EMBEDDING_MODEL_DEPLOYMENT", "text-embedding-3-small")
CHROMA_PATH = os.getenv("CHROMA_DB_PATH", "chroma_vector_db")

COSMOS_ENDPOINT = os.getenv("COSMOS_GREMLIN_ENDPOINT")
COSMOS_PORT = int(os.getenv("COSMOS_GREMLIN_PORT", "443"))
COSMOS_DB = os.getenv("COSMOS_GREMLIN_DATABASE", "ShoppingGraphDB")
COSMOS_GRAPH = os.getenv("COSMOS_GREMLIN_GRAPH", "SupplyChainGraph")
COSMOS_KEY = os.getenv("COSMOS_GREMLIN_KEY")

token_provider = get_bearer_token_provider(
    DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
)

llm_client = OpenAI(base_url=ENDPOINT, api_key=token_provider)


def extract_seed_entities(question: str) -> list[str]:
    """Uses the LLM to map query terms onto known graph node IDs."""
    known_nodes = [
        "Laptop-Pro-15", "Wireless-Headphones", "Smart-Watch-X",
        "TechWorld Store", "GadgetHub", "SoundMax Electronics",
        "Mumbai-Central-WH",
        "Consumer-Protection-Act", "E-Commerce-Rules-2020", "Return-Policy-30Day"
    ]
    prompt = (
        f"Known Graph Nodes: {known_nodes}\n"
        f"User Question: {question}\n"
        "Return ONLY a JSON array of matching node names from the Known Graph Nodes list."
    )
    resp = llm_client.chat.completions.create(
        model=CHAT_MODEL,
        temperature=0.0,
        messages=[{"role": "user", "content": prompt}]
    )
    raw = resp.choices[0].message.content.strip()
    raw = raw.replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(raw)
    except Exception:
        return ["Mumbai-Central-WH"]


def query_cosmos_gremlin_multihop(seed_entities: list[str]) -> list[str]:
    """Runs multi-hop Gremlin traversals to discover supply chain connections."""
    gremlin_client = client.Client(
        url=f"wss://{COSMOS_ENDPOINT}:{COSMOS_PORT}/",
        traversal_source="g",
        username=f"/dbs/{COSMOS_DB}/colls/{COSMOS_GRAPH}",
        password=COSMOS_KEY,
        message_serializer=serializer.GraphSONSerializersV2d0(),
    )
    graph_paths = []
    try:
        for entity in seed_entities:
            # 1-hop: who connects directly to this entity?
            q_in = (
                f"g.V('{entity}').inE().as('e1').outV().as('v1')"
                f".select('v1', 'e1').by('id').by(label)"
            )
            hop1 = gremlin_client.submit(q_in).all().result()
            for item in hop1:
                graph_paths.append(f"({item['v1']}) -[{item['e1']}]-> ({entity})")

            # 2-hop: who connects to those connected entities?
            q_2hop = (
                f"g.V('{entity}').inE().as('e1').outV().as('v1')"
                f".inE().as('e2').outV().as('v2')"
                f".select('v2', 'e2', 'v1', 'e1').by('id').by(label).by('id').by(label)"
            )
            hop2 = gremlin_client.submit(q_2hop).all().result()
            for item in hop2:
                graph_paths.append(
                    f"({item['v2']}) -[{item['e2']}]-> ({item['v1']}) -[{item['e1']}]-> ({entity})"
                )

            # Outbound: policies and bundle links from discovered nodes
            q_out = (
                f"g.V('{entity}').in().in().outE().as('pol_e').inV().as('pol_v')"
                f".select('pol_e', 'pol_v').by(label).by('id')"
            )
            policy_hops = gremlin_client.submit(q_out).all().result()
            for item in policy_hops:
                graph_paths.append(f"[Downstream Impact] -[{item['pol_e']}]-> ({item['pol_v']})")
    finally:
        gremlin_client.close()

    # Deduplicate while preserving order
    return list(dict.fromkeys(graph_paths))


def retrieve_vector_context(question: str, top_k: int = 2) -> list[str]:
    """Retrieves top-k document chunks from ChromaDB by semantic similarity."""
    chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
    collection = chroma_client.get_collection(name="shopping_incidents")
    emb = llm_client.embeddings.create(model=EMBED_MODEL, input=question).data[0].embedding
    res = collection.query(query_embeddings=[emb], n_results=top_k)
    return [f"[{cid}] {txt}" for cid, txt in zip(res["ids"][0], res["documents"][0])]


def run_hybrid_graph_rag(question: str):
    """Runs the full 4-stage Hybrid Graph RAG pipeline."""
    print("=" * 72)
    print(f"HYBRID GRAPH RAG PIPELINE | Model: {CHAT_MODEL}")
    print("=" * 72)
    print(f"Question: {question}\n")

    # Stage 1: Entity Linking
    seeds = extract_seed_entities(question)
    print(f"[Stage 1 - Entity Linking] Seed Nodes: {seeds}")

    # Stage 2: Multi-Hop Graph Traversal (Cosmos DB Gremlin)
    paths = query_cosmos_gremlin_multihop(seeds)
    print("\n[Stage 2 - Multi-Hop Graph Traversal (Cosmos DB Gremlin)]:")
    for p in paths:
        print(f"  * {p}")

    # Stage 3: Semantic Vector Retrieval (ChromaDB)
    vec_docs = retrieve_vector_context(question, top_k=2)
    print("\n[Stage 3 - Vector Semantic Retrieval (ChromaDB)]:")
    for d in vec_docs:
        print(f"  * {d[:115]}...")

    # Stage 4: Hybrid Context Fusion & Grounded Answer
    hybrid_prompt = f"""You are a Supply Chain Analyst for an e-commerce platform.
Answer the user's question by combining BOTH the structured Knowledge Graph paths
and the unstructured document evidence below.
Explicitly trace every hop (Product -> Seller -> Warehouse -> Policy).

=== KNOWLEDGE GRAPH MULTI-HOP PATHS ===
{chr(10).join(paths)}

=== DOCUMENT EXCERPTS ===
{chr(10).join(vec_docs)}

User Question: {question}
"""
    resp = llm_client.chat.completions.create(
        model=CHAT_MODEL,
        temperature=0.0,
        messages=[{"role": "user", "content": hybrid_prompt}]
    )
    print("\n[Stage 4 - Hybrid Graph RAG Answer]:")
    print(resp.choices[0].message.content)


if __name__ == "__main__":
    query = (
        "Which products and policies are affected if Mumbai-Central-WH floods, "
        "and how is Smart-Watch-X connected to this disruption?"
    )
    run_hybrid_graph_rag(query)
