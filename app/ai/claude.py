"""
Claude (Anthropic Messages API) client — no extra SDK needed, just `requests`.

- Retries transient errors (429, 5xx, 529, connection) with increasing back-off; honours the Retry-After header.
- The fixed system prompt is cached (prompt caching): the repeated part for the same channel gets ~90% cheaper.
- Requests structured output with a JSON schema (output_config.format) and parses the result.
- Optional web search (server-side tool).
- Reports tokens, searches, cost and duration of every call to the `record` function (written to the database).

Prices (USD / million tokens) from the official pricing page: platform.claude.com/docs/en/about-claude/pricing
"""
import json
import re
import time

import requests

API_URL = "https://api.anthropic.com/v1/messages"
WEB_SEARCH_TOOL = "web_search_20260318"
WEB_SEARCH_USD = 10.0 / 1000          # per search

# model: (input, output, cache write 5 min, cache read)
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
    "claude-sonnet-5-5": (2.00, 10.00, 2.50, 0.10),
    "claude-opus-5-5": (4.00, 20.00, 5.00, 0.20),
}
HAIKU_LONG = (0.50, 2.50, 0.625, 0.05)   # Haiku 5.5: if the prompt exceeds 100k tokens

TEMP_CODES = {408, 409, 429, 500, 502, 503, 504, 529}


class AiError(RuntimeError):
    def __init__(self, message, temp=False, dashed=False):
        super().__init__(message)
        self.temp = temp
        self.dashed = dashed          # the response was cut off at the max_tokens limit


def compute_cost(model, usage):
    """Computes the USD cost from the usage field returned by the API."""
    enter = int(usage.get("input_tokens", 0) or 0)
    exit = int(usage.get("output_tokens", 0) or 0)
    write = int(usage.get("cache_creation_input_tokens", 0) or 0)
    read = int(usage.get("cache_read_input_tokens", 0) or 0)
    search = int((usage.get("server_tool_use") or {}).get("web_search_requests", 0) or 0)
    f = PRICES.get(model)
    if f is None:                                      # unknown model: stay on the safe side with the most expensive Sonnet price
        f = PRICES["claude-sonnet-5-5"]
    if model.startswith("claude-haiku-5-5") and enter + write + read > 100_000:
        f = HAIKU_LONG
    usd = (enter * f[0] + exit * f[1] + write * f[2] + read * f[3]) / 1e6 + search * WEB_SEARCH_USD
    return {"input": enter, "output": exit, "cache_write": write, "cache_reading": read, "search": search,
            "cost_usd": round(usd, 6)}


def extract_json(text):
    """Extracts the JSON object from the model output (even with a code block or surrounding text)."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        head, last = text.find("{"), text.rfind("}")
        if head >= 0 and last > head:
            return json.loads(text[head:last + 1])
        raise


class Claude:
    def __init__(self, key, version="2023-06-01", session=None, time_out=240, max_attempt=5, sleep=time.sleep):
        if not key:
            raise AiError("ANTHROPIC_API_KEY is not set (.env).", temp=False)
        self.key, self.version = key, version
        self.session = session or requests.Session()
        self.time_out, self.max_attempt, self.sleep = time_out, max_attempt, sleep

    def _request(self, body):
        titles = {"x-api-key": self.key, "anthropic-version": self.version, "content-type": "application/json"}
        last_error = None
        for attempt in range(1, self.max_attempt + 1):
            try:
                r = self.session.post(API_URL, headers=titles, data=json.dumps(body), timeout=self.time_out)
            except requests.RequestException as e:
                last_error = AiError(f"Connection error: {e}", temp=True)
            else:
                if r.status_code == 200:
                    return r.json()
                try:
                    detail = r.json().get("error", {}).get("message", r.text[:300])
                except ValueError:
                    detail = r.text[:300]
                if r.status_code not in TEMP_CODES:
                    raise AiError(f"Claude API {r.status_code}: {detail}", temp=False)
                last_error = AiError(f"Claude API {r.status_code}: {detail}", temp=True)
                wait = r.headers.get("retry-after")
                if wait and str(wait).replace(".", "", 1).isdigit():
                    self.sleep(min(60.0, float(wait)))
                    continue
            if attempt < self.max_attempt:
                self.sleep(min(30.0, 2 ** attempt))
        raise last_error

    def call(self, step, model, system, message, schema=None, max_tokens=4000, effort=None, web_search=0, record=None, cache=True,
              thinking=True):
        """A single model call. Returns: {"text", "json", "cost", "duration_sec", "model"}."""
        body = {
            "model": model,
            "max_tokens": max_tokens,
            # writing to the cache costs 25% more: only enable it if the same system prompt will be reused within a few minutes
            "system": [{"type": "text", "text": system, **({"cache_control": {"type": "ephemeral"}} if cache else {})}],
            "messages": [{"role": "user", "content": message}],
        }
        output_setting = {}
        if schema is not None:
            output_setting["format"] = {"type": "json_schema", "schema": schema}
        if effort:
            output_setting["effort"] = effort
        if output_setting:
            body["output_config"] = output_setting
        # Thinking can be turned off: Haiku 5.5 allows disabling thinking at "high" effort and below.
        # With structured output the model writes its plan into the first JSON fields; long hidden thinking
        # was ~80% of the script cost.
        if not thinking and model.startswith(("claude-haiku-5-5", "claude-opus-5")) and effort not in ("xhigh", "max"):
            body["thinking"] = {"type": "disabled"}
        if web_search:
            body["tools"] = [{"type": WEB_SEARCH_TOOL, "name": "web_search", "max_uses": int(web_search)}]
        t0 = time.perf_counter()
        try:
            response = self._request(body)
        except AiError as e:
            if record:
                record({"provider": "anthropic", "step": step, "model": model, "success": 0, "error": str(e)[:1000],
                       "duration_sec": round(time.perf_counter() - t0, 2)})
            raise
        duration = round(time.perf_counter() - t0, 2)
        m = compute_cost(model, response.get("usage") or {})
        if record:
            record({"provider": "anthropic", "step": step, "model": model, "duration_sec": duration, **m})
        # only the text blocks after the last tool result are the final answer (web search may produce intermediate text)
        blocks = response.get("content") or []
        last_tool = max([i for i, b in enumerate(blocks) if b.get("type", "").endswith("tool_result")], default=-1)
        text = "".join(b.get("text", "") for b in blocks[last_tool + 1:] if b.get("type") == "text")
        if response.get("stop_reason") == "max_tokens":
            thinking = sum(1 for b in blocks if b.get("type") in ("thinking", "redacted_thinking"))
            raise AiError(f"{step}: response cut off at the token limit (max_tokens={max_tokens}, {model}, "
                           f"text {len(text)} chars, thinking block {thinking}).", temp=False, dashed=True)
        if response.get("stop_reason") == "refusal":
            raise AiError(f"{step}: the model refused to answer this request.", temp=False)
        result = {"text": text, "json": None, "cost": m, "duration_sec": duration, "model": model}
        if schema is not None:
            try:
                result["json"] = extract_json(text)
            except (json.JSONDecodeError, ValueError) as e:
                raise AiError(f"{step}: the model did not return valid JSON ({e}).", temp=True) from e
        return result
