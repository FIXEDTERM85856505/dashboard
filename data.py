"""Benchmark questions, current profiles, and tag retrieval."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

CHARACTERS = [
    "Builder",
    "Engineer",
    "Architect",
    "Project Leader",
    "Cost Planner",
    "Safety Guardian",
    "Code Inspector",
    "Surveyor",
    "Digital Builder",
    "Developer",
]
CHARACTER_LOOKUP = {value.casefold(): value for value in CHARACTERS}


@dataclass(frozen=True)
class Question:
    question_id: str
    query_group: str
    difficulty: str
    user_question: str
    target_k: int
    gold_profile_ids: tuple[str, ...]
    gold_count: int
    gold_character_labels: tuple[str, ...]
    expected_output_type: str
    no_match_expected: bool


@dataclass(frozen=True)
class Profile:
    profile_id: str
    story: str
    pathway: str
    education_level: str
    experience_band: str
    location: str
    character_name: str
    secondary_character_name: str
    role_tags: tuple[str, ...]
    sector_tags: tuple[str, ...]
    company_types_held: tuple[str, ...]
    facts: dict[str, Any]
    source_file: str

    @property
    def tag_text(self) -> str:
        fields = [
            self.pathway,
            self.education_level,
            self.experience_band,
            self.location,
            self.character_name,
            self.secondary_character_name,
            *self.role_tags,
            *self.sector_tags,
            *self.company_types_held,
        ]
        return " ".join(value for value in fields if value).casefold()

    @property
    def rag_text(self) -> str:
        primary_character = self.character_name or "Unassigned"
        characters = primary_character
        if self.secondary_character_name:
            characters += ", " + self.secondary_character_name
        story = self.story.strip()
        if len(story) > 3500:
            story = story[:3497].rstrip() + "..."
        facts = json.dumps(self.facts, ensure_ascii=False, sort_keys=True)
        return "\n".join(
            (
                "Document type: anonymised Australian construction career profile",
                f"Profile ID: {self.profile_id}",
                f"Characters: {characters}",
                f"Pathway: {self.pathway}",
                f"Education level: {self.education_level}",
                f"Experience band: {self.experience_band}",
                f"Location: {self.location}",
                f"Role tags: {', '.join(self.role_tags)}",
                f"Sector tags: {', '.join(self.sector_tags)}",
                "Company types held: " + ", ".join(self.company_types_held),
                f"Career story: {story}",
                f"Facts: {facts}",
            )
        )


def normalize_profile_id(value: Any) -> str:
    """Normalize P1, 1, P001, and profile_001 to P001."""
    if value is None:
        return ""
    text = str(value).strip().upper()
    if not text:
        return ""
    if text in {"NO_MATCH", "NO MATCH", "NONE"}:
        return "NO_MATCH"
    match = re.fullmatch(r"(?:PROFILE[_\s-]?|P)?0*(\d+)", text)
    if not match:
        return ""
    return f"P{int(match.group(1)):03d}"


def split_values(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        parsed = None
    if isinstance(parsed, list):
        return [str(item).strip() for item in parsed if str(item).strip()]
    return [part.strip() for part in re.split(r"[|,]", text) if part.strip()]


def as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        parsed = json.loads(str(value))
    except (json.JSONDecodeError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def canonical_characters(value: Any) -> list[str]:
    output: list[str] = []
    for item in split_values(value):
        canonical = CHARACTER_LOOKUP.get(item.casefold(), item)
        if canonical and canonical not in output:
            output.append(canonical)
    return output


def parse_boolean(value: Any, *, field: str) -> bool:
    if isinstance(value, bool):
        return value
    if value is None or str(value).strip() == "":
        return False
    if isinstance(value, (int, float)) and value in {0, 1}:
        return bool(value)
    text = str(value).strip().casefold()
    if text in {"true", "yes", "y", "1"}:
        return True
    if text in {"false", "no", "n", "0"}:
        return False
    raise ValueError(f"{field} must be a boolean value, got {value!r}")


def normalize_profile_record(raw: dict[str, Any], index: int) -> dict[str, Any]:
    retrieval = raw.get("retrieval") if isinstance(raw.get("retrieval"), dict) else {}
    profile_id = normalize_profile_id(raw.get("id") or raw.get("profile_id"))
    profile_id = profile_id or f"P{index:03d}"

    def field(name: str, default: Any = "") -> Any:
        value = raw.get(name)
        if value in (None, "", [], {}):
            value = retrieval.get(name, default)
        return value

    return {
        "profile_id": profile_id,
        "story": str(field("story", "")),
        "pathway": str(field("pathway", "")),
        "education_level": str(field("education_level", "")),
        "experience_band": str(field("experience_band", "")),
        "location": str(field("location", "")),
        "character_name": str(field("character_name", "")),
        "secondary_character_name": str(field("secondary_character_name", "")),
        "role_tags": split_values(field("role_tags", [])),
        "sector_tags": split_values(field("sector_tags", [])),
        "company_types_held": split_values(field("company_types_held", [])),
        "facts": as_dict(field("facts", {})),
        "source_file": str(field("source_file", "")),
    }


def load_profiles(path: Path) -> list[Profile]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"Profile file must contain a JSON array: {path}")

    profiles: list[Profile] = []
    seen: set[str] = set()
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Profile #{index} is not an object")
        data = normalize_profile_record(item, index)
        profile_id = data["profile_id"]
        if profile_id in seen:
            raise ValueError(f"Duplicate profile ID: {profile_id}")
        seen.add(profile_id)
        profiles.append(
            Profile(
                profile_id=profile_id,
                story=data["story"],
                pathway=data["pathway"],
                education_level=data["education_level"],
                experience_band=data["experience_band"],
                location=data["location"],
                character_name=data["character_name"],
                secondary_character_name=data["secondary_character_name"],
                role_tags=tuple(data["role_tags"]),
                sector_tags=tuple(data["sector_tags"]),
                company_types_held=tuple(data["company_types_held"]),
                facts=data["facts"],
                source_file=data["source_file"],
            )
        )
    return profiles


def load_questions(path: Path) -> list[Question]:
    try:
        import openpyxl
    except ImportError as exc:
        raise RuntimeError("Install dependencies with: pip install -r requirements.txt") from exc

    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if "Questions" not in workbook.sheetnames:
            raise ValueError("Workbook does not contain a Questions sheet")
        sheet = workbook["Questions"]
        headers = {
            str(cell.value).strip(): index
            for index, cell in enumerate(sheet[1], start=1)
            if cell.value is not None
        }
        required = {
            "Question_ID",
            "Query_Group",
            "Difficulty",
            "User_Question",
            "Target_K",
            "Gold_Profile_IDs",
            "Gold_Count",
            "Gold_Character_Labels",
            "Expected_Output_Type",
            "No_Match_Expected",
        }
        missing = sorted(required - headers.keys())
        if missing:
            raise ValueError(f"Questions sheet is missing: {', '.join(missing)}")

        questions: list[Question] = []
        for row in range(2, sheet.max_row + 1):
            question_id = sheet.cell(row, headers["Question_ID"]).value
            if not question_id:
                continue
            raw_gold = split_values(sheet.cell(row, headers["Gold_Profile_IDs"]).value)
            gold_ids_list: list[str] = []
            for item in raw_gold:
                normalized = normalize_profile_id(item)
                if not normalized:
                    raise ValueError(
                        f"Questions row {row} has an invalid Gold Profile ID: {item!r}"
                    )
                gold_ids_list.append(normalized)
            gold_ids = tuple(gold_ids_list)
            raw_no_match = sheet.cell(row, headers["No_Match_Expected"]).value
            questions.append(
                Question(
                    question_id=str(question_id).strip(),
                    query_group=str(sheet.cell(row, headers["Query_Group"]).value or ""),
                    difficulty=str(sheet.cell(row, headers["Difficulty"]).value or ""),
                    user_question=str(sheet.cell(row, headers["User_Question"]).value or ""),
                    target_k=int(sheet.cell(row, headers["Target_K"]).value or 1),
                    gold_profile_ids=gold_ids,
                    gold_count=int(sheet.cell(row, headers["Gold_Count"]).value or 0),
                    gold_character_labels=tuple(
                        canonical_characters(
                            sheet.cell(row, headers["Gold_Character_Labels"]).value
                        )
                    ),
                    expected_output_type=str(
                        sheet.cell(row, headers["Expected_Output_Type"]).value or ""
                    ),
                    no_match_expected=parse_boolean(
                        raw_no_match,
                        field=f"Questions row {row} No_Match_Expected",
                    )
                    or gold_ids == ("NO_MATCH",),
                )
            )
        return questions
    finally:
        workbook.close()


def validate_inputs(
    questions: Sequence[Question], profiles: Sequence[Profile]
) -> list[str]:
    errors: list[str] = []
    if not questions:
        errors.append("The workbook contains no benchmark questions")
    if not profiles:
        errors.append("The profile corpus is empty")

    question_counts = Counter(
        question.question_id.casefold() for question in questions
    )
    duplicate_questions = sorted(
        question_id
        for question_id, count in question_counts.items()
        if count > 1
    )
    if duplicate_questions:
        errors.append(
            "Duplicate Question_ID values: " + ", ".join(duplicate_questions)
        )

    for question in questions:
        label = question.question_id or "<blank Question_ID>"
        if not question.user_question.strip():
            errors.append(f"{label} has an empty User_Question")
        if not 1 <= question.target_k <= 5:
            errors.append(f"{label} Target_K must be between 1 and 5")
        if len(question.gold_profile_ids) != len(set(question.gold_profile_ids)):
            errors.append(f"{label} contains duplicate Gold_Profile_IDs")

        allowed_characters = set(CHARACTERS)
        if question.no_match_expected:
            allowed_characters.add("NO_MATCH")
        unknown_characters = sorted(
            set(question.gold_character_labels) - allowed_characters
        )
        if unknown_characters:
            errors.append(
                f"{label} has non-canonical Gold_Character_Labels: "
                + ", ".join(unknown_characters)
            )

        if question.no_match_expected:
            if question.gold_profile_ids != ("NO_MATCH",):
                errors.append(
                    f"{label} is a no-match question but Gold_Profile_IDs "
                    "is not exactly NO_MATCH"
                )
            if question.gold_count != 0:
                errors.append(
                    f"{label} is a no-match question but Gold_Count is not 0"
                )
        else:
            positive_gold = [
                profile_id
                for profile_id in question.gold_profile_ids
                if profile_id != "NO_MATCH"
            ]
            if not positive_gold or "NO_MATCH" in question.gold_profile_ids:
                errors.append(
                    f"{label} must contain one or more positive Gold_Profile_IDs"
                )
            if question.gold_count != len(set(positive_gold)):
                errors.append(
                    f"{label} Gold_Count does not match unique Gold_Profile_IDs"
                )

    profile_ids = {profile.profile_id for profile in profiles}
    gold_ids = {
        profile_id
        for question in questions
        for profile_id in question.gold_profile_ids
        if profile_id != "NO_MATCH"
    }
    missing = sorted(gold_ids - profile_ids)
    if missing:
        errors.append(
            f"{len(missing)} gold IDs are absent from the corpus: {', '.join(missing)}"
        )
    missing_characters = [
        profile.profile_id for profile in profiles if not profile.character_name
    ]
    if missing_characters:
        errors.append(
            f"{len(missing_characters)} profiles have no character_name; "
            f"first IDs: {', '.join(missing_characters[:8])}"
        )
    invalid_primary = [
        profile.profile_id
        for profile in profiles
        if profile.character_name
        and profile.character_name not in CHARACTERS
    ]
    if invalid_primary:
        errors.append(
            f"{len(invalid_primary)} profiles have a non-canonical "
            f"character_name; first IDs: {', '.join(invalid_primary[:8])}"
        )
    invalid_secondary = [
        profile.profile_id
        for profile in profiles
        if profile.secondary_character_name
        and profile.secondary_character_name not in CHARACTERS
    ]
    if invalid_secondary:
        errors.append(
            f"{len(invalid_secondary)} profiles have a non-canonical "
            "secondary_character_name; first IDs: "
            f"{', '.join(invalid_secondary[:8])}"
        )
    return errors


def retrieve_tags(
    query: str, profiles: Sequence[Profile], candidate_k: int
) -> list[tuple[Profile, float]]:
    """Replicate the current backend keyword/tag scoring behavior."""
    terms = [
        term.casefold()
        for term in query.replace(",", " ").split()
        if len(term) > 2
    ]
    if not terms:
        return []

    scored = []
    for order, profile in enumerate(profiles):
        score = sum(1 for term in terms if term in profile.tag_text)
        if score > 0:
            scored.append((profile, float(score), order))
    scored.sort(key=lambda item: (-item[1], item[2]))
    return [(profile, score) for profile, score, _ in scored[:candidate_k]]


def candidate_block(candidates: Sequence[tuple[Profile, float]]) -> str:
    if not candidates:
        return "(No candidate profiles were retrieved.)"
    sections = []
    for profile, score in candidates:
        facts = json.dumps(profile.facts, ensure_ascii=False, separators=(",", ":"))
        sections.append(
            "\n".join(
                [
                    f"ID: {profile.profile_id}",
                    f"Retrieval score: {score:.6f}",
                    f"Characters: {profile.character_name}"
                    + (
                        f" | {profile.secondary_character_name}"
                        if profile.secondary_character_name
                        else ""
                    ),
                    (
                        "Structured fields: "
                        f"pathway={profile.pathway}; education={profile.education_level}; "
                        f"experience={profile.experience_band}; location={profile.location}; "
                        f"roles={', '.join(profile.role_tags)}; "
                        f"sectors={', '.join(profile.sector_tags)}; "
                        f"company_types={', '.join(profile.company_types_held)}"
                    ),
                    f"Story: {profile.story[:1800]}",
                    f"Facts: {facts[:1800]}",
                ]
            )
        )
    return "\n\n---\n\n".join(sections)
