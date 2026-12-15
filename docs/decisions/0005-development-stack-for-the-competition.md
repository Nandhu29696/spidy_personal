# 0005. Development stack for the competition build

- **Status:** Proposed. Waiting for the user's decision. The current stack stays until then.
- **Phase:** 0 (10 Dec 2026)

## Context

On 10 Dec 2026 the user pasted a "Recommended development stack" table:

| Area | Proposed |
|---|---|
| Web | Next.js + TypeScript |
| Mobile | React Native |
| Core backend | Java Spring Boot |
| AI backend | Python FastAPI |
| Messaging | RabbitMQ |
| Event streaming | Apache Kafka |
| Database | PostgreSQL |
| Vector search | pgvector |
| Cache | Redis |
| Infrastructure | Terraform |
| Containers | Docker |
| Orchestration | Kubernetes |

The build prompt fixes the stack at Expo React Native (web and Android) plus FastAPI, and the blueprint agrees:

- §9 picks Azure Container Apps rather than Kubernetes for a one-developer team.
- §7622 lists "Kafka or any message broker; Kubernetes" as [Future], for 5+ engineers.
- PostgreSQL with pgvector, Redis, Docker and Terraform are already in the blueprint's Phase 1 plan (§9, §26).

The submission date is 15 Dec 2026, five days away. There are 75 backend tests and one shared Expo codebase serves both the web and the Android app.

## Options

1. **Keep Expo + FastAPI** for the competition, and adopt the parts of the table the blueprint already plans: PostgreSQL + pgvector, Redis, Docker and Terraform in Phase 1.
2. **Adopt the whole table now.** That means a Next.js web app beside the Expo app, a Spring Boot core service beside FastAPI, RabbitMQ, Kafka and Kubernetes.
3. **Adopt it after the competition** as a later decision, once there are users and a team.

## Decision (proposed)

Option 1 for 15 Dec, and Option 3 is open for later.

Rewriting the backend in Java or splitting the web app would discard tested, working code (approval signing, the Guardian, the planner, the MCP server), and it cannot be re-tested before the deadline. For one developer, Kafka, RabbitMQ and Kubernetes add operations work and no feature the judges would see.

| Table item | Where it stands |
|---|---|
| PostgreSQL | Built, on Neon |
| pgvector, Redis | Planned for Phase 1/2 |
| Terraform | Planned for the Phase 1 Azure move |
| Docker | Built: one image on Render |
| React Native | Built, through Expo |
| Python FastAPI | Built |
| Next.js, Spring Boot, RabbitMQ, Kafka, Kubernetes | [Future] |

## Consequences

- Nothing in the code changes because of this record.
- If the user chooses Option 2, the Phase 0 to 3 plan in blueprint §24 must be re-estimated before any work starts.
