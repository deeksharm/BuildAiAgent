"""
Hybrid Vector + Graph RAG Agent
================================
An interactive agent that uses Azure OpenAI function calling to query
Azure AI Search (vector) and Azure Cosmos DB Gremlin (graph) — the same
stores built in the lab.

Prerequisites
-------------
1. Run hybrid_rag_compare.py first so the index has data and the graph
   has vertices/edges.
2. .env must contain all keys (AI Search, Cosmos Gremlin, Azure OpenAI)
   plus AZURE_OPENAI_CHAT_DEPLOYMENT for the GPT model.

Usage
-----
    python hybrid_rag_agent.py
"""

import os
import json
import asyncio
from dotenv import load_dotenv
from openai import AzureOpenAI
from gremlin_python.driver import client as gremlin_client, serializer

# ──────────────────────────────────────────────
# 1. Configuration
# ──────────────────────────────────────────────
load_dotenv()

# Azure AI Search
SEARCH_ENDPOINT = os.environ["AZURE_SEARCH_ENDPOINT"]
SEARCH_KEY = os.environ["AZURE_SEARCH_KEY"]
SEARCH_INDEX = os.environ["AZURE_SEARCH_INDEX"]

# Azure OpenAI
AOAI_ENDPOINT = os.environ["AZURE_OPENAI_ENDPOINT"]
AOAI_KEY = os.environ["AZURE_OPENAI_KEY"]
EMBEDDING_DEPLOYMENT = os.environ["AZURE_OPENAI_EMBEDDING_DEPLOYMENT"]
CHAT_DEPLOYMENT = os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT", "gpt-4o")

# Cosmos DB Gremlin
COSMOS_ENDPOINT = os.environ["COSMOS_GREMLIN_ENDPOINT"]
COSMOS_KEY = os.environ["COSMOS_GREMLIN_KEY"]
COSMOS_DB = os.environ["COSMOS_GREMLIN_DB"]
COSMOS_GRAPH = os.environ["COSMOS_GREMLIN_GRAPH"]

# ──────────────────────────────────────────────
# 2. Client Initialisation
# ──────────────────────────────────────────────
aoai_client = AzureOpenAI(
    azure_endpoint=AOAI_ENDPOINT,
    api_key=AOAI_KEY,
    api_version="2024-10-21",
)


def _get_gremlin_client():
    """Create a fresh Gremlin client (they are not long-lived)."""
    return gremlin_client.Client(
        url=COSMOS_ENDPOINT,
        traversal_source="g",
        username=f"/dbs/{COSMOS_DB}/colls/{COSMOS_GRAPH}",
        password=COSMOS_KEY,
        message_serializer=serializer.GraphSONSerializersV2d0(),
    )


# ──────────────────────────────────────────────
# 3. Helper — embed a query
# ──────────────────────────────────────────────
def _embed(text: str) -> list[float]:
    """Return the embedding vector for *text*."""
    resp = aoai_client.embeddings.create(
        input=[text],
        model=EMBEDDING_DEPLOYMENT,
    )
    return resp.data[0].embedding


# ──────────────────────────────────────────────
# 4. Tool implementations
# ──────────────────────────────────────────────

# --- 4a. Vector Search -------------------------------------------
def vector_search(query: str, top_k: int = 3) -> list[dict]:
    """
    Semantic vector search over Azure AI Search.
    Returns the top-k matching chunks with id, content,
    linked_node_ids, and relevance score.
    """
    import requests

    vector = _embed(query)

    body = {
        "count": True,
        "select": "id, content, linked_node_ids",
        "vectorQueries": [
            {
                "kind": "vector",
                "vector": vector,
                "fields": "content_vector",
                "k": top_k,
                "exhaustive": True,
            }
        ],
    }

    url = f"{SEARCH_ENDPOINT}/indexes/{SEARCH_INDEX}/docs/search?api-version=2024-07-01"
    headers = {
        "Content-Type": "application/json",
        "api-key": SEARCH_KEY,
    }

    resp = requests.post(url, headers=headers, json=body, timeout=30)
    resp.raise_for_status()
    results = resp.json().get("value", [])

    return [
        {
            "id": r["id"],
            "content": r["content"],
            "linked_node_ids": r.get("linked_node_ids", []),
            "score": r.get("@search.score", 0),
        }
        for r in results
    ]


