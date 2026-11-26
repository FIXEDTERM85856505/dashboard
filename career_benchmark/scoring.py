"""Prompt construction, response parsing, and workbook-compatible scoring."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean, pstdev
from typing import Any, Iterable, Sequence

from .data import (
    CHARACTERS,
    Profile,
    Question,
    candidate_block,
    canonical_characters,
    normalize_profile_id,
    split_values,
)

SYSTEM_DISPLAY = {
    "baseline": "Baseline",
    "tags": "Tags",
    "rag": "RAG",
}
SYSTEM_ORDER = tuple(SYSTEM_DISPLAY)
RESULT_HEADERS = [
    "System",
    "Question_ID",
    "Run",
    "Rank_1",
    "Rank_2",
    "Rank_3",
    "Rank_4",
    "Rank_5",
    "Returned_Character_Labels",
    "Response_Text",
    "Latency_ms",
    "Target_K",
    "Gold_Profile_IDs",
    "Gold_Count",
    "Expected_Characters",
    "R1_Hit",
    "R2_Hit",
    "R3_Hit",
    "R4_Hit",
    "R5_Hit",
    "Relevant_Retrieved",
    "Returned_Count",
    "Precision_at_K",
    "Recall_at_K",
    "Hit_at_K",
    "MRR",
    "Exact_Set_Match",
    "No_Match_Correct",
    "Character_Exact_Match",
    "Faithfulness_0_2",
    "Notes",
]
SUMMARY_METRICS = [
    "Precision_at_K",
    "Recall_at_K",
    "Hit_at_K",
    "MRR",
    "Exact_Set_Match",
    "No_Match_Correct",
    "Character_Exact_Match",
    "Latency_ms",
]
POSITIVE_ONLY_METRICS = {
    "Precision_at_K",
    "Recall_at_K",
    "Hit_at_K",
    "MRR",
    "Character_Exact_Match",
}

SYSTEM_PROMPT = """You are a construction-career recommendation evaluator.
Follow every explicit constraint in the user's question. Return only one valid JSON
object, without markdown fences or commentary. Never invent a profile ID. Character
labels must come from the supplied canonical list. Keep the answer to at most 100
words and make the evidence concise."""


@dataclass(frozen=True)
class Prediction:
    profile_ids: tuple[str, ...]
    character_labels: tuple[str, ...]
    answer: str
    evidence: str
    notes: str = ""

    @property
    def response_text(self) -> str:
        if self.answer and self.evidence:
            return f"{self.answer}\nEvidence: {self.evidence}"
        return self.answer or self.evidence


def build_user_prompt(
    system_name: str,
    question: Question,
    candidates: Sequence[tuple[Profile, float]],
) -> str:
    if system_name not in SYSTEM_DISPLAY:
        raise ValueError(f"Unknown system: {system_name}")

    schema = (
        '{"recommended_profile_ids": ["P001"], '
        '"character_labels": ["Builder"], '
        '"answer": "Maximum 100 words.", '
        '"evidence": "Short supporting evidence."}'
    )
    common = f"""Canonical character labels:
{", ".join(CHARACTERS)}
Special abstention label: NO_MATCH

Question:
{question.user_question}

Return this JSON shape:
{schema}
"""

    if system_name == "baseline":
        return (
            common
            + """
You have no profile corpus. Leave recommended_profile_ids as an empty list.
Choose only character labels that are supported by the question, and give a
general career-oriented answer. Do not claim facts about any specific profile."""
        )

    return (
        common
        + f"""
Target number of profiles: {question.target_k}
Retrieval method: {SYSTEM_DISPLAY[system_name]}

Candidate profiles:
{candidate_block(candidates)}

