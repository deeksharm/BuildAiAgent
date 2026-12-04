# Hybrid Graph RAG Lab — Simplified End-to-End Exercise

Dec 4, 2026 · @Deeksha Sharma

## What You Will Build

You will build a **Hybrid Graph RAG system** that combines two retrieval methods — vector search (ChromaDB) and knowledge-graph traversal (Azure Cosmos DB Gremlin) — to answer complex multi-hop questions about an online shopping supply chain. By the end, you will see exactly why a plain vector search misses hidden connections, and how adding a knowledge graph fixes that.

The scenario: an e-commerce platform (like Flipkart or Amazon) needs to find out which products and policies are affected when a major warehouse (Mumbai-Central-WH) floods during monsoon season. A normal vector search only finds documents that *mention* the warehouse directly. The hybrid approach traces the full chain: **Product → Seller → Warehouse → Policy** — plus a hidden bundle link where Smart-Watch-X is bundled with Laptop-Pro-15, making it indirectly affected even though it ships from a completely different location.

## Prerequisites

Before you begin, make sure you have all of the following ready:

1. **Python 3.10+** installed on your machine. Run `python --version` to check.
2. **VS Code** (or any code editor) with an integrated terminal.
3. **Azure CLI** installed. Run `az --version` to check.
4. **An Azure AI Foundry deployment** with two models already deployed:
   - `gpt-5.4-mini` (chat model)
   - `text-embedding-3-small` (embedding model)
5. **An Azure Cosmos DB for Apache Gremlin account** (Serverless tier) already provisioned. You need its Gremlin endpoint hostname and primary key. If you don’t have one yet, create it in the Azure Portal under “Azure Cosmos DB for Apache Gremlin” with Serverless capacity mode (costs < $0.05 for this entire lab).
6. **The lab artifact files** — seven files you should have received in a zip. Place them all in one folder. The files are:

| File | Purpose |
| --- | --- |
| `.env.example` | Template for your configuration |
| `requirements.txt` | Python library list |
| `shopping_incident_reports.json` | 4 sample shopping incident reports (your data) |
| `build_vector_index.py` | Builds the vector database and runs vector-only RAG |
| `build_knowledge_graph.py` | Creates the knowledge graph and loads it into Cosmos DB |
| `hybrid_graph_rag.py` | The full hybrid pipeline combining both approaches |
| `evaluate_graph_rag.py` | Scores vector-only vs. hybrid RAG side by side |

## Step 1: Create Project Folder & Set Up Python Environment

**Goal:** Create an isolated workspace so library versions don’t clash with anything else on your machine.

**What to do:**

1. Open VS Code and launch an integrated PowerShell terminal (Terminal → New Terminal).
2. Run these commands one by one:

```
mkdir graph_rag_lab
cd graph_rag_lab
python -m venv venv
.\venv\Scripts\Activate.ps1
```

3. Copy all 7 lab artifact files into the `graph_rag_lab` folder.

**How to verify:** Your terminal prompt now shows `(venv)` at the start, and running `dir` in the folder lists all 7 files.

**What this connects to next:** With the virtual environment active, Step 2 installs the libraries into this isolated environment.

## Step 2: Install All Required Libraries

**Goal:** Install every Python package the lab scripts need in one go.

**What to do:**

Make sure your `(venv)` is active (you should see the prefix in your terminal), then run:

```
pip install -r requirements.txt
```

This installs the following key libraries:

| Library | What it does in this lab |
| --- | --- |
| `chromadb` | Local vector database for storing and searching document embeddings |
| `gremlinpython` | Python client for running graph queries against Cosmos DB Gremlin |
| `openai` + `azure-identity` | Calls your Azure AI Foundry models (chat + embeddings) with Azure AD auth |
| `pandas` + `pyarrow` | Exports the graph as OneLake-compatible Parquet tables |
| `python-dotenv` | Reads your `.env` configuration file |

**How to verify:** The install finishes with no errors. Run `pip list | findstr chromadb` and you should see `chromadb` with a version number.

**What this connects to next:** The libraries are now available. Step 3 configures the connection details they need.

## Step 3: Prepare Your Configuration (.env File)

**Goal:** Set up one config file that every script reads, so you never hardcode secrets or endpoints.

**What to do:**

1. Rename `.env.example` to `.env`:

```
copy .env.example .env
```

2. Open `.env` in VS Code and fill in **all six values**:

```
# Your Azure AI Foundry endpoint (from Azure Portal > your Foundry resource > Keys and Endpoint)
AZURE_AI_FOUNDRY_ENDPOINT=https://<your-foundry-resource>.services.ai.azure.com/openai/v1
CHAT_MODEL_DEPLOYMENT=gpt-5.4-mini
EMBEDDING_MODEL_DEPLOYMENT=text-embedding-3-small

# Your Cosmos DB Gremlin details (from Azure Portal > your Cosmos DB account > Keys)
COSMOS_GREMLIN_ENDPOINT=<your-cosmos-account>.gremlin.cosmos.azure.com
COSMOS_GREMLIN_KEY=<your-primary-read-write-key>
```

