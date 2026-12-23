"""A second local protocol must run the existing agent and expose only allowed tools."""
import io
import json

import pytest

from test_cli_tools import local
import bopbop_inference as inference
import bopbop_suggestions as suggestions


def completion(message, reason="stop"):
    return {"choices": [{"message": message, "finish_reason": reason}],
            "usage": {"prompt_tokens": 23, "completion_tokens": 8}}


def test_local_chat_tool_round_trip(local, tmp_path, monkeypatch):
    monkeypatch.setenv("BOPBOP_LOCAL_PROVIDER", "openai")
    monkeypatch.setenv("BOPBOP_OPENAI_PORT", "8012")
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "note.txt").write_text("fixture contents")
    seen = []

    def post(request, timeout):
        assert request.full_url == "http://127.0.0.1:8012/v1/chat/completions"
        body = json.loads(request.data)
        seen.append(body)
        assert body["model"] == "custom-model"
        assert "options" not in body and "think" not in body
        assert "read_file" in {tool["function"]["name"] for tool in body["tools"]}
        if len(seen) == 1:
            reply = completion({"tool_calls": [{
                "id": "abc", "type": "function",
                "function": {"name": "read_file", "arguments": '{"path":"note.txt"}'},
            }]}, "tool_calls")
        else:
            call, result = body["messages"][-2:]
            assert call["tool_calls"][0]["id"] == result["tool_call_id"] == "abc"
            assert "fixture contents" in result["content"]
            reply = completion({"content": "finished"})
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(local.urllib.request, "urlopen", post)
    messages = [{"role": "system", "content": "fixture"}, {"role": "user", "content": "read it"}]
    answer, stats = local.turn("custom-model", messages, tmp_path, 8192, local.Display(False))
    assert answer == "finished"
    assert stats.tool_calls == 1 and stats.input_tokens == 46
    assert len(seen) == 2


def test_structured_suggestions_have_no_tools(monkeypatch):
    monkeypatch.setenv("BOPBOP_LOCAL_PROVIDER", "openai")

    def post(request, timeout):
        body = json.loads(request.data)
        assert body["response_format"]["json_schema"]["schema"] == {"type": "object"}
        assert "tools" not in body
        return io.BytesIO(json.dumps(completion({"content": '{"candidates":[]}'})).encode())

    monkeypatch.setattr(suggestions.urllib.request, "urlopen", post)
    assert suggestions._request("custom", [], {"type": "object"}, 4096) == {"candidates": []}


def test_invalid_provider_and_partial_tool_calls_fail_closed(monkeypatch):
    monkeypatch.setenv("BOPBOP_LOCAL_PROVIDER", "unknown")
    with pytest.raises(ValueError):
        inference.endpoint()
    monkeypatch.setenv("BOPBOP_LOCAL_PROVIDER", "openai")
    partial = {"tool_calls": [{"type": "function", "id": "x",
                               "function": {"name": "run_command", "arguments": "{"}}]}
    assert "tool_calls" not in inference.normalize(completion(partial, "length"), allow_tools=True)["message"]
    for allowed in (True, False):
        with pytest.raises(ValueError):
            inference.normalize(completion(partial, "tool_calls"), allow_tools=allowed)


def test_cli_selects_local_protocol_and_model(tmp_path):
    import os
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from test_cli_tools import ROOT

    requests = []

    class Fixture(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(completion({"content": "fixture answer"})).encode())

    with HTTPServer(("127.0.0.1", 0), Fixture) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path),
                   "BOPBOP_OPENAI_PORT": str(server.server_port),
                   "BOPBOP_LOCAL_MODEL": "configured", "BOPBOP_LOCAL_PROVIDER": "openai"}
            for options in ([], ["--model", "override", "--provider", "openai"]):
                run = subprocess.run([str(ROOT / "bin/bopbop"), "local", *options, "hello"],
                                     env=env, cwd=tmp_path, capture_output=True, text=True,
                                     timeout=10, check=True)
                assert "fixture answer" in run.stdout
        finally:
            server.shutdown()
            thread.join()
    assert [body["model"] for _, body in requests] == ["configured", "override"]
    for path, body in requests:
        assert path == "/v1/chat/completions"
        prompt = body["messages"][0]["content"]
        assert json.loads(prompt.splitlines()[-1])["provider"] == "openai"
