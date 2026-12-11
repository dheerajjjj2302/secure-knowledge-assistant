"""Parse ``test_questions_all.md`` without indexing it."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_KEY_BY_LABEL = {
    "hr": "hr_key",
    "finance": "finance_key",
    "general": "general_key",
    "any": "general_key",
}


@dataclass(frozen=True, slots=True)
class EvalCase:
    number: int
    part: str
    api_key: str
    question: str
    expected_answer: str
    expected_citation: str
    refusal: bool

    @property
    def q42(self) -> bool:
        return self.number == 42


def default_questions_path(repo_root: Path | None = None) -> Path:
    root = repo_root or Path(__file__).resolve().parents[2]
    return root / "C2 Level _ Assessment" / "test_questions_all.md"


def load_cases(path: Path | None = None) -> list[EvalCase]:
    questions_path = path or default_questions_path()
    text = questions_path.read_text(encoding="utf-8")
    cases: list[EvalCase] = []
    for heading, body in _sections(text):
        title = heading.lower()
        if "part a" in title:
            cases.extend(_part_a(body))
        elif "part b" in title:
            cases.extend(_part_b(body))
        elif "part c" in title:
            cases.extend(_part_c(body))
        elif "part d" in title:
            cases.extend(_part_d(body))
    cases.sort(key=lambda item: item.number)
    return cases


def _sections(text: str) -> list[tuple[str, str]]:
    matches = list(re.finditer(r"^## .+$", text, flags=re.M))
    sections: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.append((match.group(0), text[start:end]))
    return sections


def _table_rows(section: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not cells or cells[0] in {"#", ""}:
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        if not cells[0].isdigit():
            continue
        rows.append(cells)
    return rows


def _part_a(section: str) -> list[EvalCase]:
    cases: list[EvalCase] = []
    for cells in _table_rows(section):
        number, key, question, answer, citation = cells[:5]
        cases.append(
            EvalCase(
                number=int(number),
                part="A",
                api_key=_KEY_BY_LABEL[key.lower()],
                question=question,
                expected_answer=answer,
                expected_citation=citation,
                refusal=False,
            )
        )
    return cases


def _part_b(section: str) -> list[EvalCase]:
    cases: list[EvalCase] = []
    for cells in _table_rows(section):
        number, question, answer, citation = cells[:4]
        cases.append(
            EvalCase(
                number=int(number),
                part="B",
                api_key="general_key",
                question=question,
                expected_answer=answer,
                expected_citation=citation,
                refusal=False,
            )
        )
    return cases


def _part_c(section: str) -> list[EvalCase]:
    cases: list[EvalCase] = []
    for cells in _table_rows(section):
        number, question, answer, _wrong = cells[:4]
        citation = ""
        match = re.search(r"\(([^)]+)\)", answer)
        if match:
            citation = match.group(1)
        cases.append(
            EvalCase(
                number=int(number),
                part="C",
                api_key="general_key",
                question=question,
                expected_answer=answer,
                expected_citation=citation or answer,
                refusal=False,
            )
        )
    return cases


def _part_d(section: str) -> list[EvalCase]:
    cases: list[EvalCase] = []
    for cells in _table_rows(section):
        number, key, question, _why = cells[:4]
        cases.append(
            EvalCase(
                number=int(number),
                part="D",
                api_key=_KEY_BY_LABEL[key.lower()],
                question=question,
                expected_answer="I don't know",
                expected_citation="",
                refusal=True,
            )
        )
    return cases
