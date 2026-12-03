# Lab_01_Azure Hybrid Vector + Graph RAG Lab 

**Tools Used:** Azure Portal UI (Azure AI Search + Azure Cosmos DB for Gremlin) and VS Code (Python)  
**Strict Scope:**

1. Vector DB fundamentals & enterprise retrieval use cases  
2. Knowledge graphs, ontologies, domain modeling — Azure Cosmos DB for Gremlin on Azure  
3. Graph RAG vs. traditional RAG: design choices, trade-offs, multi-hop reasoning  
4. Hybrid architectures combining vector + graph retrieval  
5. Direct side-by-side comparison of Vector vs. Graph retrieval on the exact same 6-record dataset

---

## 1. Artifact ID & Resource Registry Template

| Artifact Type | ID / Name Template | One-Line Explanation |
| :---- | :---- | :---- |
| **Resource Group** | `Use-existing-one` | Groups Azure AI Search and Cosmos DB under one billing and lifecycle boundary. |
| **Azure AI Search** | `use-existing-in-RG` | Stores text chunks and vector embeddings for semantic similarity retrieval. |
| **Search Index** | `hybrid-<name>-index` | Defines searchable text, `linked_node_ids`, and vector fields. |
| **Cosmos DB (Gremlin)** | `use-existing-in-RG` | Graph database storing domain entities (vertices) and typed relationships (edges). |
| **Gremlin Graph** | `rag_graph_db` / `service_topology` | Database and container partitioned by `/pk` for multi-hop traversals. |
| **Chunk / Edge ID** | `doc-001` to `doc-006` | Shared record ID linking each text chunk in AI Search to its exact graph edge. |
| **Vertex ID** | `<type>:<name>` (e.g., `svc:CheckoutAPI`) | Uniquely identifies each domain node across graph hops and vector metadata. |

---

## 2. Shared 6-Record Dataset (Identical Across Vector & Graph Stores)

| Record ID | Text Content (Azure AI Search) | Graph Triple (Azure Cosmos DB for Gremlin) |
| :---- | :---- | :---- |
| **doc-001** | `CheckoutAPI calls LedgerService synchronously during checkout.` | `(svc:CheckoutAPI) --[CALLS]--> (svc:LedgerService)` |
| **doc-002** | `LedgerService persists balances on ShardDB-01.` | `(svc:LedgerService) --[PERSISTS_ON]--> (db:ShardDB-01)` |
| **doc-003** | `ShardDB-01 runs on NVMe-Pool-A.` | `(db:ShardDB-01) --[HOSTED_ON]--> (pool:NVMe-Pool-A)` |
| **doc-004** | `NVMe-Pool-A uses SSDs supplied by ApexStorage.` | `(pool:NVMe-Pool-A) --[SUPPLIED_BY]--> (vnd:ApexStorage)` |
| **doc-005** | `Incident INC-404 impacts ApexStorage SSD firmware.` | `(inc:INC-404) --[IMPACTS]--> (vnd:ApexStorage)` |
| **doc-006** | `Runbook RB-12 fails LedgerService over to ReadReplica-EU.` | `(svc:LedgerService) --[FAILOVER_TARGET]--> (db:ReadReplica-EU)` |

---

## 3. Step-by-Step Azure Portal UI Setup

### Step 1:  Locate Existing Resource Group (Azure UI)

1. Open **Azure Portal** (`portal.azure.com`) > **Resource groups**.  
2. Click on **Resource group**: Kraft-FabricAcademy 

### Step 2: Locate Existing Azure AI Search & Load Chunks (Azure UI)

1. Click on **Resource group**: Kraft-FabricAcademy .  
2. Locate **Azure AI Search:** kraft-fabric-search.

3. Open kraft-fabric-search > **Security** > **Keys** and copy your **URL** (`https://<name>.search.windows.net`) and **Primary admin key**.

4. Go to **Search management** > **Indexes** > **+ Add index** (`hybrid-rag-index`) with fields:  
   - `id` (`Edm.String`, Key, Retrievable)  
   - `content` (`Edm.String`, Searchable, Retrievable)  
   - `linked_node_ids` (`Collection(Edm.String)`, Filterable, Retrievable)  
   - `content_vector` (`Collection(Edm.Single)`, Searchable, Dimensions: `384`)> create vector profile > algorithms

### Step 3: Locate Existing Azure Cosmos DB for Gremlin & Create Load Graph (Azure UI)

1. Click on **Resource group**: Kraft-FabricAcademy .  
2. Locate **Azure CosmosDB for Gremlin:** `cosmos-gremlin-lab-12345(`**Account name**`)`.  
3. Open `cosmos-gremlin-lab01` > **Settings** > **Keys** and copy your **Gremlin Endpoint** (`cosmos-gremlin-lab-12345.gremlin.cosmos.azure.com`) and **Primary Key**.

4. Go to **Data Explorer** > **+ New Graph**:  
   - **Database id**: `rag_graph_db`  
   - **Graph id**: `service_topology`  
   - **Partition key**: `/pk`  
   - Click **OK**.