To find your Cosmos DB endpoint and key, run these Azure CLI commands (replace the account name and resource group with your own):

```
az cosmosdb keys list --name <your-cosmos-account> --resource-group <your-resource-group> --query primaryMasterKey -o tsv
```

Or copy them from the Azure Portal: open your Cosmos DB account → Settings → Keys.

**How to verify:** Open `.env` and confirm none of the values still contain angle brackets `< >`. Every line should have a real value.

**What this connects to next:** Step 4 uses the Foundry endpoint and embedding model to build the vector database. Steps 6–9 use the Cosmos DB endpoint to work with the knowledge graph.

## Step 4: Sign In to Azure

**Goal:** Authenticate your terminal session so the Python scripts can call your Azure AI Foundry models using Azure AD tokens.

**What to do:**

Run this in your terminal:

```
az login
```

A browser window opens. Sign in with the Azure account that has access to your AI Foundry resource. After sign-in, the terminal shows your subscription details.

**How to verify:** Run `az account show` — it should display your subscription name and ID without errors.

**What this connects to next:** The scripts use `DefaultAzureCredential` from the `azure-identity` library, which picks up the token from this `az login` session automatically. Step 5 will be the first script to use it.

## Step 5: Build the Vector Database & See Its Limitation

**Goal:** Embed all 4 shopping incident reports into a local ChromaDB vector database, run a multi-hop question, and see that vector search alone **cannot** find the full answer.

**What to do:**

```
python build_vector_index.py
```

**What happens behind the scenes:**

1. The script reads `shopping_incident_reports.json` (4 documents about products, sellers, warehouses and policies).
2. Each document is sent to your `text-embedding-3-small` deployment to get a numerical vector.
3. The vectors are stored in a local ChromaDB database (created in a folder called `chroma_vector_db`).
4. The script then asks: *"Which products and policies are affected if Mumbai-Central-WH floods, and how is Smart-Watch-X connected to this disruption?"*
5. It retrieves the top 2 most similar documents and sends them to `gpt-5.4-mini` for an answer.

**Expected output:**

- ChromaDB indexes 4 documents.
- It retrieves DOC-2 (mentions Mumbai warehouse flooding) and DOC-4 (mentions warehouse disruption policy).
- The LLM answer **will admit it cannot determine the Smart-Watch-X connection** — because that link requires tracing: Smart-Watch-X is BUNDLED\_WITH Laptop-Pro-15, which is SOLD\_BY TechWorld Store, which SHIPS\_FROM Mumbai-Central-WH. That 3-hop chain is spread across multiple documents.

**Why this matters:** Semantic similarity finds documents that *mention* the warehouse, but it cannot trace the bundle dependency across 3+ hops. This is exactly what the knowledge graph in Step 6 will fix.

**What this connects to next:** You now have a working vector database (it stays on disk). Step 6 builds the knowledge graph that maps the relationships vector search missed.

## Step 6: Build the Knowledge Graph & Load Into Cosmos DB

**Goal:** Create a structured graph of all products, sellers, warehouses and policies — with explicit edges showing who depends on whom — and load it into your Cosmos DB Gremlin database.

**What to do:**

```
python build_knowledge_graph.py
```

**What happens behind the scenes:**

1. The script defines 10 vertices (nodes) in 4 categories:
   - **Products:** Laptop-Pro-15, Wireless-Headphones, Smart-Watch-X
   - **Sellers:** TechWorld Store, GadgetHub, SoundMax Electronics
   - **Warehouse:** Mumbai-Central-WH
   - **Policies:** Consumer-Protection-Act, E-Commerce-Rules-2020, Return-Policy-30Day
2. It defines 9 directed edges (relationships): SOLD\_BY, SHIPS\_FROM, COVERED\_BY, and BUNDLED\_WITH.
3. It exports these as OneLake-compatible Parquet files into an `onelake_graph_tables/` folder.
4. It connects to your Cosmos DB Gremlin endpoint and loads all 10 vertices and 9 edges into the `SupplyChainGraph` collection.

**The key relationships this graph captures (that vector search missed):**

- Laptop-Pro-15 → SOLD\_BY → TechWorld Store → SHIPS\_FROM → Mumbai-Central-WH
- Wireless-Headphones → SOLD\_BY → GadgetHub → SHIPS\_FROM → Mumbai-Central-WH
- Smart-Watch-X → BUNDLED\_WITH → Laptop-Pro-15 (the hidden link!)
- Each product → COVERED\_BY → its policy

**Expected output:**

