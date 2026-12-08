"""Deterministic provider-neutral TRACE Gate demonstration."""

from trace_gate.runtime import RunKernel, ToolDefinition, ToolRegistry


actions = iter(
    [
        {"type": "tool_call", "tool_id": "status.read", "arguments": {"component": "document"}},
        {"type": "answer", "content": "document is draft-only"},
    ]
)

registry = ToolRegistry()
registry.register(
    ToolDefinition(
        tool_id="status.read",
        description="Read component state",
        effect="read",
        risk="green",
        handler=lambda arguments: {"component": arguments["component"], "authority": "draft-only"},
    )
)

result = RunKernel(
    run_id="RUN.EXAMPLE",
    model=lambda messages: next(actions),
    registry=registry,
    allowed_tools={"status.read"},
    verifier=lambda answer: {"passed": "draft-only" in answer},
).run([{"role": "user", "content": "What authority does the example document have?"}])

print(result)