5. Open `service_topology` > **Gremlin** tab and run the vertex + edge statements   
   g.V('svc:CheckoutAPI').repeat(both().simplePath()).until(hasId('inc:INC-404')).path()

---

## **4. Step-by-Step VS Code Setup, Upload & Execution**

1. **Extract & Open Folder in VS Code**  
   * Extract `azure-hybrid-rag-lab-v2.zip`.  
   * Open **VS Code** > **File** > **Open Folder** > select `azure-hybrid-rag-lab`.  
   * Verify the Explorer sidebar shows `.env`, `ai_search_chunks.json`, `cosmos_gremlin_load.gremlin`, `hybrid_rag_compare.py`, and `requirements.txt`.

2. **Configure `.env` with Your Azure Keys**  
   * Open `.env` in VS Code and paste the endpoints and keys copied from Azure Portal:

```
AZURE_SEARCH_ENDPOINT=https://kraft-fabric-search.search.windows.net
AZURE_SEARCH_KEY=<YOUR_AI_SEARCH_PRIMARY_ADMIN_KEY>
AZURE_SEARCH_INDEX=hybrid-rag-index

AZURE_OPENAI_ENDPOINT=https://<YOUR_FOUNDRY_OR_OPENAI_RESOURCE>.openai.azure.com/
AZURE_OPENAI_KEY=<YOUR_FOUNDRY_OR_OPENAI_KEY>
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=text-embedding-3-small

COSMOS_GREMLIN_ENDPOINT=wss://cosmos-gremlin-lab-12345.gremlin.cosmos.azure.com:443/
COSMOS_GREMLIN_KEY=<YOUR_COSMOS_PRIMARY_KEY>
COSMOS_GREMLIN_DB=rag_graph_db
COSMOS_GREMLIN_GRAPH=service_topology
```

   * Save `.env` (`Ctrl + S`).

3. **Install Python Dependencies**  
   * Open the VS Code Terminal (`Ctrl + ~`) and run:

```
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### **Steps in Data Explorer**

* Open cosmos-gremlin-lab-12345 -> **Data Explorer** -> expand rag_graph_db -> service_topology -> open the **Gremlin** tab.  
* Copy the statements from cosmos_gremlin_load.gremlin file, paste the g.addV(...) and .addE(...) statements and click **Execute Gremlin Query**.

* Run python hybrid_rag_compare.py in VS Code and confirm Graph Path Count: 1.  
* Once done go to step 3.3 last point to execute the statement in `service_topology Gremlin tab`

4. **Upload Chunks to Azure AI Search & Run Side-by-Side Comparison**  
   * In the VS Code Terminal, execute:

```
python hybrid_rag_compare.py
```

`main()` inside `hybrid_rag_compare.py` performs four sequential stages:

* **Stage 0 (Upload):** Reads `ai_search_chunks.json`, generates 1536-dim `text-embedding-3-small` vectors for `content_vector`, and uploads all 6 records (`doc-001`..`doc-006`) to `hybrid-rag-index`.*Why: Loads the text and embeddings into the search index so we can test vector search against the graph.*  
* **Stage 1 (Vector Retrieval):** Queries Azure AI Search (`top_k=2`) for "How does INC-404 impact CheckoutAPI?".*Why: Shows that normal vector search finds the start and end text, but misses the middle steps connecting them.*  
* **Stage 2 (Graph Retrieval):** Queries Cosmos DB Gremlin (`repeat(both().simplePath())`) from `svc:CheckoutAPI` to `inc:INC-404`.*Why: Shows how the graph follows every link step-by-step to find the full chain connecting the issue to CheckoutAPI.*  
* **Stage 3 (Hybrid Retrieval):** Combines the retrieved vector chunk IDs and the multi-hop graph traversal chain.

*Why: Combines the step-by-step path from the graph with the detailed text from search to give a complete answer.*

---

## 5. Side-by-Side Comparison Results (Same Query, Same Dataset)

**Test Query:** `"How does INC-404 impact CheckoutAPI?"`

| Retrieval Mode | Execution Path | Retrieved Output | Why It Succeeds or Fails |
| :---- | :---- | :---- | :---- |
| **1. Vector Retrieval** | Azure AI Search (`top=2`) | `doc-001` (`CheckoutAPI...`) and `doc-005` (`INC-404...`) | **Fails multi-hop:** Misses `doc-002`, `doc-003`, and `doc-004` because intermediate chunks share zero keywords/embeddings with `CheckoutAPI` or `INC-404`. |
| **2. Graph Retrieval** | Cosmos DB Gremlin (`repeat(both().simplePath())`) | `svc:CheckoutAPI` → `svc:LedgerService` → `db:ShardDB-01` → `pool:NVMe-Pool-A` → `vnd:ApexStorage` ← `inc:INC-404` | **Succeeds on structure:** Traverses all 5 typed edges (`doc-001`..`doc-005`) deterministically, but lacks runbook prose (`doc-006`). |
| **3. Hybrid Retrieval** | AI Search seed nodes + Gremlin traversal + chunk lookup | Full 5-hop root-cause chain + `doc-006` (`Runbook RB-12 fails LedgerService over to ReadReplica-EU`) | **Best design:** Combines graph multi-hop reasoning with full unstructured document context. |
