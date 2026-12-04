# Nexus Hermes handoff to Tensor's durable Qwen queue

The Nexus coordinator can submit a bounded text request to the existing
isolated Tensor worker over a local Unix socket. Native Hermes delegation
runs its child inside the coordinator process, so it needs this transport
to reach the worker's separate UID and network namespace. The worker uses
its existing pinned SSH route and Tensor's existing FIFO broker. Tensor
remains responsible for visual standby, the GPU lease, and model cleanup.

The worker runs as UID 28081 and accepts socket peers from coordinator UID
10000. The coordinator verifies the worker UID. The only shared directory
is dedicated to the socket and its startup lock. The worker submits
tool-free text with an 8192-byte input limit and a 256-token output limit.
The deployed synchronous Tensor provider remains available to the worker's
existing isolated cards. See [the handoff manual](../../man/nexus/hermes-tensor-handoff.1).

## Worker deployment and preflight

The existing `hermes-tensor-production-worker` was replaced once with the
same image ID `sha256:42ac9170169cec1bfcba674606ed7127016c84586573f3f3e96a720a0128dca7`,
start command, configuration, resource limits and worker-owned mounts. Its
own anonymous `/opt/data` volume was retained. The additional bind is
`/srv/containers/data/hermes/data/runtime/tensor-handoff` on Nexus at
`/run/tensor-handoff` in the worker. The coordinator already sees this path
at `/opt/data/runtime/tensor-handoff` through its existing mount. The bind
source is owned by 28081:10000 with mode 2710 and no inherited ACL. It
allows the coordinator to traverse the directory and connect to the
mode-0660 socket. The administrator installed the module at the existing
read-only adapter mount from [the owned source](../../shared/hermes-worker/model-providers/tensor-ssh/__main__.py).

The initial process in the replacement was inert. The Nexus operator
attached the same default-drop IPv4/IPv6 fence before launching the
module. Live inspection found a read-only root, zero capabilities, no
new privileges, no Docker socket, no coordinator credential file and no
production Kanban database. A gateway-UID probe reached the worker and
Tensor rejected an unknown result UUID without admitting inference. A
connection made from a different UID was dropped. Five focused protocol
tests passed and the worker's help and manual rendered.

## Native delegation evidence

On the exact coordinator image, a network-isolated Hermes one-shot with the
pinned Advanced Delegation plugin and an authenticated UID-28081 fixture
socket carried a bounded analyst brief and returned a cited result to the
loopback coordinator. Four coordinator adapter tests covered input bounds,
tool-free dispatch, durable receipt recovery, and transport replay.

The same Hermes one-shot in a disposable container at UID 10000 submitted
one synthetic task through the live worker and Tensor broker. The child
returned a pending receipt after 9.66 seconds and the coordinator finished
its turn. The private receipt identified the same job in Tensor. Readback
showed zero attempts, an older embedding job still first in FIFO, and
normal GPU ownership with no lease. The live GPU ownership preflight
returned false during visual standby while desktop GPU clients were still
active. The existing transient FIFO worker was already checking admission
while standby continued. It can take the same job after GPU eligibility
returns and the older embedding clears the head. The native result lookup
from a second fresh Hermes one-shot on December 4 returned the same
pending receipt without submitting another job. Recovery of completed
model output and ordinary-session Qwen evidence remain pending. The
synthetic job receipt for later lookup is in the existing protected Nexus
recovery directory at `/var/backups/homelab/hermes/native-delegation/tensor-fixture-receipt`.

In a separate one-shot with the socket absent, the native child reported
unavailability in 0.29 seconds. The loopback coordinator used its existing
deterministic tool, independently verified the fixture and returned a
final answer. Only the configured coordinator and the local Tensor
adapter were selected. The fallback decision was scripted for this check.

## Startup and rollback

The existing worker keeps its manual lifecycle and restart policy `no`.
After a worker start, check that its initial process is inert. Attach this
fence to the worker's new network namespace using Nexus operator authority
and verify the complete ruleset before launching the module.

```nft
table inet hermes_worker {
  chain output {
    type filter hook output priority -200; policy drop;
    ip daddr 192.168.1.3 tcp dport 22 counter accept
  }
  chain input {
    type filter hook input priority -200; policy drop;
    ip saddr 192.168.1.3 tcp sport 22 ct state established counter accept
  }
}
```

Start the module in the existing container.

```sh
docker exec -d --env PYTHONPATH=/worker/plugins/model-providers:/opt/hermes \
  hermes-tensor-production-worker /opt/hermes/.venv/bin/python -B -m tensor-ssh
```

Verify that `worker.sock` is owned by 28081:10000 with mode 0660 and that
the coordinator's UID can complete a result lookup. New submissions use a
fresh request UUID. If a receipt is lost, replay the exact request UUID
and prompt to recover it. Otherwise use the opaque job ID to retrieve the
result after the originating conversation or worker has exited. Pending
is expected outside visual standby. The handoff does not request a desktop
transition.

To roll back, stop coordinator submissions and let any active Tensor job
reach normal cleanup. Stop the replacement and restore the retained,
stopped `hermes-tensor-production-worker-before-handoff` under the original
name. Verify the network fence in its new namespace before dispatching
anything. The original is still configured to start inert. Keep the durable
Tensor database, payloads and results in place. No coordinator restart or
Tensor migration is needed for worker rollback.