Select only IDs present in the candidate profiles and return no more than the
target number. A profile must satisfy every explicit user constraint. If no
candidate does, return ["NO_MATCH"] for both recommended_profile_ids and
character_labels, plus a short abstention answer. Base every substantive profile
claim on the supplied fields."""
    )


def _extract_json(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    fence = chr(96) * 3
    if text.startswith(fence):
        text = re.sub(
            r"^" + re.escape(fence) + r"(?:json)?\s*",
            "",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(r"\s*" + re.escape(fence) + r"$", "", text)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def _limit_words(value: str, limit: int = 100) -> tuple[str, bool]:
    words = value.split()
    if len(words) <= limit:
        return value, False
    return " ".join(words[:limit]), True


def _fallback_prediction(raw: str, system_name: str) -> Prediction:
    ids: list[str] = []
    if system_name != "baseline":
        if re.search(r"\bNO[_ ]MATCH\b", raw, flags=re.IGNORECASE):
            ids = ["NO_MATCH"]
        else:
            for match in re.findall(
                r"\b(?:PROFILE[_\s-]?|P)?0*\d+\b", raw, flags=re.IGNORECASE
            ):
                profile_id = normalize_profile_id(match)
                if profile_id and profile_id not in ids:
                    ids.append(profile_id)
                if len(ids) == 5:
                    break

    labels = (
        ["NO_MATCH"]
        if ids == ["NO_MATCH"]
        else [
            label
            for label in CHARACTERS
            if re.search(
                rf"\b{re.escape(label)}\b",
                raw,
                flags=re.IGNORECASE,
            )
        ]
    )
    answer, truncated = _limit_words(raw.strip())
    notes = ["non_json_response"]
    if truncated:
        notes.append("answer_truncated_to_100_words")
    return Prediction(
        profile_ids=tuple(ids),
        character_labels=tuple(labels),
        answer=answer,
        evidence="",
        notes="; ".join(notes),
    )


def parse_prediction(
    raw: str,
    system_name: str,
    target_k: int,
    allowed_profile_ids: Iterable[str] = (),
) -> Prediction:
    data = _extract_json(raw)
    if data is None:
        prediction = _fallback_prediction(raw, system_name)
        if system_name == "baseline":
            return prediction
        allowed = set(allowed_profile_ids)
        filtered = tuple(
            profile_id
            for profile_id in prediction.profile_ids
            if profile_id == "NO_MATCH" or profile_id in allowed
        )
        note = prediction.notes
        if filtered != prediction.profile_ids:
            note += "; removed_non_candidate_ids"
        return Prediction(
            profile_ids=filtered[:target_k],
            character_labels=prediction.character_labels,
            answer=prediction.answer,
            evidence=prediction.evidence,
            notes=note,
        )

    notes: list[str] = []
    raw_ids = split_values(
        data.get("recommended_profile_ids", data.get("profile_ids", []))
    )
    ids: list[str] = []
    saw_no_match = False
    for value in raw_ids:
        profile_id = normalize_profile_id(value)
        if not profile_id:
            notes.append(f"ignored_invalid_id:{value}")
            continue
        if profile_id == "NO_MATCH":
            saw_no_match = True
            continue
        if profile_id not in ids:
            ids.append(profile_id)

    if system_name == "baseline":
        if ids or saw_no_match:
            notes.append("baseline_profile_ids_removed")
        ids = []
    else:
        allowed = set(allowed_profile_ids)
        rejected = [profile_id for profile_id in ids if profile_id not in allowed]
        if rejected:
            notes.append("removed_non_candidate_ids:" + "|".join(rejected))
        ids = [profile_id for profile_id in ids if profile_id in allowed]
        if saw_no_match and not ids:
            ids = ["NO_MATCH"]
        ids = ids[:target_k]

    characters = canonical_characters(
        data.get("character_labels", data.get("characters", []))
    )
    if ids == ["NO_MATCH"] and not characters:
        characters = ["NO_MATCH"]
        notes.append("filled_no_match_character_label")
    answer, truncated = _limit_words(_as_text(data.get("answer", "")))
    if truncated:
        notes.append("answer_truncated_to_100_words")
    evidence = _as_text(data.get("evidence", ""))

    return Prediction(
        profile_ids=tuple(ids),
        character_labels=tuple(characters),
        answer=answer,
        evidence=evidence,
        notes="; ".join(notes),
    )


def retrieval_only_prediction(
    question: Question,
    candidates: Sequence[tuple[Profile, float]],
) -> Prediction:
    selected = list(candidates[: question.target_k])
    if not selected:
        return Prediction(
            profile_ids=("NO_MATCH",),
            character_labels=("NO_MATCH",),
            answer="No matching profile was retrieved.",
            evidence="Retrieval-only mode; no language model was called.",
            notes="retrieval_only",
        )

    characters: list[str] = []
    for profile, _ in selected:
        for label in (
            profile.character_name,
            profile.secondary_character_name,
        ):
            if label and label not in characters:
                characters.append(label)
    return Prediction(
        profile_ids=tuple(profile.profile_id for profile, _ in selected),
        character_labels=tuple(characters),
        answer="Profiles selected directly from retrieval ranking.",
        evidence="Retrieval-only mode; no language model was called.",
        notes="retrieval_only",
    )


def score_prediction(
    system_name: str,
    question: Question,
    run_number: int,
    prediction: Prediction,
    latency_ms: float,
    extra_notes: str = "",
) -> dict[str, Any]:
    ranks = list(prediction.profile_ids[:5])
    ranks.extend([""] * (5 - len(ranks)))
    gold = set(question.gold_profile_ids)
    is_no_match = question.no_match_expected or gold == {"NO_MATCH"}

    hits: list[int | str] = []
    seen: set[str] = set()
    for index, profile_id in enumerate(ranks):
        if index >= question.target_k:
            hits.append("")
            continue
        if not profile_id or profile_id == "NO_MATCH" or profile_id in seen:
            hits.append(0)
        else:
            hits.append(int(profile_id in gold))
            seen.add(profile_id)

    relevant_retrieved = sum(value for value in hits if isinstance(value, int))
    returned_count = sum(
        1
        for profile_id in ranks[: question.target_k]
        if profile_id and profile_id != "NO_MATCH"
    )

    if is_no_match:
        no_match_correct = int(
            ranks[0] == "NO_MATCH" and all(not value for value in ranks[1:])
        )
        precision = float(no_match_correct)
        recall = float(no_match_correct)
        hit_at_k = no_match_correct
        mrr = float(no_match_correct)
        exact_set = no_match_correct
    else:
        no_match_correct = ""
        precision = (
            relevant_retrieved / question.target_k
            if question.target_k
            else 0.0
        )
        recall = (
            relevant_retrieved / question.gold_count
            if question.gold_count
            else 0.0
        )
        hit_at_k = int(relevant_retrieved > 0)
        mrr = 0.0
        for index, value in enumerate(hits, start=1):
            if value == 1:
                mrr = 1.0 / index
                break
        exact_set = int(precision == 1.0 and recall == 1.0)

    returned_characters = "|".join(prediction.character_labels)
    expected_characters = "|".join(question.gold_character_labels)
    notes = "; ".join(
        value for value in (prediction.notes, extra_notes) if value
    )

    return {
        "System": SYSTEM_DISPLAY[system_name],
        "Question_ID": question.question_id,
        "Run": run_number,
        "Rank_1": ranks[0],
        "Rank_2": ranks[1],
        "Rank_3": ranks[2],
        "Rank_4": ranks[3],
        "Rank_5": ranks[4],
        "Returned_Character_Labels": returned_characters,
        "Response_Text": prediction.response_text,
        "Latency_ms": round(latency_ms, 2),
        "Target_K": question.target_k,
        "Gold_Profile_IDs": "|".join(question.gold_profile_ids),
        "Gold_Count": question.gold_count,
        "Expected_Characters": expected_characters,
        "R1_Hit": hits[0],
        "R2_Hit": hits[1],
        "R3_Hit": hits[2],
        "R4_Hit": hits[3],
        "R5_Hit": hits[4],
        "Relevant_Retrieved": relevant_retrieved,
        "Returned_Count": returned_count,
        "Precision_at_K": round(precision, 6),
        "Recall_at_K": round(recall, 6),
        "Hit_at_K": hit_at_k,
        "MRR": round(mrr, 6),
        "Exact_Set_Match": exact_set,
        "No_Match_Correct": no_match_correct,
        "Character_Exact_Match": int(
            returned_characters == expected_characters
        ),
        "Faithfulness_0_2": "",
        "Notes": notes,
    }


def _aggregate(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    run_ids = {
        int(record.get("run", record["row"].get("Run", 1)))
        for record in records
    }
    values: dict[str, Any] = {
        "rows": len(records),
        "runs": len(run_ids),
    }
    for metric in SUMMARY_METRICS:
        scoped_records = [
            record
            for record in records
            if not (
                metric in POSITIVE_ONLY_METRICS
                and record["row"].get("Gold_Profile_IDs") == "NO_MATCH"
            )
            and not (
                metric == "No_Match_Correct"
                and record["row"].get("Gold_Profile_IDs") != "NO_MATCH"
            )
        ]
        metric_values = [
            float(record["row"][metric])
            for record in scoped_records
            if record["row"].get(metric) not in ("", None)
        ]
        values[metric] = (
            round(fmean(metric_values), 6) if metric_values else None
        )
        per_run: dict[int, list[float]] = {}
        for record in scoped_records:
            raw_value = record["row"].get(metric)
            if raw_value in ("", None):
                continue
            run_number = int(
                record.get("run", record["row"].get("Run", 1))
            )
            per_run.setdefault(run_number, []).append(float(raw_value))
        run_means = [
            fmean(values_for_run)
            for values_for_run in per_run.values()
            if values_for_run
        ]
        values[f"{metric}_Run_StdDev"] = (
            round(pstdev(run_means), 6) if run_means else None
        )
    return values


def build_summary(
    records: Sequence[dict[str, Any]], metadata: dict[str, Any]
) -> dict[str, Any]:
    successful = [record for record in records if record.get("status") == "ok"]
    systems = sorted(
        {record["system"] for record in records},
        key=lambda name: SYSTEM_ORDER.index(name),
    )
    groups = list(
        dict.fromkeys(record["query_group"] for record in successful)
    )

    overall = {
        SYSTEM_DISPLAY[system]: _aggregate(
            [record for record in successful if record["system"] == system]
        )
        for system in systems
    }
    by_group = {
        SYSTEM_DISPLAY[system]: {
            group: _aggregate(
                [
                    record
                    for record in successful
                    if record["system"] == system
                    and record["query_group"] == group
                ]
            )
            for group in groups
        }
        for system in systems
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "metadata": metadata,
        "record_count": len(records),
        "successful_count": len(successful),
        "error_count": len(records) - len(successful),
        "overall": overall,
        "by_query_group": by_group,
        "metric_scope": {
            "positive_questions_only": sorted(POSITIVE_ONLY_METRICS),
            "all_questions": ["Exact_Set_Match", "Latency_ms"],
            "no_match_questions_only": ["No_Match_Correct"],
        },
        "faithfulness_note": (
            "Faithfulness_0_2 is intentionally blank for manual evaluation."
        ),
    }


def write_outputs(
    records: Sequence[dict[str, Any]],
    output_dir: Path,
    metadata: dict[str, Any],
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "system_results.csv"
    csv_temporary = output_dir / "system_results.csv.tmp"
    with csv_temporary.open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=RESULT_HEADERS)
        writer.writeheader()
        for record in records:
            writer.writerow(
                {header: record["row"].get(header, "") for header in RESULT_HEADERS}
            )
    csv_temporary.replace(csv_path)

    summary_path = output_dir / "summary.json"
    summary_temporary = output_dir / "summary.json.tmp"
    summary_temporary.write_text(
        json.dumps(
            build_summary(records, metadata),
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    summary_temporary.replace(summary_path)
    return csv_path, summary_path
