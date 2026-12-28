# Nursing OPE corpus pipeline

Host-side tooling for building a structured quiz corpus from official nursing OPE exam PDFs.

The firmware must not parse PDFs or general JSON on-device. This pipeline keeps network, PDF extraction,
manual correction, and source normalization on the development machine and emits a canonical JSON source that
can later be converted into the firmware `.quiz` artifact.

## Corpus separation

Do not mix sources silently. Every manifest entry has a `corpus` value:

- `baleares_official_primary`: same administration/category target; this is the highest-value corpus.
- `official_general_nursing_recency_candidate`: official general nursing exams from other administrations, used only
  when the Baleares corpus is too small or when curating the latest 37 official exams.
- `official_general_nursing_additional_source`: official general nursing exams discovered while researching, kept
  separate from the FUDEN checklist because they are extra calls, postponed calls, or otherwise non-checklist items.
- `fuden_2022_2024_checklist`: a checklist derived from FUDEN's public index; it is not content provenance and each
  entry still needs an official exam/answer source before use.
- `adjacent_enfermeria_excluded_by_default`: official nursing-adjacent material that is useful for analysis but must
  not be merged into the general Enfermero/a deck unless explicitly approved.

## Source priority

1. Official administration PDFs: exam booklet plus answer key.
2. Official college/union mirrors only when they link or mirror the original administration PDF.
3. Commercial indexes, such as FUDEN's 2022-2024 recopilatorio index, only as a checklist for which official
   PDFs still need to be located.

## Workflow

```bash
# Show corpus coverage and missing official URLs
python3 scripts/nursing_ope_pipeline/ope_corpus.py status

# Download all 37-checklist entries that already have official URLs
python3 scripts/nursing_ope_pipeline/ope_corpus.py download

# Also download verified 2025-or-later candidates for replacing older entries during recency curation
python3 scripts/nursing_ope_pipeline/ope_corpus.py download --include-candidates

# Also download additional official sources that are deliberately kept outside the 37-checklist
python3 scripts/nursing_ope_pipeline/ope_corpus.py download --include-additional

# Extract text from downloaded PDFs when a local extractor is available
python3 scripts/nursing_ope_pipeline/ope_corpus.py extract

# Parse every extracted exam/answer pair into canonical JSON
python3 scripts/nursing_ope_pipeline/ope_corpus.py parse-all

# Summarize parsed coverage joined with manifest metadata
python3 scripts/nursing_ope_pipeline/ope_corpus.py report

# Aggregate parsed quality metrics by corpus
python3 scripts/nursing_ope_pipeline/ope_corpus.py report --by-corpus

# Emit the same report as JSON for downstream tooling
python3 scripts/nursing_ope_pipeline/ope_corpus.py report --by-corpus --json

# Normalize parsed JSON into reader-quiz.exam-normalized.v1 files.
# Baleares uses the repository-local overlay contract by default.
python3 scripts/nursing_ope_pipeline/ope_corpus.py normalize

# Disable overlays for baselines/tests
python3 scripts/nursing_ope_pipeline/ope_corpus.py normalize --no-overlay

# Select an explicit overlay file
python3 scripts/nursing_ope_pipeline/ope_corpus.py normalize \
  --overlay scripts/nursing_ope_pipeline/overlays/baleares_official_primary.v1.json

# Include the adjacent corpus only when explicitly requested
python3 scripts/nursing_ope_pipeline/ope_corpus.py normalize --include-adjacent-excluded

# Restrict normalization to one or more corpora
python3 scripts/nursing_ope_pipeline/ope_corpus.py normalize \
  --corpus baleares_official_primary \
  --corpus official_general_nursing_recency_candidate

# Build a review queue from normalized files
python3 scripts/nursing_ope_pipeline/ope_corpus.py review-queue --only-needs-review

# Restrict the review queue to the primary Baleares corpus
python3 scripts/nursing_ope_pipeline/ope_corpus.py review-queue \
  --corpus baleares_official_primary \
  --only-needs-review

# Export a normalized exam into canonical quiz-source-v1 JSON (host-side adapter)
python3 scripts/nursing_ope_pipeline/normalized_to_quiz_source.py \
  .cache/nursing_ope/normalized/<exam-id>.json \
  .cache/nursing_ope/quiz-source/<exam-id>.json

# Convert quiz-source-v1 JSON into the firmware .quiz artifact
python3 tools/quiz/convert_quiz.py \
  .cache/nursing_ope/quiz-source/<exam-id>.json \
  .cache/nursing_ope/quiz/<exam-id>.quiz

# Or parse one exam text plus one answer-key text into canonical JSON
python3 scripts/nursing_ope_pipeline/ope_corpus.py parse \
  --exam-id baleares-2023-primer-llamamiento \
  --exam-text .cache/nursing_ope/text/baleares-2023-primer-llamamiento.exam.txt \
  --answer-text .cache/nursing_ope/text/baleares-2023-primer-llamamiento.answers.txt \
  --out .cache/nursing_ope/json/baleares-2023-primer-llamamiento.json
```

