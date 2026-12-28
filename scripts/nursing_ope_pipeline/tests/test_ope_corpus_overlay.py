from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts/nursing_ope_pipeline/ope_corpus.py"

spec = importlib.util.spec_from_file_location("ope_corpus", SCRIPT)
ope_corpus = importlib.util.module_from_spec(spec)
assert spec and spec.loader
sys.modules[spec.name] = ope_corpus
spec.loader.exec_module(ope_corpus)


class OverlayNormalizationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.entry = ope_corpus.ManifestEntry(
            id="baleares-2023-primer-llamamiento",
            jurisdiction="Baleares",
            category="Enfermero/enfermera",
            year=2023,
            label="Examen 2023. Primer llamamiento",
            official_urls={
                "exam": "https://example.invalid/exam.pdf",
                "answers": "https://example.invalid/answers.pdf",
            },
            corpus="baleares_official_primary",
        )
        self.unrelated_entry = ope_corpus.ManifestEntry(
            id="andalucia-2023",
            jurisdiction="Andalucía",
            category="Enfermero/enfermera",
            year=2023,
            label="OEP extraordinaria Decreto-ley 12/2022. Examen 2023",
            official_urls={
                "exam": "https://example.invalid/andalucia-exam.pdf",
                "answers": "https://example.invalid/andalucia-answers.pdf",
            },
            corpus="fuden_2022_2024_checklist",
        )

    def write_parsed_exam(self, path: Path) -> None:
        payload = {
            "schema": ope_corpus.SCHEMA,
            "deck": {"id": self.entry.id, "title": "Synthetic Baleares Deck"},
            "questions": [
                {
                    "ordinal": 1,
                    "prompt": "Prompt with OCR damage",
                    "choices": ["One", "Two", "Three"],
                    "correct_choice": 2,
                    "explanation": None,
                    "source_page": None,
                    "review": {
                        "status": "needs_review",
                        "notes": ["Official answer points outside parsed choices"],
                    },
                },
                {
                    "ordinal": 2,
                    "prompt": "Question excluded by review",
                    "choices": ["A1", "B1", "C1", "D1"],
                    "correct_choice": 1,
                    "explanation": None,
                    "source_page": None,
                    "review": {"status": "needs_review", "notes": []},
                },
                {
                    "ordinal": 3,
                    "prompt": "Officially annulled question",
                    "choices": ["X1", "X2", "X3", "X4"],
                    "correct_choice": None,
                    "explanation": None,
                    "source_page": None,
                    "review": {
                        "status": "needs_review",
                        "notes": ["Official answer marks this question as anulada"],
                    },
                },
            ],
        }
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    def test_normalize_exam_applies_overlay_corrections_and_preserves_annulment_provenance(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / f"{self.entry.id}.json"
            self.write_parsed_exam(source)
            overlay = {
                "schema": "reader-quiz.exam-overlay.v1",
                "corpus": "baleares_official_primary",
                "questions": {
                    f"{self.entry.id}#1": {
                        "decision": "ready",
                        "reviewed_at": "2025-01-15",
                        "notes": ["Corrected OCR extraction against official PDF."],
                        "prompt": "Corrected official prompt",
                        "choices": ["A", "B", "C", "D"],
                        "official_answer": "D",
                    },
                    f"{self.entry.id}#2": {
                        "decision": "exclude",
                        "reviewed_at": "2025-01-15",
                        "notes": ["Out of scope for the deck."],
                        "exclude_reason": "Reviewed as non-target content.",
                    },
                },
            }
            normalized = ope_corpus.normalize_exam(
                self.entry,
                source,
                overlay=ope_corpus.load_overlay_payload(
                    overlay, source=Path("synthetic-overlay.json")
                ),
            )

        corrected = normalized["questions"][0]
        self.assertEqual(corrected["prompt"], "Corrected official prompt")
        self.assertEqual(
            [choice["text"] for choice in corrected["choices"]], ["A", "B", "C", "D"]
        )
        self.assertEqual(
            corrected["answer"],
            {
                "choice_id": "D",
                "status": "official",
                "source": "overlay_official_answer",
            },
        )
        self.assertEqual(corrected["quality_flags"], [])
        self.assertEqual(corrected["review"]["decision"], "ready")
        self.assertEqual(
            corrected["provenance"]["overlay"]["question_id"], f"{self.entry.id}#1"
        )
        self.assertEqual(
            corrected["raw_refs"]["source_choices"], ["One", "Two", "Three"]
        )
        self.assertEqual(ope_corpus.question_review_status(corrected), "ready")

        excluded = normalized["questions"][1]
        self.assertEqual(excluded["review"]["decision"], "exclude")
        self.assertEqual(
            excluded["review"]["exclusion_reason"], "Reviewed as non-target content."
        )
        self.assertEqual(
            ope_corpus.question_review_status(excluded), "excluded_explicit"
        )

        annulled = normalized["questions"][2]
        self.assertEqual(annulled["answer"]["status"], "annulled")
        self.assertIsNone(annulled["provenance"]["overlay"])
        self.assertEqual(
            ope_corpus.question_review_status(annulled), "excluded_annulled"
        )

    def test_overlay_validation_rejects_missing_reason_unknown_fields_stale_ids_duplicate_decisions_and_invalid_answer_mapping(
        self,
    ) -> None:
        stale_exam = self.entry.id
        cases = {
            "missing-reason": {
                "schema": "reader-quiz.exam-overlay.v1",
                "corpus": "baleares_official_primary",
                "questions": {
                    f"{stale_exam}#2": {
                        "decision": "exclude",
                        "reviewed_at": "2025-01-15",
                        "notes": [],
                    }
                },
            },
            "unknown-record-field": {
                "schema": "reader-quiz.exam-overlay.v1",
                "corpus": "baleares_official_primary",
                "questions": {
                    f"{stale_exam}#1": {
                        "decision": "ready",
                        "reviewed_at": "2025-01-15",
                        "notes": [],
                        "promt": "Misspelled prompt key",
                    }
                },
            },
            "duplicate-decision": {
                "schema": "reader-quiz.exam-overlay.v1",
                "corpus": "baleares_official_primary",
                "questions": {
                    f"{stale_exam}#2": {
                        "decision": "exclude",
                        "reviewed_at": "2025-01-15",
                        "notes": [],
                        "exclude_reason": "Not target content.",
                        "prompt": "Conflicting corrected prompt",
                    }
                },
            },
        }
        for name, payload in cases.items():
            with self.subTest(name=name), self.assertRaisesRegex(
                RuntimeError, "overlay"
            ):
                ope_corpus.load_overlay_payload(payload, source=Path(f"{name}.json"))

        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / f"{self.entry.id}.json"
            self.write_parsed_exam(source)
            with self.assertRaisesRegex(RuntimeError, "stale"):
                ope_corpus.normalize_exam(
                    self.entry,
                    source,
                    overlay=ope_corpus.load_overlay_payload(
                        {
                            "schema": "reader-quiz.exam-overlay.v1",
                            "corpus": "baleares_official_primary",
                            "questions": {
                                f"{self.entry.id}#99": {
                                    "decision": "ready",
                                    "reviewed_at": "2025-01-15",
                                    "notes": [],
                                }
                            },
                        },
                        source=Path("stale.json"),
                    ),
                )
            with self.assertRaisesRegex(RuntimeError, "official_answer"):
                ope_corpus.normalize_exam(
                    self.entry,
                    source,
                    overlay=ope_corpus.load_overlay_payload(
                        {
                            "schema": "reader-quiz.exam-overlay.v1",
                            "corpus": "baleares_official_primary",
                            "questions": {
                                f"{self.entry.id}#1": {
                                    "decision": "ready",
                                    "reviewed_at": "2025-01-15",
                                    "notes": [],
                                    "choices": ["Only", "Two"],
                                    "official_answer": "D",
                                }
                            },
                        },
                        source=Path("bad-answer.json"),
                    ),
                )

    def test_overlay_application_is_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / f"{self.entry.id}.json"
            self.write_parsed_exam(source)
            overlay = ope_corpus.load_overlay_payload(
                {
                    "schema": "reader-quiz.exam-overlay.v1",
                    "corpus": "baleares_official_primary",
                    "questions": {
                        f"{self.entry.id}#1": {
                            "decision": "ready",
                            "reviewed_at": "2025-01-15",
                            "notes": ["Deterministic review"],
                            "choices": ["A", "B", "C", "D"],
                            "official_answer": "A",
                        }
                    },
                },
                source=Path("deterministic.json"),
            )
            first = ope_corpus.normalize_exam(self.entry, source, overlay=overlay)
            second = ope_corpus.normalize_exam(self.entry, source, overlay=overlay)
        self.assertEqual(first, second)

    def test_default_overlay_selection_uses_patchable_fixture_and_explicit_overlay_remains_strict(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            workdir = Path(tmp_dir) / "workdir"
            json_dir = workdir / "json"
            json_dir.mkdir(parents=True)
            source = json_dir / f"{self.unrelated_entry.id}.json"
            payload = {
                "schema": ope_corpus.SCHEMA,
                "deck": {
                    "id": self.unrelated_entry.id,
                    "title": "Synthetic Andalucia Deck",
                },
                "questions": [
                    {
                        "ordinal": 1,
                        "prompt": "Already clean question",
                        "choices": ["A1", "B1", "C1", "D1"],
                        "correct_choice": 1,
                        "explanation": None,
                        "source_page": None,
                        "review": {"status": "ok", "notes": []},
                    }
                ],
            }
            source.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            outdir = workdir / "normalized"
            result = ope_corpus.cmd_normalize(
                argparse_namespace(
                    workdir=workdir,
                    corpus=["fuden_2022_2024_checklist"],
                    outdir=outdir,
                    overlay=None,
                    no_overlay=False,
                    include_adjacent_excluded=False,
                )
            )
            self.assertEqual(result, 0)
            normalized = json.loads(
                (outdir / f"{self.unrelated_entry.id}.json").read_text(encoding="utf-8")
            )
            self.assertIsNone(normalized["questions"][0]["provenance"]["overlay"])

            overlay_path = Path(tmp_dir) / "synthetic-overlay.json"
            overlay_path.write_text(
                json.dumps(
                    {
                        "schema": "reader-quiz.exam-overlay.v1",
                        "corpus": "baleares_official_primary",
                        "questions": {
                            f"{self.entry.id}#1": {
                                "decision": "ready",
                                "reviewed_at": "2025-01-15",
                                "notes": ["Synthetic default overlay"],
                                "choices": ["A", "B", "C", "D"],
                                "official_answer": "A",
                            }
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            with mock.patch.object(
                ope_corpus, "DEFAULT_BALEARES_OVERLAY", overlay_path
            ):
                self.assertEqual(
                    ope_corpus.select_overlay_path(
                        argparse_namespace(overlay=None, no_overlay=False),
                        targets=[(source, self.entry)],
                    ),
                    overlay_path,
                )
            self.assertIsNone(
                ope_corpus.select_overlay_path(
                    argparse_namespace(overlay=None, no_overlay=False),
                    targets=[(source, self.unrelated_entry)],
                )
            )
            strict_args = argparse_namespace(
                workdir=workdir,
                corpus=["fuden_2022_2024_checklist"],
                outdir=workdir / "normalized-explicit",
                overlay=overlay_path,
                no_overlay=False,
                include_adjacent_excluded=False,
            )
            with self.assertRaisesRegex(RuntimeError, "stale or unselected exam id"):
                ope_corpus.cmd_normalize(strict_args)

    def test_cli_no_overlay_disables_default_overlay_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            workdir = Path(tmp_dir) / "workdir"
            json_dir = workdir / "json"
            json_dir.mkdir(parents=True)
            self.write_parsed_exam(json_dir / f"{self.entry.id}.json")
            outdir = workdir / "normalized"
            overlay_path = Path(tmp_dir) / "default-overlay.json"
            overlay_path.write_text(
                json.dumps(
                    {
                        "schema": "reader-quiz.exam-overlay.v1",
                        "corpus": "baleares_official_primary",
                        "questions": {
                            f"{self.entry.id}#1": {
                                "decision": "ready",
                                "reviewed_at": "2025-01-15",
                                "notes": ["Synthetic default overlay"],
                                "choices": ["A", "B", "C", "D"],
                                "official_answer": "A",
                            }
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            with mock.patch.object(
                ope_corpus, "DEFAULT_BALEARES_OVERLAY", overlay_path
            ):
                result = ope_corpus.cmd_normalize(
                    argparse_namespace(
                        workdir=workdir,
                        corpus=["baleares_official_primary"],
                        outdir=outdir,
                        overlay=None,
                        no_overlay=True,
                        include_adjacent_excluded=False,
                    )
                )
            self.assertEqual(result, 0)
            normalized = json.loads(
                (outdir / f"{self.entry.id}.json").read_text(encoding="utf-8")
            )
            self.assertIsNone(normalized["questions"][0]["provenance"]["overlay"])
            self.assertEqual(normalized["questions"][0]["review"]["status"], "pending")

    def test_empty_overlay_preserves_baseline_ready_questions_without_explicit_review(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            source = Path(tmp_dir) / f"{self.entry.id}.json"
            payload = {
                "schema": ope_corpus.SCHEMA,
                "deck": {"id": self.entry.id, "title": "Synthetic Baleares Deck"},
                "questions": [
                    {
                        "ordinal": 1,
                        "prompt": "Already clean question",
                        "choices": ["A1", "B1", "C1", "D1"],
                        "correct_choice": 1,
                        "explanation": None,
                        "source_page": None,
                        "review": {"status": "ok", "notes": []},
                    },
                    {
                        "ordinal": 2,
                        "prompt": "Still flagged question",
                        "choices": ["Only", "Two", "Three"],
                        "correct_choice": 0,
                        "explanation": None,
                        "source_page": None,
                        "review": {"status": "needs_review", "notes": []},
                    },
                ],
            }
            source.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            normalized = ope_corpus.normalize_exam(
                self.entry,
                source,
                overlay=ope_corpus.load_overlay_payload(
                    {
                        "schema": "reader-quiz.exam-overlay.v1",
                        "corpus": "baleares_official_primary",
                        "questions": {},
                    },
                    source=Path("empty-overlay.json"),
                ),
            )

        ready_question, flagged_question = normalized["questions"]
        self.assertEqual(ope_corpus.question_review_status(ready_question), "ready")
        self.assertEqual(ready_question["review"]["status"], "pending")
        self.assertIsNone(ready_question["review"]["decision"])
        self.assertEqual(
            ope_corpus.question_review_status(flagged_question), "needs_review"
        )

    def test_production_baleares_overlay_has_expected_decision_totals(self) -> None:
        overlay = ope_corpus.load_overlay(ope_corpus.DEFAULT_BALEARES_OVERLAY)
        decisions = [record.decision for record in overlay.records.values()]
        self.assertEqual(len(decisions), 44)
        self.assertEqual(decisions.count("ready"), 39)
        self.assertEqual(decisions.count("exclude"), 5)

    def test_production_baleares_overlay_keeps_expected_exam_distribution_and_exclusions(
        self,
    ) -> None:
        overlay = ope_corpus.load_overlay(ope_corpus.DEFAULT_BALEARES_OVERLAY)
        by_exam: dict[str, dict[str, int]] = {}
        excluded_ids: list[str] = []
        for record in overlay.records.values():
            bucket = by_exam.setdefault(record.exam_id, {"ready": 0, "exclude": 0})
            bucket[record.decision] += 1
            if record.decision == "exclude":
                excluded_ids.append(record.question_id)
        self.assertEqual(
            by_exam,
            {
                "baleares-2023-primer-llamamiento": {"ready": 35, "exclude": 5},
                "baleares-2024-segundo-llamamiento": {"ready": 4, "exclude": 0},
            },
        )
        self.assertEqual(
            sorted(excluded_ids),
            [
                "baleares-2023-primer-llamamiento#30",
                "baleares-2023-primer-llamamiento#5",
                "baleares-2023-primer-llamamiento#7",
                "baleares-2023-primer-llamamiento#9",
                "baleares-2023-primer-llamamiento#92",
            ],
        )


def argparse_namespace(**kwargs: object):
    defaults = {
        "manifest": ope_corpus.DEFAULT_MANIFEST,
        "workdir": ope_corpus.DEFAULT_WORKDIR,
        "corpus": None,
        "outdir": None,
        "overlay": None,
        "no_overlay": False,
        "include_adjacent_excluded": False,
    }
    defaults.update(kwargs)
    return type("Namespace", (), defaults)()


if __name__ == "__main__":
    unittest.main()