```
[OK] Exported OneLake-pattern Parquet tables: 10 vertices, 9 edges in 'onelake_graph_tables/'.
[OK] Cosmos DB Gremlin Graph 'SupplyChainGraph' populated: 10 Vertices, 9 Edges.
```

**How to verify:** You should see both `[OK]` messages. Also check that the `onelake_graph_tables/` folder now contains two `.parquet` files.

**What this connects to next:** Step 7 lets you visually verify this graph in the Azure Portal.

## Step 7: Verify Your Graph in Azure Portal

**Goal:** Visually confirm that the graph was loaded correctly and that the edges connect the right nodes.

**What to do:**

1. Open the Azure Portal in your browser.
2. Navigate to your Cosmos DB account → Data Explorer → ShoppingGraphDB → SupplyChainGraph.
3. In the Gremlin query box, run:

```
g.V()
```

4. Click the **Graph** visualization tab to see an interactive node-and-edge diagram.
5. Try this multi-hop query to see what connects to Mumbai-Central-WH:

```
g.V().has('id', 'Mumbai-Central-WH').inE().outV().inE().outV().path().by('id').by(label)
```

**Expected output:** The Data Explorer shows an interactive graph with 10 nodes and 9 edges. The multi-hop query returns paths like:

- Laptop-Pro-15 → SOLD\_BY → TechWorld Store → SHIPS\_FROM → Mumbai-Central-WH
- Wireless-Headphones → SOLD\_BY → GadgetHub → SHIPS\_FROM → Mumbai-Central-WH

**How to verify:** Click any node to see its properties (label, category, doc\_ref). You should see Products in one color, Sellers in another, the Warehouse node, and Policy nodes.

**What this connects to next:** Now that the graph is verified, Step 8 runs the full hybrid pipeline that combines this graph with the vector database from Step 5.

## Step 8: Run the Hybrid Graph RAG Pipeline

**Goal:** Run the full 4-stage pipeline that combines graph traversal with vector search, and see it find the complete answer that vector-only RAG missed.

**What to do:**

```
python hybrid_graph_rag.py
```

**What happens behind the scenes (4 stages):**

**Stage 1 — Entity Linking.** The script sends your question to `gpt-5.4-mini` along with the list of all 10 known graph nodes. The LLM identifies which nodes the question is about (e.g., "Mumbai-Central-WH") and returns them as seed entities.

**Stage 2 — Multi-Hop Graph Traversal.** For each seed entity, the script runs Gremlin queries against your Cosmos DB graph to find 1-hop and 2-hop connections. For Mumbai-Central-WH, this discovers:

- 1-hop: TechWorld Store and GadgetHub SHIP\_FROM Mumbai-Central-WH
- 2-hop: Laptop-Pro-15 is SOLD\_BY TechWorld, Wireless-Headphones is SOLD\_BY GadgetHub
- Downstream: Smart-Watch-X is BUNDLED\_WITH Laptop-Pro-15, plus all COVERED\_BY policy links

**Stage 3 — Vector Retrieval.** The same question is embedded and searched against ChromaDB (from Step 5) to get the top 2 document chunks with supporting detail.

**Stage 4 — Hybrid Fusion.** Both the graph paths (structured relationships) and the vector documents (unstructured text) are sent together to `gpt-5.4-mini`, which synthesizes a complete supply chain impact analysis.

**Expected output:** The terminal shows each stage’s results, ending with a full answer that correctly identifies:

- Laptop-Pro-15 and Wireless-Headphones as directly affected (their sellers ship from Mumbai-Central-WH)
- Smart-Watch-X as indirectly affected through the BUNDLED\_WITH link to Laptop-Pro-15
- Consumer-Protection-Act and E-Commerce-Rules-2020 as the triggered policies

**Compare this to Step 5:** The vector-only answer could not make the Smart-Watch-X connection. The hybrid answer traces the full chain.

**What this connects to next:** Step 9 runs an automated evaluation to put numbers on this improvement.

## Step 9: Evaluate — Vector-Only vs Hybrid Graph RAG

**Goal:** Run a head-to-head comparison that scores both approaches on the same question, so you have hard numbers on the improvement.

**What to do:**

```
python evaluate_graph_rag.py
```

**What happens behind the scenes:**

1. The script asks both systems the same question about Mumbai-Central-WH’s flood impact.
2. It checks each answer for 5 required entities that a correct multi-hop answer must mention:
   - Laptop-Pro-15
   - Wireless-Headphones
   - Smart-Watch-X
   - Consumer-Protection-Act
   - E-Commerce-Rules-2020
3. It calculates a recall percentage: how many of the 5 entities appeared in each answer.
4. It saves a detailed scorecard to `graph_rag_scorecard.json`.

**Expected output:**