# --- 4b. Graph Traversal ----------------------------------------
def graph_traverse(start_node: str, end_node: str = None, max_depth: int = 6) -> dict:
    """
    Multi-hop traversal on Cosmos DB Gremlin.

    • If *end_node* is provided  → find the shortest path between start
      and end using repeat(both().simplePath()).
    • If *end_node* is omitted   → return all immediate neighbours
      (1-hop) of start_node.

    Returns a dict with the path (list of vertex ids) and the raw
    Gremlin result.
    """
    gc = _get_gremlin_client()
    try:
        if end_node:
            query = (
                f"g.V('{start_node}')"
                f".repeat(both().simplePath())"
                f".until(hasId('{end_node}').or().loops().is({max_depth}))"
                f".hasId('{end_node}')"
                f".path()"
                f".limit(1)"
            )
        else:
            query = (
                f"g.V('{start_node}')"
                f".bothE().as('e').otherV().as('v')"
                f".select('e','v').by(valueMap(true))"
            )

        callback = gc.submitAsync(query)
        results = callback.result().all().result()

        if end_node:
            # Parse path result
            path_vertices = []
            if results:
                for item in results[0]:
                    if isinstance(item, dict):
                        vid = item.get("id", str(item))
                    else:
                        vid = str(item)
                    path_vertices.append(vid)
            return {
                "query": query,
                "path": path_vertices,
                "hop_count": max(len(path_vertices) - 1, 0),
                "raw": str(results),
            }
        else:
            neighbours = []
            for r in results:
                neighbours.append(str(r))
            return {
                "query": query,
                "start_node": start_node,
                "neighbours": neighbours,
            }
    finally:
        gc.close()


# --- 4c. Hybrid Lookup -------------------------------------------
def hybrid_lookup(query: str, top_k: int = 4) -> dict:
    """
    Hybrid retrieval: vector search → extract graph node ids →
    graph traversal between discovered nodes → enrich with text.

    1. Run vector search to find relevant chunks.
    2. Collect all linked_node_ids from those chunks.
    3. If two or more distinct nodes are found, traverse between
       the first and last to get the full path.
    4. For each node on the path, pull back the matching text
       chunks from the vector results.
    """
    # Step 1 — vector search
    vector_results = vector_search(query, top_k=top_k)

    # Step 2 — collect node ids
    all_node_ids = []
    node_to_chunks = {}
    for vr in vector_results:
        for nid in vr.get("linked_node_ids", []):
            if nid not in all_node_ids:
                all_node_ids.append(nid)
            node_to_chunks.setdefault(nid, []).append(vr["content"])

    # Step 3 — graph traversal (if we have at least 2 nodes)
    graph_path = {}
    if len(all_node_ids) >= 2:
        graph_path = graph_traverse(
            start_node=all_node_ids[0],
            end_node=all_node_ids[-1],
        )

    # Step 4 — enrich path nodes with text
    enriched_path = []
    path_nodes = graph_path.get("path", [])
    for node in path_nodes:
        enriched_path.append({
            "node": node,
            "text_chunks": node_to_chunks.get(node, ["(no text — intermediate hop)"]),
        })

    return {
        "vector_results": vector_results,
        "discovered_nodes": all_node_ids,
        "graph_path": graph_path,
        "enriched_path": enriched_path,
    }


# --- 4d. List Graph Nodes ----------------------------------------
def list_graph_nodes() -> list[dict]:
    """
    Return every vertex in the graph with its id, label,
    and properties. Useful for discovery.
    """
    gc = _get_gremlin_client()
    try:
        query = "g.V().valueMap(true)"
        callback = gc.submitAsync(query)
        results = callback.result().all().result()
        nodes = []
        for r in results:
            nodes.append({
                "id": r.get("id", ""),
                "label": r.get("label", ""),
                "properties": {
                    k: v for k, v in r.items()
                    if k not in ("id", "label")
                },
            })
        return nodes
    finally:
        gc.close()


