import os
import json
import chromadb
from dotenv import load_dotenv
from openai import OpenAI
from azure.identity import DefaultAzureCredential, get_bearer_token_provider

load_dotenv()

ENDPOINT = os.getenv("AZURE_AI_FOUNDRY_ENDPOINT")
CHAT_MODEL = os.getenv("CHAT_MODEL_DEPLOYMENT", "gpt-5.4-mini")
EMBED_MODEL = os.getenv("EMBEDDING_MODEL_DEPLOYMENT", "text-embedding-3-small")
CHROMA_PATH = os.getenv("CHROMA_DB_PATH", "chroma_vector_db")
DOCS_PATH = os.getenv("DOCS_PATH", "shopping_incident_reports.json")

token_provider = get_bearer_token_provider(
    DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default"
)

client = OpenAI(
    base_url=ENDPOINT,
    api_key=token_provider,
)


def get_embedding(text: str) -> list[float]:
    resp = client.embeddings.create(model=EMBED_MODEL, input=text)
    return resp.data[0].embedding


def build_index():
    """Reads shopping incident reports and indexes them into ChromaDB."""
    with open(DOCS_PATH, "r", encoding="utf-8") as f:
        docs = json.load(f)

    chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
    collection = chroma_client.get_or_create_collection(name="shopping_incidents")

    ids, embeddings, documents, metadatas = [], [], [], []
    for doc in docs:
        combined_text = f"{doc['title']}. {doc['text']}"
        ids.append(doc["doc_id"])
        embeddings.append(get_embedding(combined_text))
        documents.append(combined_text)
        metadatas.append({
            "product": doc["product"],
            "seller": doc["seller"],
            "warehouse": doc["warehouse"],
            "policy": doc["policy"]
        })

    collection.upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)
    print(f"[OK] Indexed {len(docs)} documents into ChromaDB at '{CHROMA_PATH}' using '{EMBED_MODEL}'.")
    return collection


def vector_only_rag(question: str, top_k: int = 2) -> str:
    """Runs traditional Vector-Only RAG: embed question, find top-k chunks, ask LLM."""
    chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
    collection = chroma_client.get_collection(name="shopping_incidents")

    q_emb = get_embedding(question)
    results = collection.query(query_embeddings=[q_emb], n_results=top_k)

    retrieved_chunks = results["documents"][0]
    retrieved_ids = results["ids"][0]
    print(f"\n[Vector Search Top-{top_k} IDs]: {retrieved_ids}")
    for cid, chunk in zip(retrieved_ids, retrieved_chunks):
        print(f"  - {cid}: {chunk[:110]}...")

    context = "\n\n".join([f"[{cid}] {txt}" for cid, txt in zip(retrieved_ids, retrieved_chunks)])
    response = client.chat.completions.create(
        model=CHAT_MODEL,
        temperature=0.0,
        messages=[
            {"role": "system", "content": "Answer strictly using the retrieved document excerpts. If multi-hop links are missing, state what is unknown."},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"}
        ]
    )
    return response.choices[0].message.content


if __name__ == "__main__":
    build_index()
    test_q = (
        "Which products and policies are affected if Mumbai-Central-WH floods, "
        "and how is Smart-Watch-X connected to this disruption?"
    )
    print(f"\n[Query]: {test_q}")
    answer = vector_only_rag(test_q, top_k=2)
    print(f"\n[Traditional Vector-Only RAG Answer]:\n{answer}")
