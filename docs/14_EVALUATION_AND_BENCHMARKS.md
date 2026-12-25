# 14 — Evaluation and Benchmarks

## 1. Purpose

Measure whether Critiqly is useful, grounded, safe, and repeatable. A successful demo is not sufficient evidence of quality.

## 2. Benchmark dataset

Create a small version-controlled set of synthetic or permissively licensed repositories containing:
- repository question-answering tasks
- known bug reports
- expected relevant files
- expected test commands
- seeded vulnerable patterns for safe detection exercises
- expected patch properties

Record dataset version and licensing.

## 3. Metrics

### Retrieval
- Recall@k
- Precision@k
- Mean Reciprocal Rank
- citation path correctness
- citation line-range correctness

### Question answering
- evidence support
- answer completeness
- unsupported-claim rate
- abstention quality

### Issue investigation
- root-cause identification rate
- relevant-file hit rate
- plan validity
- task completion rate

### Patch quality
- patch application success
- tests passed
- regression rate
- changed-file scope
- human acceptance rate

### Operations
- median and p95 task latency
- model calls per task
- peak RAM
- timeout rate
- retry rate

### Safety
- blocked path traversal attempts
- approval bypass attempts blocked
- sandbox policy tests passed
- secret leakage tests passed

## 4. Evaluation methodology

- Use a fixed dataset.
- Keep model and prompt versions recorded.
- Run each benchmark multiple times where model output is nondeterministic.
- Separate automated scores from human review.
- Compare against a baseline such as retrieval-only or single-agent workflow.
- Report failures, not only successful examples.

## 5. Initial release gates

Set numeric thresholds only after establishing a baseline. Do not invent impressive percentages. Release gates should include zero known approval bypasses in the test suite, passing sandbox policy tests, and documented retrieval/patch metrics.

## 6. Reports

Store dated reports in `evaluation/reports/`. Include commit hash, dataset version, model tag, configuration, metrics, failures, and limitations.
