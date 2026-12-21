"""Optional handover prioritization. Only generated IDs and integer counts leave the process."""
import http.client
import json
import os
import re

QUESTIONS = {
    "integration": "Which integration test exercises the interaction between this module and its callers?",
    "compatibility": "How would you check that existing callers still work after an interface change?",
    "rollback": "If a caller fails after deployment, how would you roll back this change?",
}
PROVIDERS = {"ollama": "Local model", "claude": "Claude", "gemini": "Gemini", "openai": "OpenAI"}


def _request(provider, model, prompt, schema, allow_remote):
    headers = {"Content-Type": "application/json"}
    messages = [{"role": "user", "content": prompt}]
    if provider == "ollama":
        if "cloud" in model.lower():
            raise ValueError("Choose an installed local model")
        body = {"model": model, "stream": False, "format": schema, "prompt": prompt,
                "options": {"temperature": 0, "num_predict": 100}}
        return http.client.HTTPConnection("127.0.0.1", 11434, timeout=45), "/api/generate", headers, body
    if not allow_remote:
        raise ValueError("Remote review requires explicit consent")
    if provider == "claude":
        host, path = "api.anthropic.com", "/v1/messages"
        headers.update({"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"})
        body = {"model": model, "max_tokens": 256, "messages": messages}
    elif provider == "gemini":
        host, path = "generativelanguage.googleapis.com", "/v1beta/models/" + model + ":generateContent"
        headers["x-goog-api-key"] = os.environ["GEMINI_API_KEY"]
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": 1024}}
    elif provider == "openai":
        host, path = "api.openai.com", "/v1/chat/completions"
        headers["Authorization"] = "Bearer " + os.environ["OPENAI_API_KEY"]
        body = {"model": model, "messages": messages, "max_completion_tokens": 1024,
                "response_format": {"type": "json_object"}}
    else:
        raise ValueError("Unsupported provider")
    return http.client.HTTPSConnection(host, timeout=45), path, headers, body


def _result(provider, data):
    if provider == "ollama" and data.get("done") is True:
        return data["response"]
    if provider == "claude" and data["stop_reason"] == "end_turn":
        return data["content"][-1]["text"]
    if provider == "gemini" and data["candidates"][0]["finishReason"] == "STOP":
        return data["candidates"][0]["content"]["parts"][-1]["text"]
    if provider == "openai" and data["choices"][0]["finish_reason"] == "stop":
        return data["choices"][0]["message"]["content"]
    raise ValueError("Incomplete model response")


def choose(provider, model, rows, allow_remote=False):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,99}", model):
        raise ValueError("Invalid model")
    if not rows:
        return []
    facts = [{"id": "E%d" % (i + 1), "importers": int(r["importers"]),
              "test_importers": int(r["test_importers"])} for i, r in enumerate(rows)]
    ids = [r["id"] for r in facts]
    schema = {"type": "object", "properties": {
        "citation": {"type": "string", "enum": ids},
        "topic": {"type": "string", "enum": list(QUESTIONS)}},
        "required": ["citation", "topic"], "additionalProperties": False}
    prompt = ('Prioritize one module for handover. Favor many callers and few direct test importers. '
              'Return only JSON with keys "citation" (one supplied id) and "topic" '
              '(integration, compatibility or rollback). ' + json.dumps(facts))
    conn, path, headers, body = _request(provider, model, prompt, schema, allow_remote)
    try:
        conn.request("POST", path, json.dumps(body), headers)
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError("Provider unavailable")
        raw = reply.read(65537)
        if len(raw) > 65536:
            raise ValueError("Response too large")
        item = json.loads(_result(provider, json.loads(raw)))
        if set(item) != {"citation", "topic"} or item["citation"] not in ids:
            raise ValueError("Invalid choice")
        return [{"evidence_ids": [item["citation"]], "summary": QUESTIONS[item["topic"]]}]
    finally:
        conn.close()
