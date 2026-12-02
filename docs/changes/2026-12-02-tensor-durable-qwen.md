# Durable Qwen chat on Tensor

On December 2, 2026, Tensor gained an opt-in durable Qwen route through the
existing restricted SSH broker. The same transient user worker that serves
embedding batches now executes Qwen when that kind is at the head of the
shared queue. The existing GPU lock, lease, visual standby checks, and
llama.cpp service control the lifecycle. The queue publishes a result after
llama.cpp stops and the lease is released. No scheduler or persistent service
was added. The synchronous provider and desktop entry points keep their
existing admission paths.

The production delegation milestone `t_a0690eaf` was already done at
`beb7cbd`. Its three referenced cards were found on the isolated
`tensor-production-timing-acceptance` board. The retained worker ran only its
inert process at UID 28081. Its default-drop nftables namespace allowed TCP
only to Tensor port 22 and established replies. The broker socket was
listening and idle. The scheduling milestone `t_03648557` was unblocked.
The recorded Hermes worker tests were not rerun.

## Installed source and verification

The Ops implementation revision is `a63330c`. Tensor loads the queue and
existing worker from `~/.local/share/tensor-gpu/`, admission from
`~/.hermes/plugins/tensor-gpu-admission/__init__.py`, and the broker from
`/usr/local/libexec/hermes-tensor-inference`. Installed files matched that
revision. The queue migrated to schema 3 under the shared lock, preserving
all 71 existing completed records. The database quick check returned `ok`.

- Fifteen queue checks passed, including an existing fenced claim across
  migration and mixed FIFO behavior. Python compilation and man-page rendering passed.
- Two synthetic Qwen requests sent through the broker's relay completed in
  natural visual standby, once each. The second was observed pending during
  the first job's active state. Replay returned the original job ID. Separate
  broker connections retrieved both completed replies.
- A submission made while the shared lock was held stayed pending and was
  cancelled through the existing queue CLI. The broker returned its cancelled state.
- The transient worker returned to inactive, llama.cpp stopped, the broker
  had zero live connections, and the GPU lease returned to normal with zero
  owners. Inference was exercised without forcing a desktop transition.

Physical desktop-use deferral and resume were not exercised by the new live
run. The queue rejects active and unknown activity in its fixture checks.
No automatic restart trigger was added. A later submit or result poll can
wake the worker after interruption, and the fenced queue handles expired
claims. Chat request and result files remain in mode-0600 protected runtime
state. The broker man page describes the protocol and private job IDs.
MinerU's native conversion consumer and background TTS remain outside live
queue coverage.

## Targeted rollback

Stop durable submissions and allow any running chat to finish normal cleanup.
Cancel pending or retrying Qwen jobs with the existing queue CLI if they should
not run. Verify a normal GPU lease with zero owners and drain broker
connections. With the worker idle and its lock held, restore only the broker,
admission plugin, and embedding worker to their `beb7cbd` versions. Keep the
schema-3 queue script installed so existing records remain readable. No
schema downgrade or replacement of the live database is needed. Preserve the
private payloads and results when rolling back source.
