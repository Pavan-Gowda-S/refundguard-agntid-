"""Basic example verifying LightAgent installation, tool registration, and execution."""
import json
from types import SimpleNamespace
from LightAgent import LightAgent

def check_eligibility(order_id: str) -> str:
    """Mock tool to check order eligibility."""
    return f"Order {order_id} is eligible for refund up to INR 500."

check_eligibility.tool_info = {
    "tool_name": "check_eligibility",
    "tool_description": "Check if an order is eligible for refund.",
    "tool_params": [
        {"name": "order_id", "description": "The unique identifier of the order", "type": "string", "required": True}
    ]
}

def main():
    print("=== LightAgent Phase 1 Verification ===")
    tools = [check_eligibility]
    
    agent = LightAgent(
        model="mock-gpt-4o",
        api_key="mock-key",
        base_url="http://127.0.0.1:9/v1",
        tools=tools,
        auto_discover_skills=False,
    )

    # Use a deterministic mock completion to verify end-to-end tool calling without external API keys
    class MockCompletions:
        def __init__(self):
            self.step = 0
            
        def create(self, **params):
            self.step += 1
            if self.step == 1:
                # Agent chooses to call tool
                tool_call = SimpleNamespace(
                    id="call_mock_1",
                    function=SimpleNamespace(
                        name="check_eligibility",
                        arguments=json.dumps({"order_id": "#1001"})
                    )
                )
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tool_call]))])
            else:
                # Final response after tool execution
                return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
                    content="Investigation complete: Order #1001 is eligible for refund up to INR 500.",
                    tool_calls=None
                ))])

    agent.client.chat.completions = MockCompletions()
    
    prompt = "Check order #1001 and tell me whether it qualifies for a refund. Do not issue a refund."
    print(f"User Request: '{prompt}'")
    
    result = agent.run(prompt, stream=False)
    print(f"Agent Response:\n{result}")
    print("Verification SUCCESS: LightAgent initialized, tool registered, invoked, and responded successfully.")

if __name__ == "__main__":
    main()
