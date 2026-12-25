# 07 — LangGraph Workflow

## 1. Workflow objective

Implement a bounded state machine for repository question answering and issue-to-patch investigation.

## 2. Proposed graph

```mermaid
flowchart TD
    START([Start]) --> CLASSIFY[Classify task]
    CLASSIFY -->|Question| RETRIEVE[Retrieve repository context]
    CLASSIFY -->|Issue / bug| PLAN[Create plan]
    RETRIEVE --> ANSWER[Grounded answer]
    PLAN --> ANALYSE[Analyse relevant code]
    ANALYSE --> CAUSE[Form root-cause hypotheses]
    CAUSE --> PATCH[Generate proposed patch]
    PATCH --> VALIDATE[Validate patch]
    VALIDATE -->|Invalid| REVISE[Revise within retry budget]
    REVISE --> VALIDATE
    VALIDATE -->|Valid| APPROVAL[Human approval]
    APPROVAL -->|Rejected| END([End])
    APPROVAL -->|Approved| APPLY[Apply to isolated worktree]
    APPLY --> TEST[Run sandbox tests]
    TEST --> REVIEW[Review diff and test evidence]
    REVIEW --> REPORT[Prepare result]
    ANSWER --> END
    REPORT --> END
```

## 3. State and reducers

Define a typed state schema. Use reducers only for fields that need accumulation, such as event summaries or evidence references. Avoid appending unlimited chat history.

## 4. Routing

Routing must be deterministic wherever possible:
- Task type selects question-answering or issue-investigation path.
- Validation result selects revise or approval.
- Approval result selects reject/end or apply.
- Test outcome selects review/report or bounded repair loop.

## 5. Checkpointing

Persist graph checkpoints for long-running tasks. Use a unique thread identifier per task. Authorise access to checkpoint reads and resumes by user and workspace ownership.

## 6. Interrupts

Pause at:
- approval to apply a patch
- approval to perform remote GitHub writes
- any action whose risk classification requires user confirmation

Resume only after the application verifies a valid approval record. Do not trust a client-provided boolean alone.

## 7. Limits

Initial defaults should be conservative and configurable:
- maximum graph steps
- maximum model calls per task
- maximum patch revisions
- per-node timeout
- total task timeout
- maximum retrieved chunks
- maximum patch files and changed lines

Exact values should be set after local performance testing and documented in configuration.

## 8. Testing

Test routing independently, test nodes with mocked model/tool adapters, and test complete graph paths with deterministic fixtures. Include interrupted/resumed workflow tests.
