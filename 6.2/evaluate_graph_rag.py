import json
from build_vector_index import vector_only_rag
from hybrid_graph_rag import (
    extract_seed_entities,
    query_cosmos_gremlin_multihop,
    retrieve_vector_context,
    llm_client,
    CHAT_MODEL,
)


def evaluate():
    """Compares Vector-Only RAG vs Hybrid Graph RAG on a multi-hop question."""
    question = (
        "Which products and policies are affected if Mumbai-Central-WH floods, "
        "and how is Smart-Watch-X connected to this disruption?"
    )
    # These 5 entities must appear in a correct multi-hop answer
    required_entities = [
        "Laptop-Pro-15",
        "Wireless-Headphones",
        "Smart-Watch-X",
        "Consumer-Protection-Act",
        "E-Commerce-Rules-2020",
    ]

    # --- 1. Baseline: Vector-Only RAG ---
    vec_ans = vector_only_rag(question, top_k=2)
    vec_hits = [e for e in required_entities if e.lower() in vec_ans.lower()]

    # --- 2. Hybrid Graph RAG ---
    seeds = extract_seed_entities(question)
    paths = query_cosmos_gremlin_multihop(seeds)
    docs = retrieve_vector_context(question, top_k=2)
    prompt = (
        f"Graph Paths:\n{chr(10).join(paths)}\n\n"
        f"Vector Docs:\n{chr(10).join(docs)}\n\n"
        f"Question: {question}"
    )
    hybrid_ans = llm_client.chat.completions.create(
        model=CHAT_MODEL,
        temperature=0.0,
        messages=[{"role": "user", "content": prompt}],
    ).choices[0].message.content
    hybrid_hits = [e for e in required_entities if e.lower() in hybrid_ans.lower()]

    # --- Build scorecard ---
    scorecard = {
        "model": CHAT_MODEL,
        "question": question,
        "expected_multihop_entities": required_entities,
        "vector_only_rag": {
            "entities_found": vec_hits,
            "recall_pct": round(len(vec_hits) / len(required_entities) * 100, 1),
            "status": (
                "PARTIAL / INCOMPLETE"
                if len(vec_hits) < len(required_entities)
                else "PASS"
            ),
        },
        "hybrid_graph_rag": {
            "entities_found": hybrid_hits,
            "recall_pct": round(len(hybrid_hits) / len(required_entities) * 100, 1),
            "status": "PASS" if len(hybrid_hits) == len(required_entities) else "FAIL",
        },
    }

    with open("graph_rag_scorecard.json", "w", encoding="utf-8") as f:
        json.dump(scorecard, f, indent=2)

    print(json.dumps(scorecard, indent=2))


if __name__ == "__main__":
    evaluate()