Parsed JSON stays in `.cache/nursing_ope/json`; normalized JSON stays in `.cache/nursing_ope/normalized` by default.
The review queue is written to `.cache/nursing_ope/review_queue.json` by default. Exported `quiz-source-v1` JSON and
`.quiz` artifacts are written to the paths passed on the command line. These cache outputs are host-side working
artifacts and should not be committed.


## Current curation status

After the last source sweep, the manifest contains:

- 37 checklist entries from the FUDEN public index.
- 13 checklist entries with official source URLs.
- 24 checklist entries still missing official sources.
- 7 verified 2025-or-later official recency candidates.
- 3 additional official sources kept separate from the checklist.

The normalized/review workflow now has complete Baleares overlay decisions and supports direct host-side export into
`quiz-source-v1` JSON before running the `.quiz` converter.

Final Baleares issue #7 curation totals:

- baseline flagged/reviewed questions: 44
- overlay decisions recorded: 39 `ready`, 5 explicit `exclude`
- total usable ready/exported questions after curation: 119
- official annulments: 0
- unresolved `needs_review`: 0
- per-exam exported counts: 47 for 2023, 72 for 2024

A restricted review queue may still list explicit exclusions as reviewed disposition records. Those entries are
reviewed outcomes, not unresolved review work.

```bash
python3 scripts/nursing_ope_pipeline/normalized_to_quiz_source.py \
  .cache/nursing_ope/normalized/baleares-2023-primer-llamamiento.json \
  .cache/nursing_ope/quiz-source/baleares-2023-primer-llamamiento.json

python3 tools/quiz/convert_quiz.py \
  .cache/nursing_ope/quiz-source/baleares-2023-primer-llamamiento.json \
  .cache/nursing_ope/quiz/baleares-2023-primer-llamamiento.quiz
```

Adapter policy:

- accepts only `reader-quiz.exam-normalized.v1` input;
- rejects duplicate JSON object keys before validation, including nested objects;
- exports only ready questions with four official choices and omits both officially annulled questions and explicit
  overlay exclusions;
- accepts both baseline-deterministically-ready questions and reviewed `decision: "ready"` questions, while rejecting
  unresolved questions, malformed `answer.choice_id` mappings, exams with `include_by_default: false`, and empty
  post-exclusion results;
- creates missing output parent directories and publishes deterministic pretty UTF-8 JSON with a trailing newline via
  same-directory atomic replacement, preserving an existing output unless the replacement fully succeeds.

## Overlay contract

`normalize` may apply a compact versioned overlay keyed by stable `<exam-id>#<ordinal>` IDs after base normalization
and before readiness is computed. The default Baleares contract lives at
`scripts/nursing_ope_pipeline/overlays/baleares_official_primary.v1.json` and records reviewed curation decisions for
the primary Baleares corpus.

