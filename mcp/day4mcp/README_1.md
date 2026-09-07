# Basic Azure AI Foundry + MCP Example (Python, for beginners)

This is the smallest possible example of an **Azure AI Foundry model** using
the **Model Context Protocol (MCP)** to call a remote tool — authenticated
with a plain **API key**. No Azure sign-in is required (no `az login`, no
`DefaultAzureCredential`).

## What is MCP, in one sentence?

MCP (Model Context Protocol) is a standard way for an AI model/agent to
connect to external tools or data sources ("MCP servers") without you having
to write custom integration code for each one — you just point at a server
URL.

## What this example does

The model is given access to one MCP server: Microsoft's free, public
**Microsoft Learn MCP server**, which can search Microsoft's official
documentation. You ask it a question, it decides to call the MCP tool to
look up the docs, and then answers you in plain English.

This server needs no API key of its own, so it's the easiest possible
starting point. Once this works, you can swap `server_url` in `agent.py`
for any other MCP server (including one you write yourself).

## Files

| File              | Purpose                                                |
|-------------------|---------------------------------------------------------|
| `agent.py`        | The example script — this is the code you run.          |
| `requirement.txt` | Python packages to install.                              |
| `.env`            | Your Azure endpoint + API key (edit this before running).|

## Setup (step by step)

### 1. Get an endpoint and API key

1. Go to https://ai.azure.com (or the Azure Portal) and open your Azure AI
   Foundry / Azure OpenAI resource.
2. Deploy a chat model, e.g. `gpt-4o-mini`, if you haven't already (under
   **Models + endpoints**, or **Deployments** in the Azure Portal).
3. Open **Keys and Endpoint** for the resource and copy:
   - The **endpoint** (e.g. `https://your-resource-name.openai.azure.com`)
   - One of the **keys** (KEY1 or KEY2)

No Azure CLI, no `az login`, no interactive sign-in step needed — the key is
all the script uses to authenticate.

### 2. Create a virtual environment (recommended)

Keeps this example's packages separate from the rest of your system.

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
```

### 3. Install Python dependencies

```bash
pip install -r requirement.txt
```

### 4. Fill in `.env`

Open `.env` and set:

- `AZURE_OPENAI_ENDPOINT` — your endpoint from step 1, with `/openai/v1/`
  added at the end, e.g. `https://your-resource-name.openai.azure.com/openai/v1/`
- `AZURE_OPENAI_API_KEY` — the key you copied in step 1.
- `AZURE_OPENAI_DEPLOYMENT` — the name of the model deployment you created
  (e.g. `gpt-4o-mini`).

### 5. Run the example

```bash
python agent.py
```

You should see the script print your question, call the MCP tool behind the
scenes, and print the model's answer.

## Things to try next

- **Ask something else.** Change the `QUESTION` variable at the top of
  `agent.py` to ask about any Microsoft technology (C#, .NET, Azure
  services, etc.).
- **Point at a different MCP server.** Change `server_url` in the `mcp_tool`
  dict to any other MCP endpoint you have access to (public or private).
- **Connect a private/authenticated MCP server.** Add a `headers` entry to
  `mcp_tool`, e.g. `"headers": {"Authorization": "Bearer YOUR_MCP_TOKEN"}`,
  for MCP servers that require their own credentials.
- **Require approval before tool calls run.** Set `"require_approval":
  "always"` on `mcp_tool` for a human-in-the-loop check before every MCP
  call — see the "Bonus" section below for the extra code this needs.
- **Have a back-and-forth conversation** instead of a single question, by
  passing the previous `response.id` into a new call as
  `previous_response_id=response.id` alongside your next `input=...`.
- **Add a second MCP tool.** `tools=[...]` is a list — add more tool dicts
  to give the model access to multiple MCP servers at once.
- **Try a different model deployment**, e.g. a larger or smaller model, by
  changing `AZURE_OPENAI_DEPLOYMENT` in `.env` (as long as you've deployed
  it in your resource).

## Bonus: handling tool-call approvals

If you set `"require_approval": "always"`, the first response won't contain
a final answer yet — it'll contain an `mcp_approval_request` you need to
respond to. Replace step 5 in `agent.py` with:

```python
response = client.responses.create(
    model=MODEL_DEPLOYMENT_NAME,
    input=QUESTION,
    tools=[mcp_tool],
)

approval_requests = [item for item in response.output if item.type == "mcp_approval_request"]

if approval_requests:
    for req in approval_requests:
        print(f"Tool call requested: {req.name} on {req.server_label}")
        approve = input("Approve? (y/N): ").strip().lower() == "y"

        response = client.responses.create(
            model=MODEL_DEPLOYMENT_NAME,
            previous_response_id=response.id,
            input=[{
                "type": "mcp_approval_response",
                "approve": approve,
                "approval_request_id": req.id,
            }],
        )

print("Answer:")
print(response.output_text)
```

## Troubleshooting

- **`KeyError: 'AZURE_OPENAI_ENDPOINT'` (or similar)** — you haven't filled
  in `.env`, or you're running the script from a different folder than the
  one containing `.env`.
- **401 / authentication errors** — double-check the API key was copied
  correctly and that your endpoint ends in `/openai/v1/`.
- **404 / model not found** — make sure `AZURE_OPENAI_DEPLOYMENT` matches a
  model you've actually deployed on that resource (not just a model name —
  the *deployment name* you gave it).
- **MCP tool errors** — the Microsoft Learn MCP server is public, but if you
  swap in a different `server_url`, make sure it's reachable and, if it
  needs auth, that you've added the right `headers`.
