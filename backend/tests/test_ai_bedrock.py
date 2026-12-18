"""kb.bedrock against a fake Converse client."""
import pytest
from botocore.exceptions import ClientError

from kb import bedrock, clients

SCHEMA = {"type": "object", "required": ["a"], "properties": {"a": {"type": "integer"}}}


def _tool(data, stop="tool_use"):
    return {"stopReason": stop, "usage": {"inputTokens": 1, "outputTokens": 1},
            "output": {"message": {"content": [{"reasoningContent": {}}, {"toolUse": {"name": "output", "input": data}}]}}}


def _invalid(message):
    return ClientError({"Error": {"Code": "ValidationException", "Message": message}}, "Converse")


class Fake:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def converse(self, **kw):
        self.calls.append(kw)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("BEDROCK_MODEL_ID", "some-model")
    monkeypatch.setattr(bedrock, "_unsupported", set())

    def install(*replies):
        f = Fake(*replies)
        monkeypatch.setattr(clients, "bedrock_runtime", lambda: f)
        return f
    return install


def test_forced_tool_request(fake):
    f = fake(_tool({"a": 1}))
    assert bedrock.ask_json("sys", "user", SCHEMA, 100) == {"a": 1}
    kw = f.calls[0]
    assert kw["modelId"] == "some-model" and kw["inferenceConfig"] == {"maxTokens": 100, "temperature": 0}
    assert kw["toolConfig"]["toolChoice"] == {"tool": {"name": "output"}}


def test_retries_once_then_raises(fake):
    f = fake(_tool({}), _tool({"a": 2}))
    assert bedrock.ask_json("s", "u", SCHEMA) == {"a": 2} and len(f.calls) == 2
    f = fake(RuntimeError("x"), RuntimeError("y"))
    with pytest.raises(RuntimeError, match="failed twice"):
        bedrock.ask_json("s", "u", SCHEMA)
    assert len(f.calls) == 2


def test_cut_off_answer_gets_more_room(fake):
    f = fake(_tool({"a": 1}, stop="max_tokens"), _tool({"a": 3}))
    assert bedrock.ask_json("s", "u", SCHEMA, 100) == {"a": 3}
    assert f.calls[1]["inferenceConfig"]["maxTokens"] == 200


def test_adapts_to_models_without_temperature_or_forced_tools(fake):
    f = fake(_invalid("`temperature` is deprecated for this model."),
             _invalid('tool_choice: type "tool" and "any" are not supported for this model.'), _tool({"a": 1}),
             _tool({"a": 2}))
    assert bedrock.ask_json("s", "u", SCHEMA) == {"a": 1}
    assert bedrock.ask_json("s", "u", SCHEMA) == {"a": 2} and len(f.calls) == 4   # remembered
    last = f.calls[-1]
    assert "temperature" not in last["inferenceConfig"] and last["toolConfig"]["toolChoice"] == {"auto": {}}
    assert "`output` tool" in last["system"][0]["text"]


def test_other_validation_errors_are_not_swallowed(fake):
    fake(_invalid("bad model id"), _invalid("bad model id"))
    with pytest.raises(RuntimeError, match="bad model id"):
        bedrock.ask_json("s", "u", SCHEMA)


def test_ask_text(fake):
    f = fake({"stopReason": "end_turn", "output": {"message": {"content": [{"text": " hi "}]}}})
    assert bedrock.ask_text("s", "u") == "hi" and "toolConfig" not in f.calls[0]