```json
{
  "vector_only_rag": {
    "entities_found": ["Wireless-Headphones", "E-Commerce-Rules-2020"],
    "recall_pct": 40.0,
    "status": "PARTIAL / INCOMPLETE"
  },
  "hybrid_graph_rag": {
    "entities_found": ["Laptop-Pro-15", "Wireless-Headphones", "Smart-Watch-X", "Consumer-Protection-Act", "E-Commerce-Rules-2020"],
    "recall_pct": 100.0,
    "status": "PASS"
  }
}
```

Vector-Only typically scores 40–60% recall. Hybrid Graph RAG scores 100% because it has the graph paths that complete the picture — especially the Smart-Watch-X bundle link.

**How to verify:** Open `graph_rag_scorecard.json` and confirm the hybrid recall is 100.0% with status PASS.

**What this connects to next:** The lab is functionally complete. Step 10 covers cleaning up your Azure resources.

## Step 10: Clean Up Resources

**Goal:** Delete the Azure resources so you don’t pay for anything after the lab.

**What to do:**

If you created a dedicated resource group for this lab, delete the entire group:

```
az group delete --name <your-resource-group> --yes --no-wait
```

If your Cosmos DB account lives in a shared resource group, delete just the account:

```
az cosmosdb delete --name <your-cosmos-account> --resource-group <your-resource-group>
```

To clean up local files (optional):

```
deactivate
cd ..
rmdir /s /q graph_rag_lab
```

**How to verify:** Run `az cosmosdb list --resource-group <your-resource-group>` — it should return an empty list or not include your lab account.

**Cost note:** The Cosmos DB Serverless tier costs approximately $0.02/hour only when queries run. If you ran the lab in under an hour, your total Cosmos DB cost is under $0.05.

## How It All Connects

Here is the complete data flow from start to finish, showing how each step feeds into the next:

```
STEP 1-2: Setup
  Python venv + libraries installed
        │
        ▼
STEP 3-4: Configuration
  .env file filled + Azure login done
        │
        ├──────────────────────────────────┐
        ▼                                  ▼
STEP 5: Vector DB                   STEP 6: Knowledge Graph
  4 docs → embeddings → ChromaDB      10 nodes + 9 edges → Cosmos DB
  (finds nearby docs by similarity)    (traces relationships by hops)
        │                                  │
        │          STEP 7: Verify          │
        │          (Portal check)          │
        │                                  │
        └────────────────┬───────────────┘
                       ▼
                 STEP 8: Hybrid RAG
                 Entity Link → Graph Hops → Vector Docs → LLM Fusion
                       │
                       ▼
                 STEP 9: Evaluate
                 Vector-Only (40-60%) vs Hybrid (100%)
                       │
                       ▼
                 STEP 10: Clean Up
```

The key insight: Steps 5 and 6 build two **independent** retrieval systems. Neither is complete on its own. Step 8 is where they come together — the graph provides the structural skeleton (Product → Seller → Warehouse, plus the bundle link), and the vector search fills in the supporting detail (incident descriptions, damage reports, policy requirements). The LLM then weaves both into a coherent answer.

## Quick Troubleshooting Guide

| Problem | Likely Cause | Fix |
| --- | --- | --- |
| `ModuleNotFoundError: No module named 'chromadb'` | Virtual environment not active, or packages not installed | Run `.\venv\Scripts\Activate.ps1` then `pip install -r requirements.txt` |
| `DefaultAzureCredential` error or 401 Unauthorized | Azure login expired or not done | Run `az login` again |
| `ValueError: Please populate COSMOS_GREMLIN_ENDPOINT` | `.env` file still has placeholder values | Open `.env` and replace all `<your-...>` with real values |
| Cosmos DB connection timeout or WebSocket error | Endpoint or key is wrong, or firewall is blocking port 443 | Double-check `COSMOS_GREMLIN_ENDPOINT` and `COSMOS_GREMLIN_KEY` in `.env`. Try the endpoint in a browser: `https://<your-account>.gremlin.cosmos.azure.com/` should return a page. |
| `build_knowledge_graph.py` runs but portal shows 0 vertices | Graph loaded into wrong database/collection | Verify `COSMOS_GREMLIN_DATABASE=ShoppingGraphDB` and `COSMOS_GREMLIN_GRAPH=SupplyChainGraph` in `.env` match what you see in the Portal under Data Explorer |
| Hybrid RAG answer is missing Smart-Watch-X | Entity linking didn’t pick up the right seed nodes | Re-run; if it persists, check that the graph has the BUNDLED\_WITH edge by running `g.E().hasLabel('BUNDLED_WITH')` in Data Explorer |
| `evaluate_graph_rag.py` gives less than 100% for hybrid | LLM response didn’t mention all entities by exact name | Re-run (LLM responses can vary slightly); consistent misses may indicate a missing edge in Cosmos DB |
