"""
Quick Diagnostic Script: Test Fabric + Foundry Connection Step by Step
Run this BEFORE the full orchestrator to isolate which piece is failing.

Usage:
    python test_fabric_connection.py
"""

import os
import json
from dotenv import load_dotenv

load_dotenv()

PROJECT_ENDPOINT = os.getenv("PROJECT_ENDPOINT")
MODEL_DEPLOYMENT_NAME = os.getenv("MODEL_DEPLOYMENT_NAME", "gpt-5.4-mini")
FABRIC_CONNECTION_ID = os.getenv("FABRIC_CONNECTION_ID")


def step(num, title):
    print(f"\n{'='*60}")
    print(f"  STEP {num}: {title}")
    print(f"{'='*60}")


def test():
    # ── Step 1: Check .env values ────────────────────────────────
    step(1, "Checking .env values")

    print(f"  PROJECT_ENDPOINT      = {PROJECT_ENDPOINT}")
    print(f"  MODEL_DEPLOYMENT_NAME = {MODEL_DEPLOYMENT_NAME}")
    print(f"  FABRIC_CONNECTION_ID  = {FABRIC_CONNECTION_ID}")

    if not PROJECT_ENDPOINT or "<your-" in (PROJECT_ENDPOINT or ""):
        print("  ❌ PROJECT_ENDPOINT is missing or placeholder")
        return
    if not FABRIC_CONNECTION_ID or "<your-" in (FABRIC_CONNECTION_ID or ""):
        print("  ❌ FABRIC_CONNECTION_ID is missing or placeholder")
        return
    print("  ✅ All .env values present")

    # ── Step 2: Test Azure credential ────────────────────────────
    step(2, "Testing Azure credential (DefaultAzureCredential)")

    try:
        from azure.identity import DefaultAzureCredential
        credential = DefaultAzureCredential()
        token = credential.get_token("https://management.azure.com/.default")
        print(f"  ✅ Got token, expires at {token.expires_on}")
    except Exception as e:
        print(f"  ❌ Auth failed: {e}")
        print("  Fix: Run 'az login' and try again")
        return

    # ── Step 3: Test AIProjectClient connection ──────────────────
    step(3, "Testing AIProjectClient connection")

    try:
        from azure.ai.projects import AIProjectClient
        project_client = AIProjectClient(
            endpoint=PROJECT_ENDPOINT,
            credential=credential,
        )
        print(f"  ✅ AIProjectClient created for {PROJECT_ENDPOINT}")
    except Exception as e:
        print(f"  ❌ Failed to create AIProjectClient: {e}")
        return

    # ── Step 4: Test OpenAI client + model ───────────────────────
    step(4, f"Testing model deployment '{MODEL_DEPLOYMENT_NAME}'")

    try:
        with project_client:
            openai_client = project_client.get_openai_client()
            response = openai_client.responses.create(
                model=MODEL_DEPLOYMENT_NAME,
                input="Say hello in one word.",
            )
            print(f"  ✅ Model responded: {response.output_text[:100]}")
    except Exception as e:
        print(f"  ❌ Model call failed: {e}")
        print(f"  Fix: Check that '{MODEL_DEPLOYMENT_NAME}' is deployed in your Foundry project")
        return

    # ── Step 5: Test agent creation (no Fabric tool) ─────────────
    step(5, "Testing agent creation (simple, no Fabric tool)")

    try:
        from azure.ai.projects.models import PromptAgentDefinition
        with project_client:
            version = project_client.agents.create_version(
                agent_name="diagnostic-test-agent",
                definition=PromptAgentDefinition(
                    model=MODEL_DEPLOYMENT_NAME,
                    instructions="You are a test agent. Reply with 'AGENT_OK'.",
                ),
            )
            print(f"  ✅ Agent version created: {version.version}")

            # Clean up
            project_client.agents.delete_version(
                agent_name="diagnostic-test-agent",
                agent_version=version.version,
            )
            print("  ✅ Agent version cleaned up")
    except Exception as e:
        print(f"  ❌ Agent creation failed: {e}")
        return

    # ── Step 6: Test agent creation WITH Fabric tool ─────────────
    step(6, "Testing agent creation WITH Fabric Data Agent tool")

    try:
        from azure.ai.projects.models import (
            PromptAgentDefinition,
            MicrosoftFabricPreviewTool,
            FabricDataAgentToolParameters,
            ToolProjectConnection,
        )

        fabric_tool = MicrosoftFabricPreviewTool(
            fabric_dataagent_preview=FabricDataAgentToolParameters(
                project_connections=[
                    ToolProjectConnection(
                        project_connection_id=FABRIC_CONNECTION_ID
                    )
                ]
            )
        )
        print(f"  ✅ MicrosoftFabricPreviewTool object created")

        with project_client:
            version = project_client.agents.create_version(
                agent_name="diagnostic-fabric-agent",
                definition=PromptAgentDefinition(
                    model=MODEL_DEPLOYMENT_NAME,
                    instructions="You are a test agent. Use the Fabric tool to retrieve data.",
                    tools=[fabric_tool],
                ),
            )
            print(f"  ✅ Agent with Fabric tool created: {version.version}")
    except Exception as e:
        print(f"  ❌ Agent creation with Fabric tool failed: {e}")
        print(f"  This means your FABRIC_CONNECTION_ID is wrong or the connection is broken.")
        print(f"  Connection ID: {FABRIC_CONNECTION_ID}")
        return

    # ── Step 7: Actually call the Fabric agent ───────────────────
    step(7, "Calling the Fabric agent with a simple query")

    try:
        with project_client, project_client.get_openai_client() as oai:
            conversation = oai.conversations.create()
            print(f"  ✅ Conversation created: {conversation.id}")

            agent_ref = {
                "agent_reference": {
                    "name": "diagnostic-fabric-agent",
                    "type": "agent_reference",
                }
            }

            print("  ⏳ Sending query to Fabric agent (this may take 30-60s)...")
            response = oai.responses.create(
                conversation=conversation.id,
                input="Show all expense records from the data source.",
                extra_body=agent_ref,
                tool_choice="required",
            )

            if getattr(response, "error", None):
                print(f"  ❌ Agent error: {response.error}")
            else:
                output_text = getattr(response, "output_text", "")
                output_items = getattr(response, "output", []) or []
                print(f"  ✅ Agent responded!")
                print(f"  Output items: {len(output_items)}")
                for item in output_items:
                    item_type = getattr(item, "type", "unknown")
                    print(f"    - {item_type}: {str(item)[:200]}")
                if output_text:
                    print(f"  Text: {output_text[:500]}")

            # Clean up
            oai.conversations.delete(conversation_id=conversation.id)
            print("  ✅ Conversation cleaned up")

    except Exception as e:
        print(f"  ❌ Fabric agent call failed: {e}")
        print()
        print("  This is your 424 error. The connection between Foundry and Fabric is broken.")
        print("  Possible fixes:")
        print("    1. In Fabric portal, test your Data Agent chat directly")
        print("    2. Delete and re-create the connection in Foundry")
        print("    3. Make sure the Data Agent is PUBLISHED (not Draft)")
        print("    4. Check Fabric capacity is active and not paused")

    finally:
        # Clean up agent version
        try:
            with AIProjectClient(endpoint=PROJECT_ENDPOINT, credential=credential) as cleanup:
                cleanup.agents.delete_version(
                    agent_name="diagnostic-fabric-agent",
                    agent_version=version.version,
                )
                print("  ✅ Agent version cleaned up")
        except Exception:
            pass

    print(f"\n{'='*60}")
    print("  DIAGNOSTIC COMPLETE")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    test()
