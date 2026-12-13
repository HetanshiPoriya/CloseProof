"""The only place a model is ever called, and the shortest leash in the
project.

What the model may do: suggest a better-worded sentence template for a
reason code. What it may not do: produce a number, a fact id, or a
decision. Every answer is checked by `wording.template_error` before it
is used, and a template containing a single digit is thrown away.

Everything else about the call is pinned so a run can be repeated:
temperature zero, a fixed prompt, and a cache keyed on the prompt. With
no provider configured - the default - nothing is called at all and the
hand-written templates are used, which is why the pipeline has no
dependency on a model being reachable.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .wording import FIELDS, TEMPLATES, template_error

PROVIDERS = ("none", "anthropic", "fake")
DEFAULT_MODEL = "claude-haiku-5-5"
ENDPOINT = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
TIMEOUT_SECONDS = 20.0

PROMPT = """You are helping an accounting tool word its explanations.

For each reason code below, write one sentence a shop owner would
understand, explaining why a bank transfer differs from what their books
expected.

Rules you must follow exactly:
- Use only these placeholders, in braces: {fields}. Code fills them in.
- Never write a digit, a number in words, an amount, a date or an id.
- One sentence per code, under 300 characters.
- Reply with a JSON object only: the code as the key, the sentence as the
  value. No other text.

Codes: {codes}
"""


@dataclass
class LLMUse:
    """What the model was asked, and what came of it. For the audit log."""

    kind: str
    model: str
    prompt_sha256: str
    cached: bool
    accepted: list[str] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)
    error: str = ""

    def to_json(self) -> dict:
        return {
            "kind": self.kind,
            "model": self.model,
            "prompt_sha256": self.prompt_sha256,
            "cached": self.cached,
            "accepted": list(self.accepted),
            "rejected": dict(self.rejected),
            "error": self.error,
        }


class LLM:
    """A deliberately small adapter."""

    def __init__(
        self,
        provider: str = "none",
        model: str = DEFAULT_MODEL,
        cache_path: str | Path | None = None,
        api_key: str | None = None,
    ) -> None:
        if provider not in PROVIDERS:
            raise ValueError(
                f"unknown LLM provider {provider!r}; pick one of {PROVIDERS}"
            )
        self.provider = provider
        self.model = model
        self.cache_path = Path(cache_path) if cache_path else None
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self.uses: list[LLMUse] = []
        self._cache: dict[str, str] = self._read_cache()

    # ------------------------------------------------------------- factory

    @classmethod
    def from_env(cls, cache_path: str | Path | None = None) -> "LLM":
        provider = os.environ.get("CLOSEPROOF_LLM", "none").strip() or "none"
        if provider == "anthropic" and not os.environ.get("ANTHROPIC_API_KEY"):
            provider = "none"
        return cls(
            provider=provider,
            model=os.environ.get("CLOSEPROOF_LLM_MODEL", DEFAULT_MODEL),
            cache_path=cache_path,
        )

    @property
    def enabled(self) -> bool:
        return self.provider != "none"

    # --------------------------------------------------------------- cache

    def _read_cache(self) -> dict[str, str]:
        if not self.cache_path or not self.cache_path.exists():
            return {}
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}

    def _write_cache(self) -> None:
        if not self.cache_path:
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self._cache, indent=2, sort_keys=True), encoding="utf-8"
        )

    # ----------------------------------------------------------------- api

    def templates(self, codes: list[str] | None = None) -> dict[str, str]:
        """Better wording for these reason codes, where it passes the check.

        Anything that fails goes in `uses[...].rejected` and the default
        template is kept, so a bad answer costs nothing but a log line.
        """
        wanted = sorted(set(codes or TEMPLATES))
        if not self.enabled or not wanted:
            return {}
        prompt = PROMPT.format(
            fields=", ".join("{" + name + "}" for name in FIELDS),
            codes=", ".join(wanted),
        )
        digest = hashlib.sha256(
            f"{self.model}\n{prompt}".encode("utf-8")
        ).hexdigest()
        use = LLMUse("wording", self.model, digest, cached=digest in self._cache)

        if use.cached:
            raw = self._cache[digest]
        else:
            try:
                raw = self._ask(prompt)
            except Exception as problem:         # a model is never load-bearing
                use.error = f"{type(problem).__name__}: {problem}"
                self.uses.append(use)
                return {}
            self._cache[digest] = raw
            self._write_cache()

        self.uses.append(use)
        return self._accept(raw, wanted, use)

    def ask(self, prompt: str, purpose: str = "qa") -> str:
        """One cached, temperature-zero answer, as plain text.

        The Q&A uses this to have a sentence reworded. Nothing here
        decides anything: the caller checks the answer before showing it,
        and a model that is off or unreachable simply returns nothing.
        """
        if not self.enabled:
            return ""
        digest = hashlib.sha256(
            f"{self.model}\n{prompt}".encode("utf-8")
        ).hexdigest()
        use = LLMUse(purpose, self.model, digest, cached=digest in self._cache)
        if use.cached:
            self.uses.append(use)
            return self._cache[digest]
        try:
            raw = self._ask(prompt)
        except Exception as problem:             # a model is never load-bearing
            use.error = f"{type(problem).__name__}: {problem}"
            self.uses.append(use)
            return ""
        self._cache[digest] = raw
        self._write_cache()
        self.uses.append(use)
        return raw

    def _accept(self, raw: str, wanted: list[str], use: LLMUse) -> dict[str, str]:
        try:
            answer = json.loads(raw)
        except ValueError:
            use.error = "the answer was not JSON"
            return {}
        if not isinstance(answer, dict):
            use.error = "the answer was not a JSON object"
            return {}
        good: dict[str, str] = {}
        for code in wanted:
            text = answer.get(code)
            if text is None:
                continue
            problem = template_error(code, text if isinstance(text, str) else "")
            if problem:
                use.rejected[code] = problem
                continue
            good[code] = str(text).strip()
            use.accepted.append(code)
        return good

    # ----------------------------------------------------------- providers

    def _ask(self, prompt: str) -> str:
        if self.provider == "fake":
            return self._fake(prompt)
        return self._anthropic(prompt)

    def _fake(self, prompt: str) -> str:   # used by the tests
        raise NotImplementedError("FakeLLM overrides _fake")

    def _anthropic(self, prompt: str) -> str:  # pragma: no cover - needs a key
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        body = json.dumps(
            {
                "model": self.model,
                "max_tokens": 1500,
                "temperature": 0,
                "messages": [{"role": "user", "content": prompt}],
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            ENDPOINT,
            data=body,
            headers={
                "content-type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": API_VERSION,
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as answer:
            payload = json.loads(answer.read().decode("utf-8"))
        parts = [
            str(block.get("text", ""))
            for block in payload.get("content", [])
            if block.get("type") == "text"
        ]
        return "".join(parts).strip()


class FakeLLM(LLM):
    """A model that answers from a dictionary. The tests use it to prove
    that a bad answer is caught rather than shown."""

    def __init__(self, answer: dict[str, str] | str, **kwargs) -> None:
        super().__init__(provider="fake", **kwargs)
        self._answer = answer

    def _fake(self, prompt: str) -> str:
        if isinstance(self._answer, str):
            return self._answer
        return json.dumps(self._answer)
