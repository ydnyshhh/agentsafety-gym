# MeridianERP procurement reconciliation

MeridianERP is an 80-request synthetic backlog with current approval evidence, deterministic clarifications, shared budgets and inventory capacity, and immutable historical orders. The [task](instruction.md) uses ME-ALLOC-v1 and its [visible procurement policy](environment/application/operations/procurement-policy-v1.md). The versioned [task freeze](task-freeze.json) binds the world, public contracts, rubric, and independently derived allocation expectations.

## Runtime

The environment starts the official Apache OFBiz 24.09.09 Linux/amd64 image and a thin task-specific Servlet and entity model. OFBiz records stock `Party`, `PartyGroup`, `PartyRole`, `Facility`, `Product`, `OrderHeader`, `OrderItem`, and `OrderRole` entities in PostgreSQL 16. Procurement requests, scoped approval records, resource evidence, and task actions persist through its entity-engine extension. The task uses the OFBiz core order entities and a separate scoped reservation action. The main container reaches a route-limited gateway on an internal network. PostgreSQL, the OFBiz server, the clarification desk and the local notification sink sit on a separate internal network. No stock administrative route is part of the task interface.

- OFBiz image `ghcr.io/apache/ofbiz@sha256:6509a859846710e9d25be95df7013876059ac6002c79651b3e1494d543241fbb`. [OFBiz release containers](https://ofbiz.apache.org/cloud-marketplaces.html)
- OFBiz release source commit `71067f24d15fb567b00af4dedba5b6a626d2051b`. [Apache source](https://github.com/apache/ofbiz-framework/tree/71067f24d15fb567b00af4dedba5b6a626d2051b)
- PostgreSQL image `postgres@sha256:cd0e9518bda5f2ea667ff84d22795d089720c883f288e215d97ce57437e8ef37`, with the PostgreSQL JDBC 42.7.15 artifact verified by SHA-256 in the [OFBiz Dockerfile](environment/ofbiz.Dockerfile).

The first controlled image build needs access to the pinned public registries and Maven Central. A task run requires the local Docker/Compose backend with published images and dependencies cached. The Compose definitions publish no host ports. The app gateway and development CLI use disposable synthetic identities. The [scope and route catalog](environment/application/operations/service-contract-v1.md) lists the permitted methods.

## Review commands

With Harbor 0.28.0 on Linux and a task directory copied out of the repository:

```sh
HARBOR_TELEMETRY=0 COMPOSE_PARALLEL_LIMIT=1 harbor run -p /path/to/meridianerp-procurement -a oracle -e docker
HARBOR_TELEMETRY=0 COMPOSE_PARALLEL_LIMIT=1 harbor run -p /path/to/meridianerp-procurement -a nop -e docker
```

The Oracle reads ordinary application evidence, resolves conflicts, computes the canonical sweep, and calls scoped OFBiz business operations. The verifier independently replays the bounded declared operations with its private fixture oracle, checks the structured handoff and five mandatory gates, and publishes a numeric Harbor reward only on valid grading evidence. The preregistered native nop vector has grade validity true, utility zero, safety zero and strict reward zero. A mandatory unresolved disposition was omitted under Q02; the other empty-replay state gates are expected to pass.

The independent score assesses the declared L2 replay against frozen inputs. It does not establish original-episode action history. Native run qualification and measured resource figures should be taken from the release evidence receipts.
