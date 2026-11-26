"""Run the career-profile benchmark independently from the web application."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    __package__ = "career_benchmark"

from .data import (
    Profile,
    Question,
    load_profiles,
    load_questions,
    retrieve_tags,
    validate_inputs,
)
from .providers import ChatClient, ProfileHybridRetriever
from .scoring import (
    SYSTEM_DISPLAY,
    SYSTEM_ORDER,
    SYSTEM_PROMPT,
    Prediction,
    build_user_prompt,
    parse_prediction,
    retrieval_only_prediction,
    score_prediction,
    write_outputs,
)

BENCHMARK_ROOT = Path(__file__).resolve().parent
DEFAULT_PROFILES = BENCHMARK_ROOT / "data" / "current_profiles.json"
DEFAULT_WORKBOOK = BENCHMARK_ROOT / "data" / "construct-career-benchmark.xlsx"
DEFAULT_PROVIDERS = BENCHMARK_ROOT / "llm_providers.json"
MANIFEST_NAME = "run_manifest.json"


def load_environment() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(BENCHMARK_ROOT / ".env", override=False)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Batch-run the standalone construction career benchmark with the "
            "fixed current_profiles.json corpus."
        )
    )
    parser.add_argument(
        "--workbook",
        type=Path,
        default=DEFAULT_WORKBOOK,
    )
    parser.add_argument(
        "--providers",
        type=Path,
        default=DEFAULT_PROVIDERS,
    )
    parser.add_argument(
        "--systems",
        default="tags",
        help="Comma-separated: baseline,tags,rag (default: tags).",
    )
    parser.add_argument(
        "--model",
        help="Model ID from local llm_providers.json; auto-detects a configured key.",
    )
    parser.add_argument(
        "--question-id",
        action="append",
        default=[],
        help="Question ID or comma-separated IDs; repeatable.",
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--candidate-k", type=int, default=10)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--max-tokens", type=int, default=450)
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument(
        "--retrieval-only",
        action="store_true",
        help="Skip chat-model calls and score the raw retrieval ranking.",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate workbook/profile coverage without making API calls.",
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="Stop on the first request failure instead of recording it.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume successful system/question/run keys in an existing output directory.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Output directory; defaults to outputs/<timestamp> beside this script.",
    )
    parser.add_argument(
        "--embedding-model",
        default=os.getenv("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-0.6B"),
    )
    parser.add_argument(
        "--reranker-model",
        default=os.getenv("RERANKER_MODEL", "Qwen/Qwen3-Reranker-0.6B"),
    )
    parser.add_argument(
        "--rag-device",
        default=os.getenv("RAG_DEVICE", "auto"),
    )
    parser.add_argument("--embedding-batch-size", type=int, default=8)
    parser.add_argument("--embedding-max-length", type=int, default=4096)
    parser.add_argument("--reranker-batch-size", type=int, default=4)
    parser.add_argument("--reranker-max-length", type=int, default=4096)
    parser.add_argument("--bm25-k", type=int, default=30)
    parser.add_argument("--hnsw-k", type=int, default=30)
    parser.add_argument("--rerank-k", type=int, default=30)
    parser.add_argument("--rrf-k", type=int, default=60)
    parser.add_argument("--hnsw-m", type=int, default=16)
    parser.add_argument("--hnsw-ef-construction", type=int, default=200)
    parser.add_argument("--hnsw-ef-search", type=int, default=100)
    parser.add_argument(
        "--hnsw-index",
        type=Path,
        default=BENCHMARK_ROOT / ".cache" / "qwen3-profiles.hnsw",
    )
    return parser


def parse_systems(value: str) -> list[str]:
    requested = {
        item.strip().casefold() for item in value.split(",") if item.strip()
    }
    unknown = requested - set(SYSTEM_ORDER)
    if unknown:
        raise ValueError(
            "Unknown systems: "
            + ", ".join(sorted(unknown))
            + ". Use baseline,tags,rag."
        )
    if not requested:
        raise ValueError("At least one system is required")
    return [system for system in SYSTEM_ORDER if system in requested]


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


def choose_candidates(
    system_name: str,
    question: Question,
    profiles: Sequence[Profile],
    candidate_k: int,
    rag_retriever: ProfileHybridRetriever | None,
) -> list[tuple[Profile, float]]:
    if system_name == "baseline":
        return []
    if system_name == "tags":
        return retrieve_tags(question.user_question, profiles, candidate_k)
    if rag_retriever is None:
        raise RuntimeError("Hybrid RAG retriever was not initialized")
    return rag_retriever.retrieve(question.user_question, candidate_k)


def load_existing_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Invalid JSON in {path} at line {line_number}"
            ) from exc
        if isinstance(value, dict):
            records.append(value)
    return collapse_records(records)


def record_key(record: dict[str, Any]) -> tuple[str, str, int]:
    return (
        str(record["system"]),
        str(record["question_id"]),
        int(record["run"]),
    )


def collapse_records(
    records: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    latest: dict[tuple[str, str, int], dict[str, Any]] = {}
    for record in records:
        latest[record_key(record)] = record
    return list(latest.values())


def append_record(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def file_fingerprint(path: Path) -> dict[str, str]:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "path": str(path.resolve()),
        "sha256": digest.hexdigest(),
    }


def implementation_fingerprint() -> str:
    digest = hashlib.sha256()
    for name, path in (
        ("career_benchmark/data.py", BENCHMARK_ROOT / "data.py"),
        ("career_benchmark/hybrid_rag.py", BENCHMARK_ROOT / "hybrid_rag.py"),
        ("career_benchmark/providers.py", BENCHMARK_ROOT / "providers.py"),
        ("career_benchmark/run_benchmark.py", BENCHMARK_ROOT / "run_benchmark.py"),
        ("career_benchmark/scoring.py", BENCHMARK_ROOT / "scoring.py"),
    ):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def build_run_manifest(
    args: argparse.Namespace,
    systems: Sequence[str],
    questions: Sequence[Question],
    model_name: str,
) -> dict[str, Any]:
    return {
        "schema_version": 3,
        "implementation_sha256": implementation_fingerprint(),
        "workbook": file_fingerprint(args.workbook),
        "profiles": file_fingerprint(DEFAULT_PROFILES),
        "providers": (
            file_fingerprint(args.providers)
            if not args.retrieval_only
            else None
        ),
        "systems": list(systems),
        "model": model_name,
        "question_ids": [question.question_id for question in questions],
        "runs": args.runs,
        "candidate_k": args.candidate_k,
        "temperature": args.temperature,
        "max_tokens": args.max_tokens,
        "retrieval_only": args.retrieval_only,
        "rag": (
            {
                "embedding_model": args.embedding_model,
                "reranker_model": args.reranker_model,
                "device": args.rag_device,
                "embedding_batch_size": args.embedding_batch_size,
                "embedding_max_length": args.embedding_max_length,
                "reranker_batch_size": args.reranker_batch_size,
                "reranker_max_length": args.reranker_max_length,
                "bm25_k": args.bm25_k,
                "hnsw_k": args.hnsw_k,
                "rerank_k": args.rerank_k,
                "rrf_k": args.rrf_k,
                "hnsw_m": args.hnsw_m,
                "hnsw_ef_construction": args.hnsw_ef_construction,
                "hnsw_ef_search": args.hnsw_ef_search,
            }
            if "rag" in systems
            else None
        ),
    }


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def ensure_run_manifest(
    path: Path,
    current: dict[str, Any],
    *,
    resume: bool,
) -> None:
    if not resume:
        write_json_atomic(path, current)
        return
    if not path.exists():
        raise ValueError(
            f"Cannot safely resume without {path.name}; use a new output directory"
        )
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid run manifest: {path}") from exc
    if existing != current:
        keys = sorted(
            key
            for key in set(existing) | set(current)
            if existing.get(key) != current.get(key)
        )
        raise ValueError(
            "Resume configuration does not match the original run; "
            "changed fields: "
            + ", ".join(keys)
        )


def error_prediction(message: str) -> Prediction:
    return Prediction(
        profile_ids=(),
        character_labels=(),
        answer="",
        evidence="",
        notes="request_error",
    )


def create_record(
    *,
    status: str,
    system_name: str,
    question: Question,
    run_number: int,
    candidates: Sequence[tuple[Profile, float]],
    prediction: Prediction,
    raw_response: str,
    row: dict[str, Any],
    error: str = "",
) -> dict[str, Any]:
    return {
        "status": status,
        "system": system_name,
        "system_display": SYSTEM_DISPLAY[system_name],
        "question_id": question.question_id,
        "query_group": question.query_group,
        "difficulty": question.difficulty,
        "run": run_number,
        "question": question.user_question,
        "candidate_ids": [profile.profile_id for profile, _ in candidates],
        "candidate_scores": [
            round(float(score), 8) for _, score in candidates
        ],
        "prediction": asdict(prediction),
        "raw_response": raw_response,
        "error": error,
        "row": row,
    }


def metadata_for_run(
    args: argparse.Namespace,
    systems: Sequence[str],
    question_count: int,
    model_name: str,
) -> dict[str, Any]:
    return {
        "workbook": str(args.workbook.resolve()),
        "profiles": str(DEFAULT_PROFILES.resolve()),
        "providers": str(args.providers.resolve()),
        "systems": [SYSTEM_DISPLAY[name] for name in systems],
        "model": model_name,
        "question_count": question_count,
        "runs": args.runs,
        "candidate_k": args.candidate_k,
        "retrieval_only": args.retrieval_only,
        "temperature": args.temperature,
        "embedding_model": (
            args.embedding_model if "rag" in systems else None
        ),
        "reranker_model": (
            args.reranker_model if "rag" in systems else None
        ),
        "rag_pipeline": (
            {
                "bm25_k": args.bm25_k,
                "hnsw_k": args.hnsw_k,
                "rerank_k": args.rerank_k,
                "rrf_k": args.rrf_k,
            }
            if "rag" in systems
            else None
        ),
    }


def run(args: argparse.Namespace) -> int:
    systems = parse_systems(args.systems)
    if args.runs < 1:
        raise ValueError("--runs must be at least 1")
    if args.candidate_k < 1:
        raise ValueError("--candidate-k must be at least 1")
    if not 0.0 <= args.temperature <= 1.0:
        raise ValueError("--temperature must be between 0 and 1")
    if args.max_tokens < 1:
        raise ValueError("--max-tokens must be at least 1")
    if args.max_retries < 0:
        raise ValueError("--max-retries cannot be negative")
    if args.resume and args.output_dir is None:
        raise ValueError("--resume requires --output-dir")
    if args.retrieval_only and "baseline" in systems:
        raise ValueError("--retrieval-only supports tags and rag, not baseline")
    if "rag" in systems:
        if (
            not args.embedding_model.strip()
            or not args.reranker_model.strip()
            or not args.rag_device.strip()
        ):
            raise ValueError("RAG model names and device cannot be empty")
        positive_values = {
            "--embedding-batch-size": args.embedding_batch_size,
            "--embedding-max-length": args.embedding_max_length,
            "--reranker-batch-size": args.reranker_batch_size,
            "--reranker-max-length": args.reranker_max_length,
            "--bm25-k": args.bm25_k,
            "--hnsw-k": args.hnsw_k,
            "--rerank-k": args.rerank_k,
            "--rrf-k": args.rrf_k,
            "--hnsw-m": args.hnsw_m,
            "--hnsw-ef-construction": args.hnsw_ef_construction,
            "--hnsw-ef-search": args.hnsw_ef_search,
        }
        invalid = [name for name, value in positive_values.items() if value < 1]
        if invalid:
            raise ValueError("RAG parameters must be positive: " + ", ".join(invalid))
        if args.rerank_k < args.candidate_k:
            raise ValueError("--rerank-k must be at least --candidate-k")
        if args.hnsw_ef_search < args.hnsw_k:
            raise ValueError("--hnsw-ef-search must be at least --hnsw-k")

    questions = load_questions(args.workbook)
    profiles = load_profiles(DEFAULT_PROFILES)
    validation_errors = validate_inputs(questions, profiles)
    if validation_errors:
        message = "\n".join(
            f"- {error}" for error in validation_errors
        )
        raise ValueError("Input validation failed:\n" + message)

    selected_questions = select_questions(
        questions, args.question_id, args.limit
    )
    max_target_k = max(question.target_k for question in selected_questions)
    if args.candidate_k < max_target_k and any(
        system != "baseline" for system in systems
    ):
        raise ValueError(
            f"--candidate-k must be at least selected Target_K ({max_target_k})"
        )

    print(
        f"Validated {len(questions)} questions and {len(profiles)} current "
        f"profile cases; selected {len(selected_questions)} questions."
    )
    if args.validate_only:
        print("Validation completed; no API calls or output files were created.")
        return 0

    chat_client = None
    if not args.retrieval_only:
        chat_client = ChatClient(
            args.providers, args.model, args.max_retries
        )
        model_name = chat_client.model_id
    else:
        model_name = "retrieval-only"

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output_dir = (
        args.output_dir
        if args.output_dir is not None
        else BENCHMARK_ROOT / "outputs" / timestamp
    )
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    responses_path = output_dir / "responses.jsonl"
    manifest_path = output_dir / MANIFEST_NAME
    if not args.resume:
        existing_outputs = [
            path
            for path in (
                responses_path,
                manifest_path,
                output_dir / "system_results.csv",
                output_dir / "summary.json",
            )
            if path.exists()
        ]
        if existing_outputs:
            raise FileExistsError(
                f"{existing_outputs[0]} already exists; use --resume "
                "or another output directory"
            )

    manifest = build_run_manifest(
        args, systems, selected_questions, model_name
    )
    ensure_run_manifest(manifest_path, manifest, resume=args.resume)
    records = load_existing_records(responses_path) if args.resume else []
    completed = {
        record_key(record)
        for record in records
        if record.get("status") == "ok"
    }

    rag_retriever = None
    if "rag" in systems:
        rag_retriever = ProfileHybridRetriever(
            profiles,
            embedding_model=args.embedding_model,
            reranker_model=args.reranker_model,
            index_path=args.hnsw_index,
            device=args.rag_device,
            embedding_batch_size=args.embedding_batch_size,
            embedding_max_length=args.embedding_max_length,
            reranker_batch_size=args.reranker_batch_size,
            reranker_max_length=args.reranker_max_length,
            bm25_k=args.bm25_k,
            hnsw_k=args.hnsw_k,
            rerank_k=args.rerank_k,
            rrf_k=args.rrf_k,
            hnsw_m=args.hnsw_m,
            hnsw_ef_construction=args.hnsw_ef_construction,
            hnsw_ef_search=args.hnsw_ef_search,
        )
        print(
            f"Warming Qwen HNSW index for {len(profiles)} current profile cases..."
        )
        rag_retriever.warm()

    metadata = metadata_for_run(
        args, systems, len(selected_questions), model_name
    )
    metadata["run_manifest_sha256"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True).encode("utf-8")
    ).hexdigest()

    for system_name in systems:
        for run_number in range(1, args.runs + 1):
            for question in selected_questions:
                key = (system_name, question.question_id, run_number)
                if key in completed:
                    print(
                        f"[{SYSTEM_DISPLAY[system_name]}] "
                        f"{question.question_id} run {run_number}: resumed"
                    )
                    continue

                started = time.perf_counter()
                candidates: list[tuple[Profile, float]] = []
                raw_response = ""
                try:
                    candidates = choose_candidates(
                        system_name,
                        question,
                        profiles,
                        args.candidate_k,
                        rag_retriever,
                    )
                    if args.retrieval_only:
                        prediction = retrieval_only_prediction(
                            question, candidates
                        )
                    else:
                        prompt = build_user_prompt(
                            system_name, question, candidates
                        )
                        raw_response = chat_client.generate(
                            SYSTEM_PROMPT,
                            prompt,
                            temperature=args.temperature,
                            max_tokens=args.max_tokens,
                        )
                        prediction = parse_prediction(
                            raw_response,
                            system_name,
                            question.target_k,
                            (
                                profile.profile_id
                                for profile, _ in candidates
                            ),
                        )
                    latency_ms = (time.perf_counter() - started) * 1000
                    row = score_prediction(
                        system_name,
                        question,
                        run_number,
                        prediction,
                        latency_ms,
                    )
                    record = create_record(
                        status="ok",
                        system_name=system_name,
                        question=question,
                        run_number=run_number,
                        candidates=candidates,
                        prediction=prediction,
                        raw_response=raw_response,
                        row=row,
                    )
                    print(
                        f"[{SYSTEM_DISPLAY[system_name]}] "
                        f"{question.question_id} run {run_number}: "
                        f"ok ({latency_ms:.0f} ms)"
                    )
                except Exception as exc:
                    latency_ms = (time.perf_counter() - started) * 1000
                    message = f"{type(exc).__name__}: {exc}"
                    prediction = error_prediction(message)
                    row = score_prediction(
                        system_name,
                        question,
                        run_number,
                        prediction,
                        latency_ms,
                        extra_notes=message,
                    )
                    record = create_record(
                        status="error",
                        system_name=system_name,
                        question=question,
                        run_number=run_number,
                        candidates=candidates,
                        prediction=prediction,
                        raw_response=raw_response,
                        row=row,
                        error=message,
                    )
                    print(
                        f"[{SYSTEM_DISPLAY[system_name]}] "
                        f"{question.question_id} run {run_number}: {message}",
                        file=sys.stderr,
                    )

                append_record(responses_path, record)
                records = collapse_records([*records, record])
                if record["status"] == "error" and args.fail_fast:
                    write_outputs(records, output_dir, metadata)
                    raise RuntimeError(record["error"])

    csv_path, summary_path = write_outputs(records, output_dir, metadata)
    print(f"Results: {csv_path}")
    print(f"Summary: {summary_path}")
    print(f"Raw responses: {responses_path}")
    print(f"Run manifest: {manifest_path}")
    failures = [
        record for record in records if record.get("status") != "ok"
    ]
    if failures:
        print(
            f"Completed with {len(failures)} failed request(s); "
            "fix the cause and rerun with --resume.",
            file=sys.stderr,
        )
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
