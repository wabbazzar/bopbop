"""Wire formats shared by the native CLI, tool console and household bridge.

Callers own permissions, prompts and transport. This module never runs tools.
"""
import json
import os


def provider():
    name = os.getenv("BOPBOP_LOCAL_PROVIDER", "ollama")
    if name not in ("ollama", "openai"):
        raise ValueError("Expected an ollama or openai local provider")
    return name


def endpoint(*, household=False):
    if provider() == "openai":
        port = int(os.getenv("BOPBOP_OPENAI_PORT", "1234"))
        if not 1 <= port <= 65535:
            raise ValueError("Invalid local model port")
        return f"http://127.0.0.1:{port}/v1/chat/completions"
    host = "http://127.0.0.1:11434"
    if not household:
        host = os.getenv("BOPBOP_OLLAMA_HOST", host)
    return host.rstrip("/") + "/api/chat"


def _messages(history):
    # Native history stores tool results in call order, including explicit /call.
    pending = []
    for index, item in enumerate(history):
        msg = {"role": item["role"], "content": item.get("content", "")}
        if item.get("images"):
            msg["content"] = [{"type": "text", "text": msg["content"]}] + [
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image}}
                for image in item["images"]
            ]
        if item.get("tool_calls"):
            msg["tool_calls"] = []
            for n, call in enumerate(item["tool_calls"]):
                fn = call["function"]
                key = call.get("id") or f"call_{index}_{n}"
                pending.append(key)
                msg["tool_calls"].append({
                    "id": key, "type": "function",
                    "function": {"name": fn["name"], "arguments": json.dumps(fn["arguments"])},
                })
        if msg["role"] == "tool":
            if not pending:
                raise ValueError("Tool result without a matching call")
            msg["tool_call_id"] = pending.pop(0)
        yield msg


def payload(*, model, messages, context, maximum, temperature=0, tools=None,
            schema=None, thinking=False, keep_alive=None, stream=False):
    if provider() == "ollama":
        body = {
            "model": model, "messages": messages, "stream": stream, "think": thinking,
            "options": {"num_ctx": context, "num_predict": maximum, "temperature": temperature},
        }
        if tools is not None:
            body["tools"] = tools
        if schema:
            body["format"] = schema
        if keep_alive:
            body["keep_alive"] = keep_alive
        return body
    # Buffer complete function arguments before offering a call to the engine.
    body = {"model": model, "messages": list(_messages(messages)), "stream": False,
            "temperature": temperature, "max_tokens": maximum}
    if tools:
        body["tools"] = tools
    if schema:
        body["response_format"] = {
            "type": "json_schema", "json_schema": {"name": "response", "schema": schema}
        }
    return body


def normalize(reply, *, allow_tools=False):
    if provider() == "ollama":
        return reply
    try:
        choice = reply["choices"][0]
        reason = choice["finish_reason"]
        if reason not in ("stop", "tool_calls", "length"):
            raise ValueError("Incomplete local model reply")
        raw = choice["message"]
        message = {"content": raw.get("content") or ""}
        if not isinstance(message["content"], str):
            raise ValueError("Invalid model content")
        if reason == "tool_calls" and not raw.get("tool_calls"):
            raise ValueError("Missing tool calls")
        if raw.get("tool_calls") and reason != "length":
            if not allow_tools or reason != "tool_calls":
                raise ValueError("Unexpected tool calls")
            calls = []
            for call in raw["tool_calls"]:
                fn = call["function"]
                args = json.loads(fn["arguments"])
                if (call["type"] != "function" or not isinstance(fn["name"], str)
                        or not isinstance(args, dict) or not isinstance(call["id"], str)):
                    raise ValueError("Invalid function call")
                calls.append({"id": call["id"], "function": {"name": fn["name"], "arguments": args}})
            message["tool_calls"] = calls
        usage = reply.get("usage") or {}
        return {"message": message, "done": True, "done_reason": reason,
                "prompt_eval_count": usage.get("prompt_tokens"),
                "eval_count": usage.get("completion_tokens")}
    except (KeyError, IndexError, AttributeError, TypeError) as exc:
        raise ValueError("Malformed local model reply") from exc


def events(response, *, allow_tools):
    if provider() == "ollama":
        for line in response:
            yield json.loads(line)
    else:
        raw = response.read(4_194_305)
        if len(raw) > 4_194_304:
            raise ValueError("Model response too large")
        yield normalize(json.loads(raw), allow_tools=allow_tools)
