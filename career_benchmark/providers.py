"""Local LLM provider adapters and hybrid profile retrieval."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Sequence

from .hybrid_rag import HybridRetriever, RagDocument

from .data import Profile


def read_api_key(env_key: str) -> str:
    value = os.getenv(env_key, "").strip()
    if value.casefold() in {"", "no-key", "your-key-here", "change-me", "sk-xxx"}:
        return ""
    return value


def retry(function, max_retries: int, label: str):
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return function()
        except Exception as exc:  # Provider SDKs expose different error types.
            last_error = exc
            if attempt >= max_retries:
                break
            time.sleep(min(2**attempt, 8))
    raise RuntimeError(
        f"{label} failed after {max_retries + 1} attempts: {last_error}"
    )


class ChatClient:
    """Call a model declared in the standalone provider configuration."""

    def __init__(
        self, providers_path: Path, model_id: str | None, max_retries: int
    ) -> None:
        entries = json.loads(providers_path.read_text(encoding="utf-8"))
        configs = {entry["id"]: entry for entry in entries}

        if model_id:
            if model_id not in configs:
                raise ValueError(f"Unknown model '{model_id}' in {providers_path}")
            config = configs[model_id]
            api_key = read_api_key(config["env_key"])
            if not api_key:
                raise RuntimeError(
                    f"Model '{model_id}' requires {config['env_key']} in .env"
                )
        else:
            config = None
            api_key = ""
            for entry in entries:
                candidate = read_api_key(entry["env_key"])
                if candidate:
                    config = entry
                    api_key = candidate
                    break
            if config is None:
                raise RuntimeError("No configured LLM API key was found")

        self.config = config
        self.api_key = api_key
        self.max_retries = max_retries
        self._client = None

    @property
    def model_id(self) -> str:
        return str(self.config["id"])

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float,
        max_tokens: int,
    ) -> str:
        provider = self.config["provider"]

        def call() -> str:
            if provider in {"openai", "openai_compatible"}:
                return self._call_openai(
                    system_prompt, user_prompt, temperature, max_tokens
                )
            if provider == "anthropic":
                return self._call_anthropic(
                    system_prompt, user_prompt, temperature, max_tokens
                )
            if provider == "google":
                return self._call_google(
                    system_prompt, user_prompt, temperature, max_tokens
                )
            raise ValueError(f"Unsupported provider type: {provider}")

        return retry(
            call, self.max_retries, f"chat request ({self.model_id})"
        )

    def _call_openai(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.config["base_url"],
            )
        kwargs: dict[str, Any] = {
            "model": self.model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
        }
        if "reasoner" not in self.model_id.casefold():
            minimum = self.config.get("min_temperature")
            if minimum is not None:
                temperature = max(temperature, float(minimum))
            kwargs["temperature"] = temperature
        extra_body = self.config.get("extra_body")
        if extra_body:
            kwargs["extra_body"] = dict(extra_body)
        response = self._client.chat.completions.create(**kwargs)
        return response.choices[0].message.content or ""

    def _call_anthropic(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic(api_key=self.api_key)
        response = self._client.messages.create(
            model=self.model_id,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.content[0].text if response.content else ""

    def _call_google(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
    ) -> str:
        from google import genai
        from google.genai import types

        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        config: dict[str, Any] = {
            "system_instruction": system_prompt,
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }
        thinking_level = self.config.get("thinking_level")
        if thinking_level:
            config["thinking_config"] = types.ThinkingConfig(
                thinking_level=str(thinking_level)
            )
        response = self._client.models.generate_content(
            model=self.model_id,
            contents=user_prompt,
            config=types.GenerateContentConfig(**config),
        )
        return response.text or ""


class ProfileHybridRetriever:
    """Map the fixed profile corpus onto the local hybrid retrieval pipeline."""

    def __init__(
        self,
        profiles: Sequence[Profile],
        *,
        embedding_model: str,
        reranker_model: str,
        index_path: Path,
        device: str,
        embedding_batch_size: int,
        embedding_max_length: int,
        reranker_batch_size: int,
        reranker_max_length: int,
        bm25_k: int,
        hnsw_k: int,
        rerank_k: int,
        rrf_k: int,
        hnsw_m: int,
        hnsw_ef_construction: int,
        hnsw_ef_search: int,
    ) -> None:
        documents = [
            RagDocument(
                document_id=f"profile:{int(profile.profile_id[1:])}",
                text=profile.rag_text,
                metadata={
                    "source_type": "profile",
                    "source_id": profile.profile_id,
                    "title": f"Career profile {profile.profile_id}",
                },
            )
            for profile in profiles
        ]
        self._profiles = {
            document.document_id: profile
            for document, profile in zip(documents, profiles)
        }
        self._retriever = HybridRetriever(
            documents,
            embedding_model=embedding_model,
            reranker_model=reranker_model,
            index_path=index_path,
            device=device,
            embedding_batch_size=embedding_batch_size,
            embedding_max_length=embedding_max_length,
            reranker_batch_size=reranker_batch_size,
            reranker_max_length=reranker_max_length,
            bm25_k=bm25_k,
            hnsw_k=hnsw_k,
            rerank_k=rerank_k,
            rrf_k=rrf_k,
            hnsw_m=hnsw_m,
            hnsw_ef_construction=hnsw_ef_construction,
            hnsw_ef_search=hnsw_ef_search,
        )

    def warm(self) -> None:
        self._retriever.warm()

    def retrieve(
        self, query: str, candidate_k: int
    ) -> list[tuple[Profile, float]]:
        results = self._retriever.retrieve(query, candidate_k)
        return [
            (self._profiles[document.document_id], score)
            for document, score in results
        ]