# ──────────────────────────────────────────────
# 5. Tool definitions for function calling
# ──────────────────────────────────────────────
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "vector_search",
            "description": (
                "Semantic similarity search over text chunks stored in "
                "Azure AI Search. Best for natural-language questions where "
                "the answer lives in one or two chunks (e.g., 'What does "
                "CheckoutAPI call?' or 'Tell me about incident INC-404'). "
                "Returns the top-k most relevant chunks with their text, "
                "linked graph node ids, and relevance score."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural-language search query.",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Number of results to return (default 3).",
                        "default": 3,
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "graph_traverse",
            "description": (
                "Multi-hop traversal on the Cosmos DB Gremlin graph. "
                "Use when the question requires tracing a path between "
                "two entities — e.g., 'How does INC-404 impact CheckoutAPI?' "
                "or 'What is the dependency chain from CheckoutAPI to "
                "ApexStorage?'. Provide start_node and end_node as vertex "
                "ids like 'svc:CheckoutAPI' or 'inc:INC-404'. If only "
                "start_node is given, returns immediate neighbours."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "start_node": {
                        "type": "string",
                        "description": (
                            "Vertex id to start from, e.g. 'svc:CheckoutAPI'."
                        ),
                    },
                    "end_node": {
                        "type": "string",
                        "description": (
                            "Vertex id to reach (optional). If omitted, "
                            "returns 1-hop neighbours."
                        ),
                    },
                    "max_depth": {
                        "type": "integer",
                        "description": "Maximum traversal depth (default 6).",
                        "default": 6,
                    },
                },
                "required": ["start_node"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "hybrid_lookup",
            "description": (
                "Combined vector + graph retrieval. Use for complex "
                "questions that need BOTH semantic text matching AND "
                "multi-hop reasoning — e.g., 'Explain the full blast "
                "radius of INC-404 on CheckoutAPI' or 'What is the "
                "root cause chain and failover plan?'. Runs vector search "
                "first, discovers graph nodes, traverses between them, "
                "and enriches each hop with its source text."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural-language query.",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Number of vector results to seed from (default 4).",
                        "default": 4,
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_graph_nodes",
            "description": (
                "List all vertices in the Cosmos DB graph. Use when the "
                "user wants to explore the topology or asks 'What nodes "
                "exist?' or 'Show me the service map'."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
]

# Map tool names to callables
TOOL_MAP = {
    "vector_search": vector_search,
    "graph_traverse": graph_traverse,
    "hybrid_lookup": hybrid_lookup,
    "list_graph_nodes": list_graph_nodes,
}

# ──────────────────────────────────────────────
# 6. Agent loop
# ──────────────────────────────────────────────
SYSTEM_PROMPT = """\
You are a Hybrid RAG Agent for an IT service-topology lab.

You have four tools:
1. **vector_search** — semantic search over text chunks in Azure AI Search.
2. **graph_traverse** — multi-hop path traversal on Azure Cosmos DB Gremlin.
3. **hybrid_lookup** — combined vector + graph retrieval.
4. **list_graph_nodes** — list all vertices in the graph.

Decision guide:
- Simple factual question about one entity → vector_search
- Path / dependency / impact / root-cause between two entities → graph_traverse
- Complex question needing both text detail AND multi-hop reasoning → hybrid_lookup
- Discovery / "what's in the graph?" → list_graph_nodes

When answering:
- Always state WHICH tool you used and WHY — this is a teaching lab.
- Show the retrieval path or results clearly.
- If graph_traverse returns a path, explain each hop in plain language.
- If vector_search misses intermediate hops, point that out as a learning moment.
- Keep answers concise but informative.

The dataset models a service topology:
  CheckoutAPI → LedgerService → ShardDB-01 → NVMe-Pool-A → ApexStorage ← INC-404
  LedgerService → ReadReplica-EU (failover)
"""


def run_agent():
    """Interactive terminal agent loop."""
    print("=" * 60)
    print("  Hybrid Vector + Graph RAG Agent")
    print("  Type 'quit' or 'exit' to stop.")
    print("=" * 60)
    print()

    # Conversation history
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in ("quit", "exit", "q"):
            print("Goodbye!")
            break

        messages.append({"role": "user", "content": user_input})

        # --- LLM call (may request tool calls) ---
        while True:
            response = aoai_client.chat.completions.create(
                model=CHAT_DEPLOYMENT,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
                temperature=0.1,
            )

            choice = response.choices[0]

            # If the model wants to call tool(s)
            if choice.finish_reason == "tool_calls" or choice.message.tool_calls:
                # Append the assistant message with tool_calls
                messages.append(choice.message)

                for tc in choice.message.tool_calls:
                    fn_name = tc.function.name
                    fn_args = json.loads(tc.function.arguments)

                    print(f"\n  🔧 Calling tool: {fn_name}({json.dumps(fn_args, indent=2)})")

                    # Execute the tool
                    fn = TOOL_MAP.get(fn_name)
                    if fn:
                        try:
                            result = fn(**fn_args)
                        except Exception as e:
                            result = {"error": str(e)}
                    else:
                        result = {"error": f"Unknown tool: {fn_name}"}

                    result_str = json.dumps(result, indent=2, default=str)
                    print(f"  📋 Result preview: {result_str[:300]}...")

                    # Feed tool result back
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result_str,
                    })

                # Loop back to let the LLM generate a final answer
                continue

            else:
                # Final text answer
                answer = choice.message.content
                messages.append({"role": "assistant", "content": answer})
                print(f"\nAgent: {answer}\n")
                break


# ──────────────────────────────────────────────
# 7. Entry point
# ──────────────────────────────────────────────
if __name__ == "__main__":
    run_agent()
