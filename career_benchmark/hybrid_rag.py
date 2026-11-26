"""Hybrid retrieval: BM25 + HNSW, RRF fusion, and Qwen reranking."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence


DEFAULT_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-0.6B"
DEFAULT_RERANKER_MODEL = "Qwen/Qwen3-Reranker-0.6B"
DEFAULT_QUERY_PROMPT = (
    "Instruct: Retrieve Australian construction career evidence relevant to "
    "the user's career stage, qualifications, location, constraints, and goals.\n"
    "Query: "
)
DEFAULT_RERANK_PROMPT = (
    "Judge whether the evidence answers the Australian construction career "
    "question and satisfies the user's explicit constraints, career stage, "
    "qualifications, location, and goals."
)

_TOKEN_RE = re.compile(
    r"[a-z0-9]+(?:[._+#/-][a-z0-9]+)*|[\u3400-\u4dbf\u4e00-\u9fff]+",
    re.IGNORECASE,
)
_CJK_RE = re.compile(r"^[\u3400-\u4dbf\u4e00-\u9fff]+$")
_SPLIT_RE = re.compile(r"[._+#/-]+")


@dataclass(frozen=True)
class RagDocument:
    """A retrievable text unit with a stable corpus identifier."""

    document_id: str
    text: str
    metadata: Mapping[str, str] = field(default_factory=dict)


def tokenize(text: str) -> list[str]:
    """Tokenize Latin terms and add CJK unigrams/bigrams for lexical recall."""

    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(text.casefold()):
        token = match.group(0)
        if _CJK_RE.fullmatch(token):
            characters = list(token)
            tokens.extend(characters)
            tokens.extend(
                left + right for left, right in zip(characters, characters[1:])
            )
            continue
        tokens.append(token)
        parts = [part for part in _SPLIT_RE.split(token) if part]
        if len(parts) > 1:
            tokens.extend(parts)
    return tokens


def corpus_fingerprint(documents: Sequence[RagDocument]) -> str:
    digest = hashlib.sha256(b"constructpath-rag-corpus-v1\0")
    for document in documents:
        digest.update(document.document_id.encode("utf-8"))
        digest.update(b"\0")
        digest.update(document.text.encode("utf-8"))
        digest.update(b"\0")
        digest.update(
            json.dumps(
                dict(document.metadata),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        digest.update(b"\0")
    return digest.hexdigest()


def _validate_documents(
    documents: Sequence[RagDocument],
) -> tuple[RagDocument, ...]:
    result = tuple(documents)
    identifiers = [document.document_id for document in result]
    if any(not identifier.strip() for identifier in identifiers):
        raise ValueError("RAG document IDs cannot be empty")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("RAG document IDs must be unique")
    return result


class BM25Index:
    """Small in-memory Robertson BM25 index with deterministic ranking."""

    def __init__(
        self,
        documents: Sequence[RagDocument] = (),
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        if k1 <= 0:
            raise ValueError("BM25 k1 must be positive")
        if not 0 <= b <= 1:
            raise ValueError("BM25 b must be between 0 and 1")
        self.k1 = k1
        self.b = b
        self.documents: tuple[RagDocument, ...] = ()
        self.postings: dict[str, list[tuple[int, int]]] = {}
        self.document_lengths: list[int] = []
        self.average_document_length = 1.0
        self.idf: dict[str, float] = {}
        self.set_documents(documents)

    def set_documents(self, documents: Sequence[RagDocument]) -> None:
        self.documents = _validate_documents(documents)
        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.document_lengths = []
        for index, document in enumerate(self.documents):
            terms = tokenize(document.text)
            frequencies = Counter(terms)
            self.document_lengths.append(len(terms))
            for term, frequency in frequencies.items():
                postings[term].append((index, frequency))

        count = len(self.documents)
        total_length = sum(self.document_lengths)
        self.average_document_length = total_length / count if count else 1.0
        self.postings = dict(postings)
        self.idf = {
            term: math.log(1 + (count - len(rows) + 0.5) / (len(rows) + 0.5))
            for term, rows in self.postings.items()
        }

    def search(self, query: str, top_k: int) -> list[tuple[RagDocument, float]]:
        if top_k < 1:
            raise ValueError("BM25 top_k must be at least 1")
        if not self.documents:
            return []

        scores: dict[int, float] = defaultdict(float)
        for term, query_frequency in Counter(tokenize(query)).items():
            idf = self.idf.get(term)
            if idf is None:
                continue
            query_weight = 1.0 + math.log(query_frequency)
            for document_index, term_frequency in self.postings[term]:
                length = self.document_lengths[document_index]
                normalizer = self.k1 * (
                    1 - self.b
                    + self.b * length / self.average_document_length
                )
                scores[document_index] += (
                    idf
                    * query_weight
                    * term_frequency
                    * (self.k1 + 1)
                    / (term_frequency + normalizer)
                )

        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return [
            (self.documents[index], score)
            for index, score in ranked[:top_k]
            if score > 0
        ]


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[tuple[RagDocument, float]]],
    *,
    rrf_k: int = 60,
) -> list[tuple[RagDocument, float]]:
    """Fuse rankings by reciprocal rank; branch scores are intentionally ignored."""

    if rrf_k < 1:
        raise ValueError("RRF k must be at least 1")
    documents: dict[str, RagDocument] = {}
    scores: dict[str, float] = defaultdict(float)
    first_seen: dict[str, int] = {}
    sequence = 0
    for ranking in rankings:
        seen_in_ranking: set[str] = set()
        for rank, (document, _score) in enumerate(ranking, start=1):
            if document.document_id in seen_in_ranking:
                continue
            seen_in_ranking.add(document.document_id)
            documents[document.document_id] = document
            scores[document.document_id] += 1.0 / (rrf_k + rank)
            if document.document_id not in first_seen:
                first_seen[document.document_id] = sequence
                sequence += 1

    ordered = sorted(
        scores,
        key=lambda identifier: (-scores[identifier], first_seen[identifier]),
    )
    return [(documents[identifier], scores[identifier]) for identifier in ordered]


class QwenEmbeddingModel:
    """Lazy SentenceTransformers adapter for Qwen3-Embedding-0.6B."""

    def __init__(
        self,
        model_name: str = DEFAULT_EMBEDDING_MODEL,
        *,
        device: str = "auto",
        batch_size: int = 8,
        max_length: int = 4096,
        query_prompt: str = DEFAULT_QUERY_PROMPT,
    ) -> None:
        if batch_size < 1 or max_length < 1:
            raise ValueError("Embedding batch size and max length must be positive")
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self.max_length = max_length
        self.query_prompt = query_prompt
        self._model: Any = None

    @property
    def fingerprint(self) -> str:
        return "\0".join(
            (self.model_name, self.device, str(self.max_length), self.query_prompt)
        )

    def _load(self):
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "Qwen embeddings require sentence-transformers; install the "
                "RAG requirements file"
            ) from exc
        kwargs: dict[str, Any] = {}
        if self.device != "auto":
            kwargs["device"] = self.device
        self._model = SentenceTransformer(self.model_name, **kwargs)
        self._model.max_seq_length = self.max_length
        return self._model

    def encode_documents(self, texts: Sequence[str]):
        if not texts:
            return []
        return self._load().encode(
            list(texts),
            batch_size=self.batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )

    def encode_query(self, query: str):
        vectors = self._load().encode(
            [query],
            prompt=self.query_prompt,
            batch_size=1,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return vectors[0]


class HNSWDenseIndex:
    """Persistent cosine HNSW index over document embeddings."""

    def __init__(
        self,
        embedder: QwenEmbeddingModel,
        *,
        index_path: Path,
        m: int = 16,
        ef_construction: int = 200,
        ef_search: int = 100,
    ) -> None:
        if min(m, ef_construction, ef_search) < 1:
            raise ValueError("HNSW parameters must be positive")
        self.embedder = embedder
        self.index_path = Path(index_path)
        self.metadata_path = self.index_path.with_suffix(
            self.index_path.suffix + ".json"
        )
        self.m = m
        self.ef_construction = ef_construction
        self.ef_search = ef_search
        self.documents: tuple[RagDocument, ...] = ()
        self._fingerprint = ""
        self._index: Any = None
        self._dimension = 0

    def set_documents(self, documents: Sequence[RagDocument]) -> None:
        checked = _validate_documents(documents)
        fingerprint = hashlib.sha256(
            (
                corpus_fingerprint(checked)
                + "\0"
                + self.embedder.fingerprint
                + f"\0cosine\0{self.m}\0{self.ef_construction}"
            ).encode("utf-8")
        ).hexdigest()
        if fingerprint == self._fingerprint:
            return
        self.documents = checked
        self._fingerprint = fingerprint
        self._index = None
        self._dimension = 0

    @staticmethod
    def _dependencies():
        try:
            import hnswlib
            import numpy as np
        except ImportError as exc:
            raise RuntimeError(
                "HNSW retrieval requires hnswlib and numpy; install the RAG "
                "requirements file"
            ) from exc
        return hnswlib, np

    def _load_existing(self, hnswlib) -> bool:
        if not self.index_path.exists() or not self.metadata_path.exists():
            return False
        try:
            metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
            if (
                metadata.get("schema_version") != 1
                or metadata.get("fingerprint") != self._fingerprint
                or metadata.get("document_count") != len(self.documents)
            ):
                return False
            dimension = int(metadata["dimension"])
            index = hnswlib.Index(space="cosine", dim=dimension)
            index.load_index(
                str(self.index_path), max_elements=max(1, len(self.documents))
            )
            index.set_ef(self.ef_search)
        except (KeyError, OSError, RuntimeError, TypeError, ValueError):
            return False
        self._index = index
        self._dimension = dimension
        return True

    def _build(self, hnswlib, np) -> None:
        vectors = np.asarray(
            self.embedder.encode_documents(
                [document.text for document in self.documents]
            ),
            dtype=np.float32,
        )
        if vectors.ndim != 2 or vectors.shape[0] != len(self.documents):
            raise RuntimeError("Embedding model returned an invalid document matrix")
        if vectors.shape[1] < 1:
            raise RuntimeError("Embedding model returned zero-dimensional vectors")

        dimension = int(vectors.shape[1])
        index = hnswlib.Index(space="cosine", dim=dimension)
        index.init_index(
            max_elements=len(self.documents),
            ef_construction=self.ef_construction,
            M=self.m,
        )
        labels = np.arange(len(self.documents), dtype=np.int64)
        index.add_items(vectors, labels)
        index.set_ef(self.ef_search)

        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_index = self.index_path.with_suffix(self.index_path.suffix + ".tmp")
        index.save_index(str(temporary_index))
        temporary_index.replace(self.index_path)
        metadata = {
            "schema_version": 1,
            "fingerprint": self._fingerprint,
            "document_count": len(self.documents),
            "dimension": dimension,
            "space": "cosine",
            "m": self.m,
            "ef_construction": self.ef_construction,
        }
        temporary_metadata = self.metadata_path.with_suffix(
            self.metadata_path.suffix + ".tmp"
        )
        temporary_metadata.write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temporary_metadata.replace(self.metadata_path)
        self._index = index
        self._dimension = dimension

    def warm(self) -> None:
        if self._index is not None or not self.documents:
            return
        hnswlib, np = self._dependencies()
        if not self._load_existing(hnswlib):
            self._build(hnswlib, np)

    def search(self, query: str, top_k: int) -> list[tuple[RagDocument, float]]:
        if top_k < 1:
            raise ValueError("HNSW top_k must be at least 1")
        if not self.documents:
            return []
        self.warm()
        _hnswlib, np = self._dependencies()
        query_vector = np.asarray(
            self.embedder.encode_query(query), dtype=np.float32
        ).reshape(1, -1)
        if query_vector.shape[1] != self._dimension:
            raise RuntimeError(
                "Query and document embedding dimensions do not match: "
                f"{query_vector.shape[1]} != {self._dimension}"
            )
        count = min(top_k, len(self.documents))
        labels, distances = self._index.knn_query(query_vector, k=count)
        return [
            (self.documents[int(label)], 1.0 - float(distance))
            for label, distance in zip(labels[0], distances[0])
        ]


class QwenReranker:
    """Lazy CrossEncoder adapter for Qwen3-Reranker-0.6B."""

    def __init__(
        self,
        model_name: str = DEFAULT_RERANKER_MODEL,
        *,
        device: str = "auto",
        batch_size: int = 4,
        max_length: int = 4096,
        prompt: str = DEFAULT_RERANK_PROMPT,
    ) -> None:
        if batch_size < 1 or max_length < 1:
            raise ValueError("Reranker batch size and max length must be positive")
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self.max_length = max_length
        self.prompt = prompt
        self._model: Any = None

    def _load(self):
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import CrossEncoder
        except ImportError as exc:
            raise RuntimeError(
                "Qwen reranking requires sentence-transformers; install the "
                "RAG requirements file"
            ) from exc
        kwargs: dict[str, Any] = {
            "max_length": self.max_length,
            "prompts": {"career_relevance": self.prompt},
            "default_prompt_name": "career_relevance",
        }
        if self.device != "auto":
            kwargs["device"] = self.device
        self._model = CrossEncoder(self.model_name, **kwargs)
        return self._model

    @staticmethod
    def _score_value(value: Any) -> float:
        if hasattr(value, "item"):
            value = value.item()
        if isinstance(value, (list, tuple)):
            if len(value) != 1:
                raise RuntimeError("Reranker returned a non-scalar score")
            value = value[0]
        return float(value)

    def rerank(
        self,
        query: str,
        candidates: Sequence[RagDocument],
        top_k: int,
    ) -> list[tuple[RagDocument, float]]:
        if top_k < 1:
            raise ValueError("Reranker top_k must be at least 1")
        if not candidates:
            return []
        raw_scores = self._load().predict(
            [(query, document.text) for document in candidates],
            batch_size=self.batch_size,
            show_progress_bar=False,
        )
        if hasattr(raw_scores, "tolist"):
            raw_scores = raw_scores.tolist()
        if len(raw_scores) != len(candidates):
            raise RuntimeError("Reranker returned an unexpected score count")
        scored = [
            (document, self._score_value(score), order)
            for order, (document, score) in enumerate(zip(candidates, raw_scores))
        ]
        scored.sort(key=lambda item: (-item[1], item[2]))
        return [(document, score) for document, score, _order in scored[:top_k]]


class HybridRetriever:
    """Orchestrate BM25/HNSW recall, RRF fusion, and cross-encoder reranking."""

    def __init__(
        self,
        documents: Sequence[RagDocument] = (),
        *,
        embedding_model: str = DEFAULT_EMBEDDING_MODEL,
        reranker_model: str = DEFAULT_RERANKER_MODEL,
        index_path: Path = Path(".cache/hybrid-rag.hnsw"),
        device: str = "auto",
        embedding_batch_size: int = 8,
        embedding_max_length: int = 4096,
        reranker_batch_size: int = 4,
        reranker_max_length: int = 4096,
        bm25_k: int = 30,
        hnsw_k: int = 30,
        rerank_k: int = 30,
        rrf_k: int = 60,
        hnsw_m: int = 16,
        hnsw_ef_construction: int = 200,
        hnsw_ef_search: int = 100,
        dense_index: Any = None,
        reranker: Any = None,
    ) -> None:
        if min(bm25_k, hnsw_k, rerank_k, rrf_k) < 1:
            raise ValueError("Hybrid retrieval k values must be positive")
        if hnsw_ef_search < hnsw_k:
            raise ValueError("HNSW ef_search must be at least hnsw_k")
        self.bm25_k = bm25_k
        self.hnsw_k = hnsw_k
        self.rerank_k = rerank_k
        self.rrf_k = rrf_k
        self.documents: tuple[RagDocument, ...] = ()
        self._corpus_fingerprint = ""
        self.bm25 = BM25Index()
        if dense_index is None:
            embedder = QwenEmbeddingModel(
                embedding_model,
                device=device,
                batch_size=embedding_batch_size,
                max_length=embedding_max_length,
            )
            dense_index = HNSWDenseIndex(
                embedder,
                index_path=index_path,
                m=hnsw_m,
                ef_construction=hnsw_ef_construction,
                ef_search=hnsw_ef_search,
            )
        if reranker is None:
            reranker = QwenReranker(
                reranker_model,
                device=device,
                batch_size=reranker_batch_size,
                max_length=reranker_max_length,
            )
        self.dense_index = dense_index
        self.reranker = reranker
        self.set_documents(documents)

    def set_documents(self, documents: Sequence[RagDocument]) -> bool:
        checked = _validate_documents(documents)
        fingerprint = corpus_fingerprint(checked)
        if fingerprint == self._corpus_fingerprint:
            return False
        self.documents = checked
        self._corpus_fingerprint = fingerprint
        self.bm25.set_documents(checked)
        self.dense_index.set_documents(checked)
        return True

    def warm(self) -> None:
        self.dense_index.warm()

    def retrieve(
        self, query: str, top_k: int
    ) -> list[tuple[RagDocument, float]]:
        if top_k < 1:
            raise ValueError("Hybrid retrieval top_k must be at least 1")
        if top_k > self.rerank_k:
            raise ValueError("Final top_k cannot exceed the rerank pool size")
        if not self.documents:
            return []
        lexical = self.bm25.search(query, self.bm25_k)
        dense = self.dense_index.search(query, self.hnsw_k)
        fused = reciprocal_rank_fusion((lexical, dense), rrf_k=self.rrf_k)
        pool = [document for document, _score in fused[: self.rerank_k]]
        return self.reranker.rerank(query, pool, top_k)
