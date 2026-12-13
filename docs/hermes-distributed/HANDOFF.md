# Distributed Hermes — current handoff

**Current stage:** Stage 1 implementation is next. Stage 0 audit/docs were published at `adbf49b3f4cf906b89a9c4ce2c8efc38937cca49`. No new Stage 1 functionality has been implemented or deployed by this Git documentation update.

**AUTHORITATIVE INSTRUCTION: [EXECUTION.md](EXECUTION.md).** It contains the user's complete current architecture, autonomy, staging and testing preferences. **Read it first.** It supersedes the Stage 0-era instructions requiring extra fresh-chat checks, independent stage-start permissions, repeated audits and large pre-implementation test cohorts. The baseline audit and historical observations remain in [BASELINE.md](BASELINE.md), [ARCHITECTURE.md](ARCHITECTURE.md), [DECISIONS.md](DECISIONS.md) and [BENCHMARKS.md](BENCHMARKS.md).

## What Stage 0 established (do not re-audit routinely)

- Nexus Hermes gateway and frontier access available, Qdrant adapter online, 4,096-dimensional cosine collection. First broad retrieval returned a sourced but insufficient fragment; **quality was not established**.
- Tensor Hermes v1.0.3 defaults to Ollama Qwen3.5 27B; CUDA available, managed llama.cpp inactive at audit. Existing guarded Tensor worker path should be reused.
- Qubit Hermes v1.0.0 installed; inference server not observed running. Optional worker only.
- Nexus Grafana/Prometheus present; Tensor and Qubit exporter scrapes were down at audit.
- Nexus runtime image/config diverges from tracked Compose; check owning revision only when changing that service.
- Stage 0 made no production changes.

## Immediate next action

**Implement Stage 1 Qdrant-first general assistant behavior.** Use readbacks only where needed to edit the specific feature; do not turn this into another Stage 0 or stop after a verification-only prompt. Work in an isolated branch. Finish Stage 1, perform one real end-to-end question, commit locally and update this handoff with actual results. Proceed through Stages 2–6 as directed by [EXECUTION.md](EXECUTION.md) without repeated start-stage authorization. Ask for explicit approval only before pushes, merges, production service/config changes, destructive operations, or other specified boundaries.

**No production change has been authorized by this documentation commit.** If Stage 1 cannot become live without deployment approval, prepare the complete scoped change and request that approval once; do not claim the deployed feature works until activated and checked.
