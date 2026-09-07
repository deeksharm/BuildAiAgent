"""
agent.py
========
A BASIC, beginner-friendly example of a CONVERSATIONAL agent that uses the
Model Context Protocol (MCP) with Azure AI Foundry / Azure OpenAI —
authenticated with a plain API key. No Azure sign-in (no `az login`, no
DefaultAzureCredential) is needed.

What this script does, in plain English:
  1. Connects to your Azure AI Foundry / Azure OpenAI resource using an
     endpoint URL + API key (like the regular OpenAI SDK).
  2. Starts a chat loop in your terminal: you type a message, the model
     replies, you type another message, and so on.
  3. On every turn, the model can use one MCP "tool" (a remote MCP server)
     to help answer you.
  4. Remembers the conversation so far by chaining each reply to the one
     before it (using `previous_response_id`) — so you can ask follow-up
     questions like "tell me more about that".
  5. Type "exit" or "quit" to end the conversation.

The MCP server used here is Microsoft's public "Microsoft Learn" MCP server
(https://learn.microsoft.com/api/mcp). It's free, requires no API key of its
own, and lets the model search Microsoft's official docs — perfect for a
first example because there's nothing extra to set up for it.

Before running this file:
  1. Create and activate a virtual environment (recommended, keeps these
     packages separate from the rest of your system):
        python -m venv .venv
        source .venv/bin/activate      (Windows: .venv\\Scripts\\activate)
  2. Install dependencies:
        pip install -r requirement.txt
  3. Fill in AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY and
     AZURE_OPENAI_DEPLOYMENT in the .env file.
  4. Run it:
        python agent.py
"""

import os

from dotenv import load_dotenv
from openai import OpenAI

# ---------------------------------------------------------------------------
# 1. Load settings from the .env file
# ---------------------------------------------------------------------------
load_dotenv()

AZURE_OPENAI_ENDPOINT = os.environ["AZURE_OPENAI_ENDPOINT"]
AZURE_OPENAI_API_KEY = os.environ["AZURE_OPENAI_API_KEY"]
MODEL_DEPLOYMENT_NAME = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o-mini")

# What the model should know about itself and the tool it has access to.
INSTRUCTIONS = (
    "You are a helpful assistant. Use the microsoft_learn MCP tool to look "
    "up Microsoft documentation when it can help answer the user's question."
)

# -------------------------------------------------------------------
# The MCP tool the model is allowed to use on every turn
# -------------------------------------------------------------------
# type              -> must be "mcp"
# server_label      -> a short name you choose, used to refer to this tool
# server_url        -> the MCP server's endpoint
# require_approval  -> "never" runs the tool automatically.
#                      (Set it to "always" if you want to review every
#                      tool call before it runs — see README.md.)
MCP_TOOL = {
    "type": "mcp",
    "server_label": "microsoft_learn",
    "server_url": "https://learn.microsoft.com/api/mcp",
    "require_approval": "never",
}


def print_tool_calls(response):
    """Print a short note whenever the model used the MCP tool this turn."""
    for item in response.output:
        if item.type == "mcp_call":
            print(f"  (used MCP tool '{item.server_label}': {item.name})")


def main():
    # -------------------------------------------------------------------
    # 2. Connect using your endpoint + API key (no Azure sign-in needed)
    # -------------------------------------------------------------------
    client = OpenAI(
        api_key=AZURE_OPENAI_API_KEY,
        base_url=AZURE_OPENAI_ENDPOINT,  # e.g. https://<resource>.openai.azure.com/openai/v1/
    )

    print("Chat with your agent. Type 'exit' or 'quit' to stop.\n")

    # This holds the id of the previous reply so each new turn remembers
    # everything said before it. It stays None for the very first message.
    previous_response_id = None

    # -------------------------------------------------------------------
    # 3. The conversation loop: read a message, get a reply, repeat
    # -------------------------------------------------------------------
    while True:
        user_message = input("You: ").strip()
        if not user_message:
            continue
        if user_message.lower() in ("exit", "quit"):
            print("Goodbye!")
            break

        # First turn: no previous_response_id yet, so we also pass
        # `instructions`. Later turns already carry that context forward
        # automatically via previous_response_id.
        create_kwargs = {
            "model": MODEL_DEPLOYMENT_NAME,
            "input": user_message,
            "tools": [MCP_TOOL],
        }
        if previous_response_id is None:
            create_kwargs["instructions"] = INSTRUCTIONS
        else:
            create_kwargs["previous_response_id"] = previous_response_id

        response = client.responses.create(**create_kwargs)

        # -------------------------------------------------------------------
        # 4. Show what happened, then remember this reply for next time
        # -------------------------------------------------------------------
        print_tool_calls(response)
        print(f"Agent: {response.output_text}\n")

        previous_response_id = response.id


if __name__ == "__main__":
    main()
