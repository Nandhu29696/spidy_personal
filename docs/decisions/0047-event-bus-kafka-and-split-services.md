# 0047. An event bus with a Kafka driver, and the API, worker and notifications as separate services

- **Status:** Accepted (11 Dec 2026). The user's request of 11 Dec 2026 ("kafka, microservices"), and their word on 11 Dec 2026 to install Java and Kafka on D:. Tracker W78 (event bus with a Kafka driver) and W79 (split services).
- **Phase:** 1. Blueprint references: §8.1 (event-driven data: transactional outbox; Kafka rejected before Phase 5), §11.12 (worker), §24.10 (Kafka postponed until after the MVP), DIS-24.

## Context

- Events are written to the transactional outbox (`core.domain_events`, ADR 0012) in the same transaction as the change they record.
  - The worker reads them, runs their subscribers (which queue jobs: an expiry scan after a document is saved, a notice after an invitation is accepted) and marks them dispatched, all in one transaction.
  - So each event is acted on once, with one database and no other system.
- The blueprint keeps it that way until Phase 5 (§8.1, §24.10): "Postgres jobs and the outbox are enough at MVP scale."
- The user asked for Kafka and for microservices. They chose local first, free tiers only, and no Docker (its disk is on C:). They agreed to a Java runtime and Kafka being installed on D:.

## Decision

1. **The outbox stays the source of truth.**
   - Events are still written in the change's own transaction. Kafka never replaces that write.
   - `SPIDY_EVENT_BUS=outbox`, the default, changes nothing: the worker runs the subscribers as before. Tests, CI and Render stay on it.
2. **`SPIDY_EVENT_BUS=kafka` turns the worker into a relay** (`app/worker/runner.py`, `app/core/bus.py`).
   - The worker sends each undispatched event to the topic `spidy.domain-events`, then marks the events dispatched once Kafka has acknowledged them.
   - The producer is idempotent and waits for every in-sync replica (`acks=all`).
   - If Kafka does not acknowledge within 20 seconds, nothing is marked, the events wait in the outbox, and the tick goes on to schedules and jobs.
   - While an earlier send is still unsettled, the relay sends nothing more, so an outage does not pile up copies.
   - Each message carries what the outbox row carries: ids, the event type and the household. It never carries DC2 values.
   - Messages are keyed by household, so one household's events stay in order.
3. **The notifications service consumes the topic** (`app/services/notifications.py`, `python -m app.services.notifications`).
   - For each message, one transaction records the event id in `consumed_events` and runs the event's subscriber. These are the same functions the worker runs in outbox mode.
   - The Kafka offset is committed only after that transaction commits.
   - A message delivered twice finds its `consumed_events` row and is skipped. If handling fails, the transaction rolls back and the consumer goes back to that message.
   - Delivery is at least once, and each event is acted on once.
   - It runs as the worker (`app.worker`, or the worker role when `SPIDY_WORKER_DATABASE_URL` is set), because it writes `jobs`.
4. **`core.consumed_events`** (migration 0027): consumer name and event id, with the time.
   - RLS is forced; only the worker may read or write it (`app_is_worker()`).
   - The worker role gets SELECT and INSERT on it, and nothing more.
5. **Three services** (W79).
   - The API (`uvicorn app.main:app` with `SPIDY_WORKER_MODE=off`), the worker (`python -m app.worker`) and the notifications service each run as their own process.
   - They share the code, the settings and the database.
   - `scripts/run_services.py` starts all three locally with `SPIDY_EVENT_BUS=kafka`.
     - It checks that Kafka is reachable before starting anything.
     - It prefixes each line of output with the service's name.
     - It stops all three when one exits or on Ctrl+C.
   - They are not split by database: one database with RLS stays the security boundary (ADR 0009). A database per service would duplicate household data and its access rules.
6. **Local Kafka on D:**
   - Apache Kafka 4.4.0 runs in KRaft mode (no ZooKeeper), one node, listening on localhost only. It runs on an Eclipse Temurin 21 Java runtime.
   - Both are installed under `D:/dev`, with their checksums verified. Data is kept in `D:/dev/kafka-data`.
   - There is no Docker and no hosted Kafka (no free tier was chosen).
   - Setup and start commands are in `runapp.txt`.
7. **`aiokafka` 0.15.0** is the client. It is pure Python on asyncio, like the rest of the backend. `pip-audit` found no known vulnerabilities.

## Consequences

- **What it gives.** The pieces the user asked for: a message broker between the outbox and its consumers, and the API, worker and notifications running as separate services that can be scaled and restarted on their own.
- **What it costs.** A second system to run, with Java. In outbox mode none of it runs.
- **Tests.**
  - `tests/test_event_bus.py` covers the relay, the consumer, a message delivered twice, the bus down, a failed handler, a send that never ends, outbox mode unchanged and the choice of bus. These tests run on `MemoryBus`, an in-process stand-in with Kafka's delivery rules.
  - The same file has a test against a real broker, which is skipped unless `SPIDY_TEST_KAFKA_BOOTSTRAP` is set. It passed against the local Kafka.
  - The PostgreSQL isolation suite covers `consumed_events` under RLS and the worker role.
  - Every other test is pinned to outbox mode, whatever the local `.env` says.
- **Checked live on 11 Dec 2026**, with the three services on Supabase and local Kafka and synthetic accounts only:
  - a saved document went through the relay and the consumer to a finished expiry scan;
  - with Kafka stopped, events waited in the outbox and the worker kept running;
  - with Kafka started again, each event was acted on once, and the second copy was skipped.
  - The run found that a send to a stopped broker never ended and held up the worker. The time limit and the no-pile-up rule in decision 2 came from that.
  - The synthetic accounts were deleted afterwards.
- **DIS-24:** the blueprint postpones a message broker until after the MVP. Kafka is built here as an option, off by default, at the user's request. Render and CI stay on the outbox.
- **Not done:**
  - Hosted Kafka, and splitting the services on Render. Both need paid plans or a decision from the user.
  - A dead-letter topic: a message that keeps failing is tried again, with a pause between tries. Today's subscribers only queue jobs, so a failure means the database is down.
  - Webhooks and analytics consumers, which the blueprint lists as later outbox consumers.