```json
{
  "schema": "reader-quiz.exam-overlay.v1",
  "corpus": "baleares_official_primary",
  "questions": {
    "baleares-2023-primer-llamamiento#12": {
      "decision": "ready",
      "reviewed_at": "2025-01-15",
      "notes": ["Corrected OCR extraction against the official PDF."],
      "prompt": "...",
      "choices": ["...", "...", "...", "..."],
      "official_answer": "B"
    },
    "baleares-2024-segundo-llamamiento#38": {
      "decision": "exclude",
      "reviewed_at": "2025-01-15",
      "notes": ["Reviewed manually."],
      "exclude_reason": "Non-target content retained only for provenance."
    }
  }
}
```

Guardrails:

- unknown exam IDs, stale question ordinals, malformed records, duplicate/conflicting decisions, missing exclusion
  reasons, and invalid corrected answer mappings fail closed;
- official annulment is preserved and remains distinct from explicit overlay exclusions;
- a clean non-annulled question with four choices, an official answer, and no `quality_flags` remains ready without an
  explicit overlay record;
- a flagged non-annulled question becomes `ready` only through an explicit overlay `decision: "ready"` that leaves
  exactly four choices, a valid official answer, and no remaining `quality_flags`.

## Review queue shape

`review-queue` writes `reader-quiz.exam-review-queue.v1`. After Baleares curation, a restricted
`review-queue --only-needs-review --corpus baleares_official_primary` run still contains the five reviewed explicit
exclusions:

```json
{
  "schema": "reader-quiz.exam-review-queue.v1",
  "normalized_dir": ".cache/nursing_ope/normalized",
  "exam_count": 2,
  "review_item_count": 5,
  "corpora": [
    {
      "corpus": "baleares_official_primary",
      "exams": 2,
      "ready_exams": 2,
      "needs_review_exams": 0,
      "blocked_empty_exams": 0,
      "questions": 124,
      "ready_questions": 119,
      "needs_review_questions": 0,
      "excluded_annulled_questions": 0,
      "excluded_explicit_questions": 5
    }
  ],
  "exams": [
    {
      "id": "baleares-2023-primer-llamamiento",
      "corpus": "baleares_official_primary",
      "status": "ready",
      "questions": 52,
      "ready": 47,
      "needs_review": 0,
      "excluded_annulled": 0,
      "excluded_explicit": 5
    },
    {
      "id": "baleares-2024-segundo-llamamiento",
      "corpus": "baleares_official_primary",
      "status": "ready",
      "questions": 72,
      "ready": 72,
      "needs_review": 0,
      "excluded_annulled": 0,
      "excluded_explicit": 0
    }
  ],
  "review_items": [
    {
      "exam_id": "baleares-2023-primer-llamamiento",
      "corpus": "baleares_official_primary",
      "ordinal": 5,
      "status": "excluded_explicit",
      "review_decision": "exclude",
      "quality_flags": [],
      "answer_status": "out_of_range",
      "choice_count": 0,
      "prompt_preview": "...",
      "normalized_path": ".cache/nursing_ope/normalized/baleares-2023-primer-llamamiento.json"
    }
  ]
}
```

## PDF extraction dependencies

The script tries these extractors, in order:

1. `pypdf` Python package.
2. `pdftotext` command-line tool.

On Arch Linux, prefer system packages instead of `pip`:

```bash
# Recommended baseline: provides pdftotext and pdftoppm
sudo pacman -S poppler

# Needed for scanned/image-only PDFs or PDFs whose text layer extracts empty
sudo pacman -S tesseract tesseract-data-spa

# Alternative: makes the pypdf Python import available to system Python
sudo pacman -S python-pypdf
```

`pipx` is useful for Python applications, but it does not make library imports like `pypdf` available to
`python3 scripts/nursing_ope_pipeline/ope_corpus.py`. Use `poppler`/`pdftotext`, `python-pypdf`, or a local
virtualenv if you want Python-package isolation.

The extractor automatically falls back to `pdftoppm + tesseract` OCR when native text extraction returns less
than 200 characters. Re-run with `--force` after installing OCR support to replace short/empty text outputs:

