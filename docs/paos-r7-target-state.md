# PAOS R7: Hermes as an agentic capability

Parent target-state record: https://github.com/SemantikViking/personal-agentic-os/issues/529

Hermes predates Personal Agent OS (PAOS). In the target state, Hermes remains a focused agent/runtime capability that is incorporated into PAOS. It is not a competing top-level operating system or canonical control plane.

## Boundary

PAOS owns the canonical target state and the provider-neutral contracts for:

- identity and capability registration;
- work, routing, authority, approvals and termination;
- state, evaluation, telemetry and release admission;
- cross-capability composition and user-facing governance.

Hermes owns implementation-specific agent/runtime behaviour behind those contracts. Hermes may provide agentic execution, classification, queueing, triage and other focused capabilities, but it must not establish a second canonical work or release system.

## Runtime direction

The persistent Hermes workload should be portable to the Hetzner runtime. The Mac should retain only explicitly local edge responsibilities, such as browser, localhost or desktop-permission bridges. Codex Cloud is an additional execution target for delegated coding and test tasks when a published cloud environment is appropriate.

The first migration group is:

- hermes-core;
- hermes-admin;
- their Tailscale/network companions;
- the required state, data, observability and recovery boundaries.

## Required evidence

1. PAOS/Hermes capability and authority contracts are documented.
2. Hetzner CPU, RAM, disk, network, persistence, backup, observability and rollback capacity is verified.
3. Mac-local bind mounts and desktop dependencies are either removed, isolated as edge adapters, or explicitly replaced.
4. Migration is staged with parity checks, health checks and rollback.
5. Secrets remain outside GitHub and are supplied through the approved mounted 1Password environment mechanism.
6. The final deployment is governed by PAOS release and maturity controls.

## Urgency

The current 8 GB Mac mini is under sustained RAM, swap and Docker contention. Moving persistent runtime workloads off the Mac is an urgent reliability and usability improvement.
