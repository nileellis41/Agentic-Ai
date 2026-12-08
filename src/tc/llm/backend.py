"""LLM backends: temperature 0, pinned model and revision, every completion cached (rules 3, 4)."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from pydantic import BaseModel

from tc.data.cache import DiskCache, cache_key

Message = dict[str, str]
LLM_SOURCE = "llm"
LLM_ENDPOINT = "chat"


class Completion(BaseModel):
    text: str
    input_tokens: int
    output_tokens: int
    finish_reason: str | None = None  # "length" means the reply was cut off
    model_version: str | None = None  # the pinned model and revision that produced this reply
    # Prompt-cache tokens, billed apart from input_tokens. Zero when caching is off.
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0


class ModelMismatchError(RuntimeError):
    """The endpoint answered with a different model than the one pinned in config."""


class Backend(Protocol):
    @property
    def model(self) -> str: ...

    def complete(self, messages: list[Message]) -> Completion: ...


def prompt_hash(messages: list[Message]) -> str:
    blob = json.dumps(messages, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class OpenAICompatBackend:
    """An OpenAI-style chat endpoint, which is what vLLM serves. HTTP errors raise; no fallback."""

    client: httpx.Client
    base_url: str
    model: str
    timeout_s: float
    revision: str
    seed: int
    max_output_tokens: int
    api_key: str | None = None  # Bearer token (OpenRouter); a local vLLM needs none
    # OpenRouter routing: one provider at one quantization, no fallback (rule 6: no fallback
    # model or host). Part of the pin: another host's weights are another model.
    route_provider: str | None = None
    route_quantization: str | None = None
    # False only for a host that ignores some sent parameter (Amazon Bedrock has no seed); the
    # pin then says so, so such outputs never share a cache entry with seeded ones.
    require_parameters: bool = True
    max_retries: int = 4
    sleep: Callable[[float], None] = time.sleep

    @property
    def pin(self) -> str:
        """Everything that changes the output, so a change can never replay an old cache entry."""
        route = (f"|route={self.route_provider}/{self.route_quantization}"
                 if self.route_provider else "")
        if not self.require_parameters:
            route += "|params-not-required"
        return (f"{self.model}@{self.revision}|seed={self.seed}|max={self.max_output_tokens}"
                f"{route}")

    def _body(self, messages: list[Message]) -> dict:
        body: dict = {
            "model": self.model, "messages": messages, "temperature": 0,
            "seed": self.seed, "max_tokens": self.max_output_tokens,
        }
        if self.route_provider:
            body["provider"] = {
                "order": [self.route_provider], "allow_fallbacks": False,
                "require_parameters": self.require_parameters,
                **({"quantizations": [self.route_quantization]}
                   if self.route_quantization else {}),
            }
        return body

    def complete(self, messages: list[Message]) -> Completion:
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        for attempt in range(self.max_retries + 1):
            resp = self.client.post(url, json=self._body(messages), headers=headers,
                                    timeout=self.timeout_s)
            if resp.status_code not in RETRYABLE_STATUSES or attempt == self.max_retries:
                break
            self.sleep(float(resp.headers.get("retry-after", 2**attempt)))
        if resp.is_error:
            raise httpx.HTTPStatusError(f"{resp.status_code} from {url}: {resp.text[:500]}",
                                        request=resp.request, response=resp)
        body = resp.json()
        if "error" in body:  # OpenRouter can return 200 with an error object
            raise httpx.HTTPStatusError(f"error from {url}: {str(body['error'])[:500]}",
                                        request=resp.request, response=resp)
        if body["model"] != self.model:
            raise ModelMismatchError(f"pinned {self.model}, endpoint served {body['model']}")
        choice = body["choices"][0]
        return Completion(
            # None when a reasoning model (gpt-oss on vLLM) spends the whole token limit on
            # reasoning: an empty reply, recorded as an invalid answer (not_json), finish "length".
            text=choice["message"]["content"] or "",
            input_tokens=body["usage"]["prompt_tokens"],
            output_tokens=body["usage"]["completion_tokens"],
            finish_reason=choice["finish_reason"],
            model_version=f"{self.model}@{self.revision}",
        )


RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504, 529})
_ANTHROPIC_FINISH = {"max_tokens": "length", "refusal": "refusal"}


@dataclass(frozen=True)
class AnthropicBackend:
    """Claude Messages API over httpx, with no SDK dependency (rule 10) and no fallback model.

    Temperature 0 needs a model below Claude 4.7 on API version 2023-06-01: later models and later
    versions return a 400 for any sampling parameter. Thinking stays off, since it would restrict
    temperature. The API has no seed, and these models have no dated snapshot id, so `revision`
    records the API version and the alias is the closest pin available.
    """

    client: httpx.Client
    base_url: str
    model: str
    timeout_s: float
    revision: str
    api_version: str
    api_key: str
    max_output_tokens: int
    max_retries: int = 4
    sleep: Callable[[float], None] = time.sleep
    prompt_cache: bool = False  # mark the request prefix for caching; does not change outputs

    @property
    def pin(self) -> str:
        return (
            f"{self.model}@{self.revision}|api={self.api_version}|temperature=0"
            f"|max={self.max_output_tokens}"
        )

    def _post(self, body: dict) -> httpx.Response:
        headers = {"x-api-key": self.api_key, "anthropic-version": self.api_version}
        url = f"{self.base_url.rstrip('/')}/v1/messages"
        for attempt in range(self.max_retries + 1):
            resp = self.client.post(url, json=body, headers=headers, timeout=self.timeout_s)
            if resp.status_code not in RETRYABLE_STATUSES or attempt == self.max_retries:
                break
            self.sleep(float(resp.headers.get("retry-after", 2**attempt)))
        if resp.is_error:  # keep the API's reason (e.g. billing, bad request) in the error
            raise httpx.HTTPStatusError(
                f"{resp.status_code} from {url}: {resp.text[:500]}",
                request=resp.request, response=resp,
            )
        return resp

    def complete(self, messages: list[Message]) -> Completion:
        body = {
            "model": self.model, "max_tokens": self.max_output_tokens, "temperature": 0,
            "system": "\n\n".join(m["content"] for m in messages if m["role"] == "system"),
            "messages": [m for m in messages if m["role"] != "system"],
        }
        if not body["system"]:
            del body["system"]
        if self.prompt_cache:
            body["cache_control"] = {"type": "ephemeral"}
        reply = self._post(body).json()
        if reply["model"] != self.model:
            raise ModelMismatchError(f"pinned {self.model}, endpoint served {reply['model']}")
        stop = reply["stop_reason"]
        return Completion(
            text="".join(b["text"] for b in reply["content"] if b["type"] == "text"),
            input_tokens=reply["usage"]["input_tokens"],
            output_tokens=reply["usage"]["output_tokens"],
            finish_reason=_ANTHROPIC_FINISH.get(stop, stop),
            model_version=f"{self.model}@{self.revision}",
            # The API omits these fields when the request used no caching.
            cache_write_tokens=reply["usage"].get("cache_creation_input_tokens") or 0,
            cache_read_tokens=reply["usage"].get("cache_read_input_tokens") or 0,
        )


@dataclass
class CachedBackend:
    """Cache keyed by model and full conversation, so a re-run replays with zero LLM calls."""

    inner: Backend
    cache: DiskCache
    calls: int = field(default=0)
    cache_hits: int = field(default=0)
    pin: str | None = field(default=None)  # cache version; the model name alone when unset
    fresh_input_tokens: int = field(default=0)  # new calls only: cache hits cost nothing
    fresh_output_tokens: int = field(default=0)
    fresh_cache_write_tokens: int = field(default=0)
    fresh_cache_read_tokens: int = field(default=0)

    @property
    def model(self) -> str:
        return self.inner.model

    def count_prompt_tokens(self, messages: list[Message]) -> int:
        """The inner backend's token count (never cached: the limit check runs on every call,
        cache hit or not). AttributeError when the inner backend cannot count."""
        return self.inner.count_prompt_tokens(messages)  # type: ignore[attr-defined]

    def complete(self, messages: list[Message]) -> Completion:
        params = {"prompt_hash": prompt_hash(messages)}
        version = self.pin or self.model
        key = cache_key(LLM_SOURCE, LLM_ENDPOINT, version, version, params)
        hit = self.cache.get(LLM_SOURCE, key)
        if hit is not None:
            self.cache_hits += 1
            return Completion.model_validate_json(hit.body)
        completion = self.inner.complete(messages)
        self.calls += 1
        self.fresh_input_tokens += completion.input_tokens
        self.fresh_output_tokens += completion.output_tokens
        self.fresh_cache_write_tokens += completion.cache_write_tokens
        self.fresh_cache_read_tokens += completion.cache_read_tokens
        self.cache.put(
            source=LLM_SOURCE, endpoint=LLM_ENDPOINT, version=version, params=params,
            url=version, status=200, body=completion.model_dump_json(),
        )
        return completion