```bash
python3 scripts/nursing_ope_pipeline/ope_corpus.py extract --force
```

Some scanned official PDFs are large and OCR can be slow. To keep a batch moving and leave image-only PDFs as
short/empty text for later manual OCR, disable OCR fallback:

```bash
python3 scripts/nursing_ope_pipeline/ope_corpus.py extract --no-ocr
```

If no extractor is installed, `download` still works and `extract` fails with an actionable message.

## Canonical parsed JSON shape

The parser emits a host-side editable source format, not the final firmware artifact:

```json
{
  "schema": "reader-quiz.exam-source.v1",
  "deck": {
    "id": "baleares-2023-primer-llamamiento",
    "title": "Baleares — Enfermero/enfermera — Examen 2023. Primer llamamiento",
    "jurisdiction": "Baleares",
    "category": "Enfermero/enfermera",
    "year": 2023,
    "source_urls": []
  },
  "questions": [
    {
      "ordinal": 1,
      "prompt": "...",
      "choices": ["...", "...", "...", "..."],
      "correct_choice": 0,
      "explanation": null,
      "source_page": null,
      "review": { "status": "needs_review", "notes": [] }
    }
  ]
}
```

All parser output starts as `needs_review`. Official PDFs differ enough that a human review pass is expected
before converting to `.quiz`.

## Normalized JSON shape

`normalize` does not create `.quiz` files. It reshapes parsed JSON into a corpus-aware, host-side normalized form and
records overlay review state when present:

```json
{
  "schema": "reader-quiz.exam-normalized.v1",
  "exam": {
    "id": "baleares-2023-primer-llamamiento",
    "title": "Baleares — Enfermero/enfermera — Examen 2023. Primer llamamiento",
    "jurisdiction": "Baleares",
    "category": "Enfermero/enfermera",
    "year": 2023,
    "label": "Examen 2023. Primer llamamiento",
    "corpus": "baleares_official_primary",
    "source_kind": "official_primary",
    "include_by_default": true,
    "official_urls": {
      "exam": "https://...",
      "answers": "https://...",
      "procedure": "https://..."
    }
  },
  "questions": [
    {
      "ordinal": 1,
      "prompt": "...",
      "choices": [
        { "id": "A", "text": "..." },
        { "id": "B", "text": "..." },
        { "id": "C", "text": "..." },
        { "id": "D", "text": "..." }
      ],
      "answer": {
        "choice_id": "A",
        "status": "official",
        "source": "official_answer_key"
      },
      "quality_flags": [],
      "review": {
        "status": "completed",
        "decision": "ready",
        "reviewed_at": "2025-01-15",
        "notes": ["Corrected against official PDF."],
        "exclusion_reason": null
      },
      "provenance": {
        "overlay": {
          "source": "scripts/nursing_ope_pipeline/overlays/baleares_official_primary.v1.json",
          "question_id": "baleares-2023-primer-llamamiento#1",
          "decision": "ready",
          "applied": ["prompt", "choices", "official_answer"]
        }
      },
      "raw_refs": {
        "parsed_json_path": ".cache/nursing_ope/json/baleares-2023-primer-llamamiento.json",
        "source_question_ordinal": 1,
        "source_prompt": "...",
        "source_choices": ["...", "...", "...", "..."],
        "source_correct_choice": 0,
        "source_explanation": null,
        "source_page": null,
        "review": { "status": "needs_review", "notes": [] }
      }
    }
  ],
  "parse_report": {
    "id": "baleares-2023-primer-llamamiento",
    "questions": 60,
    "choices_ok": 60,
    "choices_four": 60,
    "answers_or_anulada": 60,
    "anulada": 0,
    "answer_missing": 0,
    "noted": 0,
    "path": ".cache/nursing_ope/json/baleares-2023-primer-llamamiento.json",
    "source_schema": "reader-quiz.exam-source.v1"
  }
}
```

By default, normalization excludes `adjacent_enfermeria_excluded_by_default`. Pass
`--include-adjacent-excluded` only when that corpus is intentionally being studied as adjacent material.
