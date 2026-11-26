"""Batch-run the standalone Cora chat flow over the benchmark workbook."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "career_benchmark"

from .chat import (
    ChatMessage,
    ChatRequest,
    RagSettings,
    configure_rag,
    list_models,
    send_message,
    warm_rag,
)
from .data import Question, load_profiles, load_questions, validate_inputs


BATCH_ROOT = Path(__file__).resolve().parent
DEFAULT_WORKBOOK = BATCH_ROOT / "data" / "construct-career-benchmark.xlsx"
DEFAULT_PROFILES = BATCH_ROOT / "data" / "current_profiles.json"
DEFAULT_PROVIDERS = BATCH_ROOT / "llm_providers.json"
RESULTS_NAME = "chat_results.jsonl"
CSV_NAME = "chat_results.csv"
MANIFEST_NAME = "chat_run_manifest.json"
API_MAX_TOKENS = 1500
PROVIDER_DEFAULT = "provider_default"
REPLY_RULE_PREFIX = "at the end of your response"
PROVIDER_NAMES_BY_ENV = {
    "OPENAI_API_KEY": "OpenAI",
    "GOOGLE_API_KEY": "Google",
    "ANTHROPIC_API_KEY": "Anthropic",
    "MINIMAX_API_KEY": "MiniMax",
    "DEEPSEEK_API_KEY": "DeepSeek",
    "DASHSCOPE_API_KEY": "DashScope",
    "MOONSHOT_API_KEY": "Moonshot AI",
}


def load_environment() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(BATCH_ROOT / ".env", override=False)


def env_boolean(name: str, default: bool) -> bool:
    value = os.getenv(name, "").strip().casefold()
    if not value:
        return default
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(
        f"{name} must be true/false, yes/no, on/off, or 1/0"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Run the migrated Cora dialogue flow in batch mode with local "
            "BM25/HNSW/RRF/Qwen reranking."
        )
    )
    parser.add_argument("--workbook", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument("--model", help="Model ID from local llm_providers.json.")
    parser.add_argument("--question-id", action="append", default=[])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument("--user-profile", type=Path)
    parser.add_argument("--quiz-result", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--fail-fast", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--output-dir", type=Path)
    rag_mode = parser.add_mutually_exclusive_group()
    rag_mode.add_argument(
        "--rag-enabled",
        dest="rag_enabled",
        action="store_true",
        help=(
            "Enable hybrid RAG for this run."
        ),
    )
    rag_mode.add_argument(
        "--no-rag",
        dest="rag_enabled",
        action="store_false",
        help="Use the original chat flow without retrieved evidence.",
    )
    parser.set_defaults(rag_enabled=env_boolean("RAG_ENABLED", True))
    parser.add_argument(
        "--embedding-model",
        default=os.getenv("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-0.6B"),
    )
    parser.add_argument(
        "--reranker-model",
        default=os.getenv("RERANKER_MODEL", "Qwen/Qwen3-Reranker-0.6B"),
    )
    parser.add_argument("--rag-device", default=os.getenv("RAG_DEVICE", "auto"))
    parser.add_argument("--top-k", type=int, default=8)
    parser.add_argument("--bm25-k", type=int, default=30)
    parser.add_argument("--hnsw-k", type=int, default=30)
    parser.add_argument("--rerank-k", type=int, default=30)
    parser.add_argument("--rrf-k", type=int, default=60)
    parser.add_argument("--hnsw-m", type=int, default=16)
    parser.add_argument("--hnsw-ef-construction", type=int, default=200)
    parser.add_argument("--hnsw-ef-search", type=int, default=100)
    parser.add_argument("--embedding-batch-size", type=int, default=8)
    parser.add_argument("--embedding-max-length", type=int, default=4096)
    parser.add_argument("--reranker-batch-size", type=int, default=4)
    parser.add_argument("--reranker-max-length", type=int, default=4096)
    parser.add_argument(
        "--hnsw-index",
        type=Path,
        default=BATCH_ROOT / ".cache" / "chat-profiles.hnsw",
    )
    return parser


def load_json_object(path: Path | None, label: str) -> dict[str, Any] | None:
    if path is None:
        return None
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{label} must contain one JSON object: {path}")
    return value


def select_questions(
    questions: Sequence[Question],
    requested_values: Sequence[str],
    limit: int | None,
) -> list[Question]:
    requested = {
        item.strip().upper()
        for value in requested_values
        for item in value.split(",")
        if item.strip()
    }
    available = {question.question_id.upper() for question in questions}
    unknown = requested - available
    if unknown:
        raise ValueError("Unknown question IDs: " + ", ".join(sorted(unknown)))
    selected = [
        question
        for question in questions
        if not requested or question.question_id.upper() in requested
    ]
    if limit is not None:
        if limit < 1:
            raise ValueError("--limit must be at least 1")
        selected = selected[:limit]
    if not selected:
        raise ValueError("No questions selected")
    return selected


def resolve_model(requested: str | None) -> str:
    models = list_models()
    by_id = {str(model["id"]): model for model in models}
    if requested:
        if requested not in by_id:
            raise ValueError(f"Unknown model: {requested}")
        if not by_id[requested]["available"]:
            raise RuntimeError(
                f"No API key is configured for model '{requested}' in "
                "career_benchmark/.env"
            )
        return requested
    for model in models:
        if model["available"]:
            return str(model["id"])
    raise RuntimeError(
        "No configured LLM API key was found in career_benchmark/.env"
    )


def extract_reply_rule(question_text: str) -> str:
    paragraphs = [
        paragraph.strip()
        for paragraph in question_text.strip().split("\n\n")
        if paragraph.strip()
    ]
    for paragraph in reversed(paragraphs):
        if paragraph.casefold().startswith(REPLY_RULE_PREFIX):
            return paragraph
    return "not_specified"


def build_api_configuration(
    model_id: str,
    requested_temperature: float,
    questions: Sequence[Question],
) -> dict[str, Any]:
    entries = json.loads(DEFAULT_PROVIDERS.read_text(encoding="utf-8"))
    provider = next(
        (entry for entry in entries if entry.get("id") == model_id), None
    )
    if provider is None:
        raise ValueError(f"Unknown model in {DEFAULT_PROVIDERS}: {model_id}")

    minimum = provider.get("min_temperature")
    temperature = (
        max(requested_temperature, float(minimum))
        if minimum is not None
        else requested_temperature
    )
    reply_rules = {
        extract_reply_rule(question.user_question) for question in questions
    }
    reply_rule = (
        next(iter(reply_rules))
        if len(reply_rules) == 1
        else "varies_by_question"
    )
    adapter = str(provider["provider"])
    return {
        "temperature": temperature,
        "requested_temperature": requested_temperature,
        "top_p": PROVIDER_DEFAULT,
        "max_tokens": API_MAX_TOKENS,
        "seed": PROVIDER_DEFAULT,
        "model_id": model_id,
        "provider": PROVIDER_NAMES_BY_ENV.get(
            str(provider.get("env_key", "")), adapter
        ),
        "provider_adapter": adapter,
        "reply_rule": reply_rule,
    }


def utc_timestamp() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def file_fingerprint(path: Path) -> dict[str, str]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {"path": str(path.resolve()), "sha256": digest}


def implementation_fingerprint() -> str:
    digest = hashlib.sha256()
    for name in (
        "run_chat_batch.py",
        "chat.py",
        "data.py",
        "hybrid_rag.py",
        "providers.py",
    ):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update((BATCH_ROOT / name).read_bytes())
    return digest.hexdigest()


def build_manifest(
    args: argparse.Namespace,
    model_id: str,
    questions: Sequence[Question],
    settings: RagSettings,
    user_profile: dict[str, Any] | None,
    quiz_result: dict[str, Any] | None,
    api_configuration: dict[str, Any],
    api_access_date: str,
) -> dict[str, Any]:
    rag = asdict(settings)
    rag["index_path"] = str(settings.index_path.resolve())
    return {
        "schema_version": 3,
        "implementation_sha256": implementation_fingerprint(),
        "workbook": file_fingerprint(args.workbook),
        "profiles": file_fingerprint(DEFAULT_PROFILES),
        "providers": file_fingerprint(DEFAULT_PROVIDERS),
        "model": model_id,
        "question_ids": [question.question_id for question in questions],
        "runs": args.runs,
        "temperature": args.temperature,
        "api_configuration": api_configuration,
        "api_access_date": api_access_date,
        "rag_enabled": args.rag_enabled,
        "user_profile": user_profile,
        "quiz_result": quiz_result,
        "rag": rag,
    }


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def ensure_manifest(path: Path, manifest: dict[str, Any], resume: bool) -> None:
    if not resume:
        write_json_atomic(path, manifest)
        return
    if not path.exists():
        raise ValueError(f"Cannot resume without {path.name}")
    existing = json.loads(path.read_text(encoding="utf-8"))
    existing_static = dict(existing)
    manifest_static = dict(manifest)
    existing_static.pop("api_access_date", None)
    manifest_static.pop("api_access_date", None)
    if existing_static != manifest_static:
        changed = sorted(
            key
            for key in set(existing_static) | set(manifest_static)
            if existing_static.get(key) != manifest_static.get(key)
        )
        raise ValueError(
            "Resume configuration does not match; changed fields: "
            + ", ".join(changed)
        )


def load_records(path: Path) -> dict[tuple[str, int], dict[str, Any]]:
    records: dict[tuple[str, int], dict[str, Any]] = {}
    if not path.exists():
        return records
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            key = (str(record["question_id"]), int(record["run"]))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError(
                f"Invalid record in {path} at line {line_number}"
            ) from exc
        records[key] = record
    return records


def append_record(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def write_csv(path: Path, records: Sequence[dict[str, Any]]) -> None:
    fields = [
        "status",
        "question_id",
        "run",
        "api_access_date",
        "provider",
        "provider_adapter",
        "model_id",
        "temperature",
        "requested_temperature",
        "top_p",
        "max_tokens",
        "seed",
        "reply_rule",
        "question",
        "model",
        "retrieved_profile_ids",
        "retrieval_scores",
        "response",
        "latency_ms",
        "error",
    ]
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for record in records:
            row = dict(record)
            row["retrieved_profile_ids"] = "|".join(
                record.get("retrieved_profile_ids", [])
            )
            row["retrieval_scores"] = "|".join(
                str(value) for value in record.get("retrieval_scores", [])
            )
            writer.writerow({field: row.get(field, "") for field in fields})
    temporary.replace(path)


def call_with_retries(
    request: ChatRequest, max_retries: int
):
    last_error: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return send_message(request)
        except Exception as exc:
            last_error = exc
            if attempt < max_retries:
                time.sleep(min(2**attempt, 8))
    raise RuntimeError(
        f"Chat request failed after {max_retries + 1} attempts: {last_error}"
    ) from last_error


def make_rag_settings(args: argparse.Namespace) -> RagSettings:
    values = {
        "top_k": args.top_k,
        "bm25_k": args.bm25_k,
        "hnsw_k": args.hnsw_k,
        "rerank_k": args.rerank_k,
        "rrf_k": args.rrf_k,
        "hnsw_m": args.hnsw_m,
        "hnsw_ef_construction": args.hnsw_ef_construction,
        "hnsw_ef_search": args.hnsw_ef_search,
        "embedding_batch_size": args.embedding_batch_size,
        "embedding_max_length": args.embedding_max_length,
        "reranker_batch_size": args.reranker_batch_size,
        "reranker_max_length": args.reranker_max_length,
    }
    invalid = [name for name, value in values.items() if value < 1]
    if invalid:
        raise ValueError("RAG parameters must be positive: " + ", ".join(invalid))
    if args.top_k > args.rerank_k:
        raise ValueError("--top-k cannot exceed --rerank-k")
    if args.hnsw_ef_search < args.hnsw_k:
        raise ValueError("--hnsw-ef-search must be at least --hnsw-k")
    return RagSettings(
        embedding_model=args.embedding_model,
        reranker_model=args.reranker_model,
        device=args.rag_device,
        index_path=args.hnsw_index,
        **values,
    )


def run(args: argparse.Namespace) -> int:
    if args.runs < 1:
        raise ValueError("--runs must be at least 1")
    if args.max_retries < 0:
        raise ValueError("--max-retries cannot be negative")
    if not 0.0 <= args.temperature <= 1.0:
        raise ValueError("--temperature must be between 0 and 1")
    if args.resume and args.output_dir is None:
        raise ValueError("--resume requires --output-dir")

    all_questions = load_questions(args.workbook)
    profiles = load_profiles(DEFAULT_PROFILES)
    validation_errors = validate_inputs(all_questions, profiles)
    if validation_errors:
        message = "\n".join(f"- {error}" for error in validation_errors)
        raise ValueError("Input validation failed:\n" + message)
    questions = select_questions(all_questions, args.question_id, args.limit)
    settings = make_rag_settings(args)
    user_profile = load_json_object(args.user_profile, "user profile")
    quiz_result = load_json_object(args.quiz_result, "quiz result")
    if args.validate_only:
        print(
            f"Validated {len(all_questions)} questions and {len(profiles)} "
            "fixed profile cases; "
            f"selected {len(questions)} questions."
        )
        return 0

    model_id = resolve_model(args.model)
    api_configuration = build_api_configuration(
        model_id, args.temperature, questions
    )
    configure_rag(settings, enabled=args.rag_enabled)
    if args.rag_enabled:
        print(
            "Warming BM25 + Qwen3-Embedding-0.6B/HNSW + RRF + "
            "Qwen3-Reranker-0.6B..."
        )
        warm_rag()
    else:
        print("RAG disabled; using the original Cora chat flow.")
    print(
        "API configuration: "
        f"provider={api_configuration['provider']}, "
        f"adapter={api_configuration['provider_adapter']}, "
        f"model_id={api_configuration['model_id']}, "
        f"temperature={api_configuration['temperature']}, "
        f"top_p={api_configuration['top_p']}, "
        f"max_tokens={api_configuration['max_tokens']}, "
        f"seed={api_configuration['seed']}"
    )
    print(f"Reply rule: {api_configuration['reply_rule']}")

    output_dir = (
        args.output_dir
        if args.output_dir is not None
        else BATCH_ROOT
        / "outputs"
        / ("chat-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    ).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    results_path = output_dir / RESULTS_NAME
    csv_path = output_dir / CSV_NAME
    manifest_path = output_dir / MANIFEST_NAME
    if not args.resume:
        existing = [
            path
            for path in (results_path, csv_path, manifest_path)
            if path.exists()
        ]
        if existing:
            raise FileExistsError(
                f"{existing[0]} already exists; use --resume or another directory"
            )

    manifest = build_manifest(
        args,
        model_id,
        questions,
        settings,
        user_profile,
        quiz_result,
        api_configuration,
        utc_timestamp(),
    )
    ensure_manifest(manifest_path, manifest, args.resume)
    records = load_records(results_path) if args.resume else {}

    for run_number in range(1, args.runs + 1):
        for question in questions:
            key = (question.question_id, run_number)
            if records.get(key, {}).get("status") == "ok":
                print(f"[{question.question_id}] run {run_number}: resumed")
                continue
            api_metadata = dict(api_configuration)
            api_metadata["reply_rule"] = extract_reply_rule(
                question.user_question
            )
            api_metadata["api_access_date"] = utc_timestamp()
            started = time.perf_counter()
            try:
                response = call_with_retries(
                    ChatRequest(
                        model_id=model_id,
                        messages=[
                            ChatMessage(
                                role="user", content=question.user_question
                            )
                        ],
                        user_profile=user_profile,
                        quiz_result=quiz_result,
                        temperature=args.temperature,
                    ),
                    args.max_retries,
                )
                record = {
                    "status": "ok",
                    "question_id": question.question_id,
                    "run": run_number,
                    "question": question.user_question,
                    "model": response.model,
                    **api_metadata,
                    "retrieved_profile_ids": list(
                        response.retrieved_profile_ids
                    ),
                    "retrieval_scores": [
                        round(value, 8) for value in response.retrieval_scores
                    ],
                    "response": response.content,
                    "latency_ms": round(
                        (time.perf_counter() - started) * 1000, 3
                    ),
                    "error": "",
                }
                print(f"[{question.question_id}] run {run_number}: ok")
            except Exception as exc:
                record = {
                    "status": "error",
                    "question_id": question.question_id,
                    "run": run_number,
                    "question": question.user_question,
                    "model": model_id,
                    **api_metadata,
                    "retrieved_profile_ids": [],
                    "retrieval_scores": [],
                    "response": "",
                    "latency_ms": round(
                        (time.perf_counter() - started) * 1000, 3
                    ),
                    "error": f"{type(exc).__name__}: {exc}",
                }
                print(
                    f"[{question.question_id}] run {run_number}: "
                    f"{record['error']}",
                    file=sys.stderr,
                )
            append_record(results_path, record)
            records[key] = record
            write_csv(csv_path, list(records.values()))
            if record["status"] == "error" and args.fail_fast:
                raise RuntimeError(record["error"])

    failures = [record for record in records.values() if record["status"] != "ok"]
    print(f"Results: {csv_path}")
    print(f"Raw responses: {results_path}")
    print(f"Run manifest: {manifest_path}")
    if failures:
        print(f"Completed with {len(failures)} failed request(s).", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    load_environment()
    parser = build_parser()
    try:
        return run(parser.parse_args())
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
