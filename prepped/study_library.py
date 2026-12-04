"""Wave 2.2 Study Reference Library: 2-Min Cheat Sheets, 8-Story STAR Bank Workbook, and GD & JAM Studio."""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from prepped.database import connect_database

# ---------------------------------------------------------------------------
# 1. Offline 2-Minute Pre-Interview Cheat Sheets (6 printable one-pagers)
# ---------------------------------------------------------------------------

CHEAT_SHEETS: tuple[dict[str, Any], ...] = (
    {
        "id": "dbms-acid-indexing",
        "title": "DBMS ACID, Isolation & Indexing",
        "category": "Core CS",
        "read_time_min": 2,
        "tagline": "Transactions, anomalies, B+ trees, composite indexes, MVCC, and WAL in 2 minutes.",
        "spoken_opener": (
            "Relational databases combine ACID transactions with B+ tree indexes so lookups stay O(log N) "
            "while WAL ensures crash durability and MVCC lets readers avoid blocking writers."
        ),
        "sections": [
            {
                "heading": "ACID in 20 Seconds",
                "bullets": [
                    "Atomicity: All-or-nothing rollback on failure via undo/WAL logs.",
                    "Consistency: Every committed state obeys schema constraints + application invariants.",
                    "Isolation: Concurrent transactions do not corrupt each other's intermediate state.",
                    "Durability: Committed writes survive crashes because WAL is fsynced before commit ACK.",
                ],
            },
            {
                "heading": "SQL Isolation Levels vs. Anomalies",
                "bullets": [
                    "Read Uncommitted -> allows Dirty Reads, Non-Repeatable Reads, Phantoms (avoid in prod).",
                    "Read Committed (Postgres default) -> blocks Dirty Reads; allows Non-Repeatable & Phantoms.",
                    "Repeatable Read (MySQL InnoDB default) -> pins snapshot; blocks Non-Repeatable Reads (watch Write Skew).",
                    "Serializable -> strict sequential equivalence; highest contention & retry aborts.",
                ],
            },
            {
                "heading": "B+ Tree Indexing & Query-Plan Rules",
                "bullets": [
                    "Why B+ Tree: High fan-out (3–4 disk hops for millions of rows) + linked leaf nodes for fast range scans.",
                    "Leftmost Prefix Rule: Index (a, b, c) speeds up (a), (a,b), (a,b,c) — NOT (b) or (c) alone. Put equality cols before range cols.",
                    "Covering Index: Includes all WHERE + SELECT columns -> Index-Only Scan without touching heap pages.",
                    "Write Cost: Every extra index slows INSERT/DELETE/indexed UPDATE and bloats RAM buffer pool.",
                ],
            },
            {
                "heading": "MVCC, WAL & N+1 Quick Fixes",
                "bullets": [
                    "MVCC keeps row versions so readers see a snapshot without write locks; needs VACUUM to clear dead-tuple bloat.",
                    "Fix N+1 loops with eager JOIN or batched `WHERE id IN (...)` + pagination; verify with EXPLAIN ANALYZE.",
                ],
            },
        ],
        "viva_traps": [
            (
                "Why does `LEFT JOIN orders o ... WHERE o.status = 'paid'` drop unmatched users?",
                "Filtering a right-table column in WHERE discards NULL rows and silently turns LEFT JOIN into INNER JOIN. Put the filter in the ON clause.",
            ),
            (
                "When can adding an index actually make a database slower?",
                "On write-heavy tables (every INSERT/UPDATE must rebalance the B+ tree) or low-cardinality boolean columns where the planner chooses a sequential scan anyway.",
            ),
            (
                "How do you stop double-spending under Read Committed without switching the whole DB to Serializable?",
                "Use an atomic conditional update (`UPDATE accounts SET bal = bal - 500 WHERE id = ? AND bal >= 500`) or row-level `SELECT ... FOR UPDATE`.",
            ),
        ],
    },
    {
        "id": "os-threads-deadlocks",
        "title": "OS Threads, Deadlocks & Virtual Memory",
        "category": "Core CS",
        "read_time_min": 2,
        "tagline": "Processes vs threads, Coffman conditions, locks, paging, TLB, and thrashing.",
        "spoken_opener": (
            "Processes isolate virtual address spaces for fault safety, whereas threads share heap memory "
            "for fast communication at the cost of synchronization bugs like races and deadlocks."
        ),
        "sections": [
            {
                "heading": "Process vs. Thread Contrast",
                "bullets": [
                    "Process owns: isolated virtual address space, file descriptors, PID, PCB.",
                    "Thread owns: private call stack, CPU registers, program counter; shares heap, code, globals.",
                    "Context switch cost: Process switch flushes/tags TLB + cold caches; sibling thread switch keeps same address space.",
                ],
            },
            {
                "heading": "Deadlock: 4 Coffman Conditions & Real Fixes",
                "bullets": [
                    "All 4 required: Mutual Exclusion, Hold & Wait, No Preemption, Circular Wait.",
                    "Best production prevention: Break Circular Wait with strict global lock ordering (`lock(min(a,b))` then `lock(max(a,b))`).",
                    "Databases use wait-for-graph detection + abort one victim transaction rather than static Banker's algorithm.",
                ],
            },
            {
                "heading": "Mutex vs. Binary Semaphore vs. Spinlock",
                "bullets": [
                    "Mutex: Strict thread ownership -> supports priority inheritance (fixes priority inversion).",
                    "Binary Semaphore: Cross-thread signalling primitive with no ownership (Producer -> Consumer).",
                    "Spinlock: Busy-waits burning CPU; wins ONLY on multicore when lock hold time < 2 context switches. Never hold across I/O.",
                ],
            },
            {
                "heading": "Virtual Memory, Paging, TLB & Thrashing",
                "bullets": [
                    "Translation: CPU virtual addr -> MMU checks TLB cache -> on miss walks multi-level page table -> physical frame + offset.",
                    "Page fault: Minor (page already in RAM / Copy-on-Write fork) vs Major (slow disk read).",
                    "Thrashing: Working set exceeds RAM -> constant swapping -> adding more processes makes CPU utilization drop further.",
                ],
            },
        ],
        "viva_traps": [
            (
                "Why can't `kill -9` remove a Unix Zombie process?",
                "A zombie has already exited and only occupies a PID table slot waiting for its parent to call wait(). You must reap/signal the parent process.",
            ),
            (
                "How does `fork()` avoid copying 4GB of parent RAM immediately?",
                "Copy-on-Write (CoW): parent and child share read-only physical pages until either process writes to a page, triggering a minor fault copy.",
            ),
            (
                "Why does a spinlock deadlock instantly on a single-core non-preemptive CPU?",
                "The spinning waiter hogs the only core forever so the lock holder can never be scheduled to release the lock.",
            ),
        ],
    },
    {
        "id": "http-tcp-tls-lifecycle",
        "title": "HTTP, TCP, DNS & TLS 1.3 Lifecycle",
        "category": "Core CS",
        "read_time_min": 2,
        "tagline": "URL-to-DOM wire trace, TCP handshake/teardown, HTTP/2 vs HTTP/3, auth cookies vs JWT.",
        "spoken_opener": (
            "Every HTTPS request walks DNS resolution, a TCP 3-way handshake, a 1-RTT TLS 1.3 key exchange, "
            "and HTTP framing over keep-alive or QUIC streams before the browser renders the response."
        ),
        "sections": [
            {
                "heading": "End-to-End Wire Flow (URL -> DOM)",
                "bullets": [
                    "1. DNS: Browser cache -> OS cache -> Recursive resolver (Root -> TLD -> Authoritative) -> cached by TTL.",
                    "2. TCP 3-Way Handshake: SYN -> SYN-ACK -> ACK (full-duplex byte stream; SYN cookies defend floods).",
                    "3. TLS 1.3 (1-RTT): Ephemeral Diffie-Hellman key share + CA-signed X.509 cert -> derive fast symmetric AES/ChaCha20 key.",
                    "4. HTTP & Render: Method + headers + body -> server handler -> status code (2xx/4xx/5xx) -> DOM/CSSOM paint.",
                ],
            },
            {
                "heading": "TCP vs. UDP & HTTP/1.1 → HTTP/2 → HTTP/3",
                "bullets": [
                    "TCP: Ordered, lossless, flow control (rwnd) + congestion control (cwnd); 4-step FIN teardown + TIME_WAIT (2×MSL).",
                    "UDP: Connectionless 8-byte header; ideal for VoIP/live video/DNS where stale retransmits hurt worse than drops.",
                    "HTTP/1.1 (L7 HoL blocking) -> HTTP/2 (multiplexed streams over 1 TCP socket; 1 lost TCP packet stalls all streams) -> HTTP/3 (QUIC over UDP; independent stream recovery + Wi-Fi/5G migration).",
                ],
            },
            {
                "heading": "HTTP Status Codes & Method Safety",
                "bullets": [
                    "401 Unauthorized (not logged in) vs 403 Forbidden (logged in, no permission) vs 429 Too Many Requests.",
                    "500 App Exception vs 502 Bad Gateway (invalid upstream response) vs 504 Gateway Timeout (upstream hung).",
                    "Safe & Idempotent: GET/HEAD · Idempotent only: PUT/DELETE · Neither: POST (add Idempotency-Key for payments).",
                ],
            },
            {
                "heading": "Auth Cookies vs. JWT & CORS",
                "bullets": [
                    "HttpOnly Secure SameSite session cookies give instant revocation via Redis/DB; stateless JWTs skip DB lookups but cannot revoke early without a denylist.",
                    "Never put long-lived tokens in localStorage (XSS theft risk). CORS is browser-enforced; non-simple requests trigger OPTIONS preflight.",
                ],
            },
        ],
        "viva_traps": [
            (
                "Why does HTTPS use asymmetric crypto during handshake and symmetric crypto for payload?",
                "Asymmetric crypto (RSA/ECDH) solves identity & key exchange over untrusted networks, while symmetric AES-GCM/ChaCha20 is orders of magnitude faster for bulk HTTP data.",
            ),
            (
                "Why does TCP keep closed sockets in TIME_WAIT?",
                "Lasts 2×MSL so delayed duplicate packets from the old connection cannot corrupt a new socket on the same port and to re-ACK if the final ACK dropped.",
            ),
            (
                "Does CORS protect your API from curl or Python scripts?",
                "No—CORS is enforced strictly by web browsers. Server APIs still need proper authentication, authorization, and rate limiting.",
            ),
        ],
    },
    {
        "id": "system-design-numbers",
        "title": "System Design Numbers & Bottlenecks",
        "category": "System Design",
        "read_time_min": 2,
        "tagline": "Back-of-the-envelope latencies, caching, sharding ladder, queues, and p99 tail latency.",
        "spoken_opener": (
            "Good SDE-1 system design starts with constraints and real bottlenecks—using simple math, "
            "pragmatic scaling stages, and explicit trade-offs before reaching for distributed complexity."
        ),
        "sections": [
            {
                "heading": "Latency & Scale Numbers to Keep Handy",
                "bullets": [
                    "RAM lookup: ~100 ns · NVMe SSD random read: ~0.1 ms · Redis same-AZ: ~0.5–1 ms · Postgres indexed query: ~2–10 ms.",
                    "Same-region HTTP hop: ~1–3 ms · Cross-continent RTT: ~100–200 ms.",
                    "1M daily active users × 10 req/day ≈ 10M req/day ≈ ~115 avg RPS (~350–500 peak RPS). 1 day = 86,400s ≈ 10^5s.",
                ],
            },
            {
                "heading": "Pragmatic Scaling Ladder (Don't Jump Straight to Sharding!)",
                "bullets": [
                    "Stage 1: Modular monolith + single SQL primary + proper composite indexes + connection pool (PgBouncer).",
                    "Stage 2: Static assets/media on Object Storage (S3/R2) + CDN with pre-signed uploads + Redis Cache-Aside.",
                    "Stage 3: Async queues (RabbitMQ/Kafka) for heavy/slow work + DB Read Replicas (route recent writes to primary).",
                    "Stage 4: Horizontal DB Sharding (consistent hashing + high-cardinality shard key like user_id/tenant_id—never created_at).",
                ],
            },
            {
                "heading": "Caching, Stampedes & Rate Limiting",
                "bullets": [
                    "Cache-Aside (lazy load, resilient) vs Write-Through (fresh reads, slower writes) vs Write-Back (fast writes, crash loss risk).",
                    "Stop Cache Stampede: Singleflight/mutex coalescing + jittered TTLs + short-TTL L1 local cache for hot keys.",
                    "Distributed Rate Limiter: Redis + atomic Lua script (Token Bucket for bursts or Sliding Window Counter) -> HTTP 429 + Retry-After.",
                ],
            },
            {
                "heading": "Queues, Idempotency & p99 Tail Latency",
                "bullets": [
                    "Distributed queues deliver at-least-once; enforce Idempotency-Key via DB UNIQUE constraint + exponential backoff with jitter + Dead-Letter Queue.",
                    "Fan-out math: 10 parallel backend calls each 1% slow -> 1 - 0.99^10 ≈ 9.6% of user requests hit tail latency! Use metrics (detect), traces (pinpoint), logs (debug).",
                ],
            },
        ],
        "viva_traps": [
            (
                "Why is CAP theorem's Partition Tolerance (P) not a choice you can turn off?",
                "Network partitions inevitably happen in real distributed systems, so you only choose CP (consistency/abort) vs AP (availability/eventual reconciliation) during a partition.",
            ),
            (
                "Why does sharding by `created_date` break write scaling?",
                "100% of today's new inserts land on the single newest shard, creating a hot-shard bottleneck while older shards sit idle.",
            ),
            (
                "Why can blind retries without backoff or circuit breakers take down a recovering service?",
                "Synchronized retries multiply load (retry storm) on an already saturated dependency, turning a brief blip into a cascading outage.",
            ),
        ],
    },
    {
        "id": "big-o-tradeoffs",
        "title": "Big-O & DSA Pattern Trade-Offs",
        "category": "DSA",
        "read_time_min": 2,
        "tagline": "Input-size complexity map, data structure costs, and spoken invariant triggers.",
        "spoken_opener": (
            "Before coding, I read the input constraints to narrow the target Big-O, name the invariant "
            "that eliminates redundant work, and state the time-versus-space trade-off aloud."
        ),
        "sections": [
            {
                "heading": "Constraint N → Target Time Complexity (~10^8 ops/sec)",
                "bullets": [
                    "N ≤ 20 -> O(2^N) or O(N!) Backtracking / Bitmask DP.",
                    "N ≤ 500 -> O(N^3) Floyd-Warshall / Interval DP.",
                    "N ≤ 5,000 -> O(N^2) 2D Grid DP / Pairwise scan.",
                    "N ≤ 2 × 10^5 -> O(N log N) Sorting, Heaps, Binary Search on Answer, Segment/Fenwick Tree — or O(N) Two Pointers / Sliding Window / Stack / Hash Map.",
                    "N ≤ 10^9+ -> O(log N) Binary Search / Fast Exponentiation or O(1) Math.",
                ],
            },
            {
                "heading": "Core Data Structure Costs (Avg / Worst)",
                "bullets": [
                    "Dynamic Array (vector/list): Index O(1), Push-back O(1) amort, Middle insert/delete O(N) · Best CPU cache locality.",
                    "Hash Map (unordered_map/dict): Lookup/Insert O(1) avg / O(N) worst · Unordered, ~0.7 load-factor resize.",
                    "Balanced BST (std::map/TreeMap): Lookup/Insert/Range successor O(log N) guaranteed · Sorted keys.",
                    "Binary Heap (priority_queue): Push/Pop O(log N), Peek O(1), Build-heap O(N) · Ideal for Top-K in O(N log K).",
                ],
            },
            {
                "heading": "Must-Know Pattern Switching Rules",
                "bullets": [
                    "Subarray sum = K: Non-negative -> Sliding Window O(N)/O(1) · Contains negatives -> Prefix Sum + Hash Map O(N)/O(N).",
                    "Shortest Path: Unweighted -> BFS O(V+E) · 0/1 weights -> 0-1 Deque BFS O(V+E) · Positive -> Dijkstra O((V+E) log V) · Negatives -> Bellman-Ford O(VE).",
                    "Next greater / histogram -> Monotonic Stack O(N) · Dynamic connectivity -> Union-Find O(α(N)) · Dependencies -> Kahn's Topo Sort O(V+E).",
                ],
            },
        ],
        "viva_traps": [
            (
                "What is the time complexity of building a heap from an unsorted array of N items?",
                "O(N) using bottom-up heapify (Floyd's algorithm), NOT O(N log N)—because most nodes sit near the leaves and sift down only 0–2 levels.",
            ),
            (
                "Why does Dijkstra fail silently when even one negative edge exists?",
                "Dijkstra greedily locks a popped node's distance assuming no future path can decrease it; a negative edge later can still shorten an already-settled node.",
            ),
            (
                "In 1D 0/1 Knapsack DP, why do you iterate capacity backwards while Unbounded Knapsack iterates forwards?",
                "Backwards reads dp[w - wt] from the previous item row (use at most once); forwards reads the already-updated current row (allows unlimited reuse).",
            ),
        ],
    },
    {
        "id": "oops-solid-design",
        "title": "OOPS, C++/Python Internals & SOLID",
        "category": "Core CS",
        "read_time_min": 2,
        "tagline": "Sharp OOPS contrasts, vtables, RAII, SOLID violations, and pragmatic design patterns.",
        "spoken_opener": (
            "Clean object-oriented design protects invariants via encapsulation, decouples modules behind narrow "
            "interfaces, and favors composition over deep inheritance so code stays easy to test and evolve."
        ),
        "sections": [
            {
                "heading": "The 4 Pillars Without Clichés",
                "bullets": [
                    "Encapsulation: Restrict direct state mutation so class invariants stay valid (private fields + controlled methods).",
                    "Abstraction: Expose a clean behavioral contract (`transcribe(audio)`) hiding engine internals (Vosk vs Whisper).",
                    "Polymorphism: Compile-time (overloading/templates, zero overhead) vs Runtime (virtual methods via vtable + vptr).",
                    "Composition > Inheritance: Inject small swappable helpers (`Cache`, `RetryPolicy`) to avoid fragile base-class coupling.",
                ],
            },
            {
                "heading": "SOLID Principles in 1 Line Each",
                "bullets": [
                    "S (Single Responsibility): One cohesive reason to change (don't mix SQL, pricing math, and PDF rendering).",
                    "O (Open/Closed): Extend behavior via new plugins/implementations without editing core switch chains.",
                    "L (Liskov Substitution): Subclasses must honor base contracts (classic violation: Square inheriting from Rectangle).",
                    "I (Interface Segregation): Prefer small focused interfaces over fat interfaces forcing dummy methods.",
                    "D (Dependency Inversion): High-level logic depends on abstractions; wire concrete drivers via Dependency Injection.",
                ],
            },
            {
                "heading": "C++ / Python Memory & Pattern Contrasts",
                "bullets": [
                    "C++ RAII: Tie heap/file/lock lifetime to stack scope (`std::unique_ptr`, `std::lock_guard`); break `shared_ptr` cycles with `weak_ptr`.",
                    "Always declare base destructors `virtual` when deleting derived objects polymorphically.",
                    "Strategy (swap algorithm) vs Observer (pub/sub events) · Adapter (translate interface) vs Decorator (layer behavior on same interface).",
                ],
            },
        ],
        "viva_traps": [
            (
                "Does changing only the return type of a function qualify as method overloading?",
                "No—overloading requires differing parameter types/counts/order because callers can ignore return values, making dispatch ambiguous.",
            ),
            (
                "Why is `def add_item(x, items=[]):` a classic Python bug?",
                "Default mutable arguments are evaluated once at function definition time, so every call shares and mutates the exact same list object. Use `items=None`.",
            ),
            (
                "Why is the Singleton pattern often flagged in code reviews?",
                "It creates hidden global mutable state that leaks across unit tests and tightly couples callers; pass a single shared instance explicitly via dependency injection instead.",
            ),
        ],
    },
)

CHEAT_SHEET_INDEX: dict[str, dict[str, Any]] = {s["id"]: s for s in CHEAT_SHEETS}


def cheat_sheet_to_markdown(sheet: dict[str, Any]) -> str:
    lines = [
        f"# {sheet['title']} ({sheet['read_time_min']}-Min Pre-Interview Cheat Sheet)",
        f"*{sheet['category']} · {sheet['tagline']}*",
        "",
        f"> **30-Second Oral Opener:** {sheet['spoken_opener']}",
        "",
    ]
    for sec in sheet["sections"]:
        lines.append(f"## {sec['heading']}")
        for b in sec["bullets"]:
            lines.append(f"- {b}")
        lines.append("")
    lines.append("## Top Viva & Interview Traps")
    for q, a in sheet["viva_traps"]:
        lines.append(f"- **Q:** {q}")
        lines.append(f"  - **A:** {a}")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 2. The 8-Story STAR Bank Workbook + 48 Mapped HR & Behavioral Questions
# ---------------------------------------------------------------------------

STAR_ARCHETYPES: tuple[dict[str, Any], ...] = (
    {
        "slot_id": "flagship-project",
        "number": 1,
        "label": "1. Flagship Project",
        "subtitle": "End-to-end architecture, personal ownership, rejected alternative & verification.",
        "prompts": {
            "situation": "Who faced the problem and why did existing tools fall short?",
            "task": "What specific module, architecture, or delivery goal did YOU own?",
            "action": "What did YOU design, code, trade off, and test? (Use 'I', name 1 rejected alternative.)",
            "result": "What concrete proof, benchmark, or user outcome verified it—plus 1 honest limitation?",
            "reflection": "What would you scale or refactor first at 10x usage?",
        },
        "starter_template": {
            "title": "Local-First Interview Coach (Example Skeleton)",
            "situation": "Students at my college practiced silently by reading PDFs and froze when asked spoken follow-ups.",
            "task": "I owned the backend API, SQLite persistence layer, and spaced-repetition scheduler.",
            "action": "I chose embedded SQLite over cloud Postgres for zero-setup offline portability, implemented FSRS-6 scheduling in pure Python, and isolated local STT/TTS behind an adapter.",
            "result": "Verified with 100+ automated pytest and Playwright checks; local queries stay under 5ms, with single-writer concurrency documented as a known v1 limit.",
            "reflection": "Next time I would split content authoring into modular per-unit source files from week one.",
        },
    },
    {
        "slot_id": "hard-bug",
        "number": 2,
        "label": "2. Hard Bug / Root-Cause Debugging",
        "subtitle": "Symptom -> disproved first guess -> diagnostic evidence -> permanent regression test.",
        "prompts": {
            "situation": "What broke or behaved unpredictably, and why did it matter?",
            "task": "What did you need to isolate before the release or demo?",
            "action": "What was your wrong first guess, what log/test disproved it, and how did you fix the real root cause?",
            "result": "How did you verify the fix and lock it in with a regression test?",
            "reflection": "What debugging habit did you carry forward from this bug?",
        },
    },
    {
        "slot_id": "team-conflict",
        "number": 3,
        "label": "3. Team or Technical Conflict",
        "subtitle": "Moving a real disagreement from ego to shared constraints, data, and mutual respect.",
        "prompts": {
            "situation": "What project were you collaborating on, and what two options clashed?",
            "task": "How did you need to reach a clean decision without breaking team trust?",
            "action": "How did you listen, propose shared evaluation criteria or a quick spike, and integrate your teammate's best point?",
            "result": "What decision did the team align on, and how did the final delivery go?",
            "reflection": "What did this teach you about technical persuasion and disagree-and-commit?",
        },
    },
    {
        "slot_id": "failure-mistake",
        "number": 4,
        "label": "4. Failure or Real Mistake",
        "subtitle": "Zero excuses—immediate accountability, clean recovery, and a systemic guardrail.",
        "prompts": {
            "situation": "What assumption failed or mistake did you personally make?",
            "task": "What impact did it cause for teammates, users, or the timeline?",
            "action": "How did you own it transparently, repair the damage, and build a permanent check (test/checklist)?",
            "result": "How was stability restored, and how has that guardrail helped since?",
            "reflection": "Why is a systemic guardrail better than promising 'I will be more careful'?",
        },
    },
    {
        "slot_id": "tight-deadline",
        "number": 5,
        "label": "5. Tight Deadline & Scope Triage",
        "subtitle": "Calm prioritization, early stakeholder communication, and protecting quality.",
        "prompts": {
            "situation": "What unexpected deadline shift or competing workload hit you?",
            "task": "What core deliverables were non-negotiable versus deferrable?",
            "action": "How did you split must-haves vs nice-to-haves, flag trade-offs early, and run daily checkpoints?",
            "result": "What shipped reliably on time, and how did stakeholders respond?",
            "reflection": "How do you spot scope risk 3–4 days early now?",
        },
    },
    {
        "slot_id": "leadership-initiative",
        "number": 6,
        "label": "6. Leadership / Initiative Without Title",
        "subtitle": "Stepping up when a group stalled—creating clarity and unblocking peers.",
        "prompts": {
            "situation": "Where did a group project, lab, or club effort stall with no formal leader?",
            "task": "What clarity or coordination was missing to get everyone moving?",
            "action": "How did you map blockers, align ownership collaboratively, or pair with a stuck teammate?",
            "result": "What did the team ship together—and how did teammates grow from it?",
            "reflection": "How do you define leadership as unblocking rather than taking over?",
        },
    },
    {
        "slot_id": "learning-fast",
        "number": 7,
        "label": "7. Learning a New Stack Fast",
        "subtitle": "Repeatable ramp-up method: official docs -> small prototype -> tested feature.",
        "prompts": {
            "situation": "What unfamiliar language, framework, or platform did a real goal require?",
            "task": "What working deliverable did you need to ship within days, not months?",
            "action": "How did you skip passive tutorials, prototype edge cases quickly, and verify your mental model?",
            "result": "What working module shipped, and how fast did you go from zero to verified?",
            "reflection": "How will you apply this exact 7-day ramp-up loop on your new team?",
        },
    },
    {
        "slot_id": "why-company-role",
        "number": 8,
        "label": "8. Why This Company / Role & 90-Day Fit",
        "subtitle": "Specific company engineering hook -> your proof -> realistic 30-60-90 impact.",
        "prompts": {
            "situation": "What specific product, engineering blog, or scale challenge at this company stands out to you?",
            "task": "Why does an early-career SDE role in this domain match where you want to grow?",
            "action": "What concrete projects, CS fundamentals, or internships prove you're ready to ramp quickly?",
            "result": "What does a strong first 30/60/90 days look like for you on this team?",
            "reflection": "What thoughtful technical question will you ask the panel at the end?",
        },
    },
)

STAR_SLOT_INDEX: dict[str, dict[str, Any]] = {s["slot_id"]: s for s in STAR_ARCHETYPES}

# 48 classic Indian campus & SDE-1 HR/behavioral questions mapped directly onto the 8 stories
STAR_QUESTION_MAP: tuple[dict[str, str], ...] = (
    # Flagship Project (6)
    {"id": "q01", "question": "Walk me through your best project end to end.", "category": "Project & Ownership", "primary": "flagship-project", "backup": "hard-bug", "pivot": "Lead with user pain -> your exact module -> 1 trade-off -> test evidence."},
    {"id": "q02", "question": "What are you most proud of building so far?", "category": "Project & Ownership", "primary": "flagship-project", "backup": "leadership-initiative", "pivot": "Highlight why the problem mattered and what broke before you hardened it."},
    {"id": "q03", "question": "Tell me about a tough technical trade-off you had to make.", "category": "Project & Ownership", "primary": "flagship-project", "backup": "team-conflict", "pivot": "Zoom into the rejected alternative, constraint, and when you'd revisit it."},
    {"id": "q04", "question": "How did you verify your project actually worked reliably?", "category": "Project & Ownership", "primary": "flagship-project", "backup": "hard-bug", "pivot": "Name exact automated tests, benchmarks, and one honest limitation."},
    {"id": "q05", "question": "Explain a complex technical project to a non-technical recruiter.", "category": "Project & Ownership", "primary": "flagship-project", "backup": "why-company-role", "pivot": "Drop framework jargon; narrate the user's before-and-after workflow."},
    {"id": "q06", "question": "What would you redesign if you rebuilt your project today?", "category": "Project & Ownership", "primary": "flagship-project", "backup": "failure-mistake", "pivot": "Use the Reflection beat to name a real structural bottleneck and incremental fix."},
    # Hard Bug (6)
    {"id": "q07", "question": "Tell me about the hardest bug you ever debugged.", "category": "Problem Solving", "primary": "hard-bug", "backup": "flagship-project", "pivot": "Follow Symptom -> Wrong Guess -> Diagnostic Proof -> Fix -> Regression Test."},
    {"id": "q08", "question": "Describe a time your first assumption turned out to be wrong.", "category": "Problem Solving", "primary": "hard-bug", "backup": "failure-mistake", "pivot": "Emphasize what objective log or experiment disproved your first guess."},
    {"id": "q09", "question": "How do you approach a problem when you have zero idea what's causing it?", "category": "Problem Solving", "primary": "hard-bug", "backup": "learning-fast", "pivot": "Turn your debugging actions into a repeatable 3-step hypothesis process."},
    {"id": "q10", "question": "Tell me about a time you dove deep into details to find a root cause.", "category": "Problem Solving", "primary": "hard-bug", "backup": "flagship-project", "pivot": "Contrast quick symptom patching with isolating the real underlying cause."},
    {"id": "q11", "question": "Give an example of how you prevent bugs from coming back.", "category": "Problem Solving", "primary": "hard-bug", "backup": "failure-mistake", "pivot": "Highlight the automated test or CI guardrail added after fixing the bug."},
    {"id": "q12", "question": "What is your biggest engineering strength—prove it with a story.", "category": "Problem Solving", "primary": "hard-bug", "backup": "flagship-project", "pivot": "Frame strength as methodical debugging / verifiable engineering, proven via this story."},
    # Team Conflict (6)
    {"id": "q13", "question": "Tell me about a conflict or disagreement with a teammate.", "category": "Teamwork & Conflict", "primary": "team-conflict", "backup": "leadership-initiative", "pivot": "Focus on listening, shared criteria, and keeping the relationship strong."},
    {"id": "q14", "question": "Describe a time you had to persuade someone with a different opinion.", "category": "Teamwork & Conflict", "primary": "team-conflict", "backup": "tight-deadline", "pivot": "Highlight the quick prototype or data benchmark that settled the debate."},
    {"id": "q15", "question": "What do you do when you disagree with your manager or senior?", "category": "Teamwork & Conflict", "primary": "team-conflict", "backup": "tight-deadline", "pivot": "Bridge to private evidence-based pushback + full disagree-and-commit."},
    {"id": "q16", "question": "Tell me about a time you worked with a difficult or stubborn peer.", "category": "Teamwork & Conflict", "primary": "team-conflict", "backup": "leadership-initiative", "pivot": "Stay respectful—focus on aligning around the shared goal instead of blaming them."},
    {"id": "q17", "question": "Describe a time you compromised or adopted someone else's idea.", "category": "Teamwork & Conflict", "primary": "team-conflict", "backup": "failure-mistake", "pivot": "Call out the part of your teammate's proposal you integrated cleanly."},
    {"id": "q18", "question": "How do you handle heated debates during design or code reviews?", "category": "Teamwork & Conflict", "primary": "team-conflict", "backup": "hard-bug", "pivot": "Show how you anchor discussions in constraints and test evidence, not ego."},
    # Failure / Mistake (6)
    {"id": "q19", "question": "Tell me about a time you failed or made a serious mistake.", "category": "Accountability & Growth", "primary": "failure-mistake", "backup": "hard-bug", "pivot": "Own it in sentence 1 without excuses; spend 70% of time on recovery + guardrail."},
    {"id": "q20", "question": "What is your biggest weakness?", "category": "Accountability & Growth", "primary": "failure-mistake", "backup": "tight-deadline", "pivot": "Extract the work habit behind the mistake and name the guardrail you use today."},
    {"id": "q21", "question": "Tell me about a time you received tough or critical feedback.", "category": "Accountability & Growth", "primary": "failure-mistake", "backup": "team-conflict", "pivot": "Show low ego—how you listened, applied the fix, and built a lasting checklist."},
    {"id": "q22", "question": "Describe a time you broke something right before a milestone.", "category": "Accountability & Growth", "primary": "failure-mistake", "backup": "hard-bug", "pivot": "Emphasize transparent escalation, safe recovery, and postmortem test."},
    {"id": "q23", "question": "Tell me about a setback or gap on your resume/transcript.", "category": "Accountability & Growth", "primary": "failure-mistake", "backup": "learning-fast", "pivot": "Keep cause factual in 10s, pivot quickly to changed habits and current proof."},
    {"id": "q24", "question": "How do you ensure you don't repeat the same engineering mistake twice?", "category": "Accountability & Growth", "primary": "failure-mistake", "backup": "hard-bug", "pivot": "Point directly to the automated check/workflow change from this story."},
    # Tight Deadline (6)
    {"id": "q25", "question": "Tell me about a time you delivered under a very tight deadline.", "category": "Execution & Pressure", "primary": "tight-deadline", "backup": "flagship-project", "pivot": "Highlight triage, daily checkpoints, and feature freeze before demo."},
    {"id": "q26", "question": "Describe a time you had to cut scope or make a trade-off to ship on time.", "category": "Execution & Pressure", "primary": "tight-deadline", "backup": "flagship-project", "pivot": "Explain how you protected 90% of user value while deferring risky extras."},
    {"id": "q27", "question": "How do you prioritize when two urgent tasks collide?", "category": "Execution & Pressure", "primary": "tight-deadline", "backup": "leadership-initiative", "pivot": "Use your triage criteria (blast radius, blockers, proactive timeline proposal)."},
    {"id": "q28", "question": "Tell me about a time you had to push back on unrealistic expectations.", "category": "Execution & Pressure", "primary": "tight-deadline", "backup": "team-conflict", "pivot": "Frame pushback as Option A vs Option B trade-offs rather than a flat 'No'."},
    {"id": "q29", "question": "How do you stay calm under high pressure?", "category": "Execution & Pressure", "primary": "tight-deadline", "backup": "hard-bug", "pivot": "Show structured checklists and early communication instead of heroic all-nighters."},
    {"id": "q30", "question": "Tell me about a time you missed or nearly missed a deadline.", "category": "Execution & Pressure", "primary": "tight-deadline", "backup": "failure-mistake", "pivot": "Highlight early risk flagging and how you protected core stability."},
    # Leadership / Initiative (6)
    {"id": "q31", "question": "Tell me about a time you showed leadership without a formal title.", "category": "Leadership & Collaboration", "primary": "leadership-initiative", "backup": "tight-deadline", "pivot": "Define leadership as creating clarity and unblocking stuck teammates."},
    {"id": "q32", "question": "Describe a time a team project was falling behind—what did you do?", "category": "Leadership & Collaboration", "primary": "leadership-initiative", "backup": "tight-deadline", "pivot": "Focus on mapping blockers, aligning ownership, and pairing—not taking over."},
    {"id": "q33", "question": "Tell me about a time you helped a struggling teammate.", "category": "Leadership & Collaboration", "primary": "leadership-initiative", "backup": "team-conflict", "pivot": "Emphasize letting them drive the keyboard and leaving reusable docs."},
    {"id": "q34", "question": "Give an example of taking initiative beyond what was asked.", "category": "Leadership & Collaboration", "primary": "leadership-initiative", "backup": "flagship-project", "pivot": "Highlight the friction you spotted unprompted and the lasting tool/doc you built."},
    {"id": "q35", "question": "Describe a time you worked successfully in a diverse team.", "category": "Leadership & Collaboration", "primary": "leadership-initiative", "backup": "team-conflict", "pivot": "Show how you matched tasks to teammates' strengths and kept interfaces clean."},
    {"id": "q36", "question": "What makes a great teammate in an engineering squad?", "category": "Leadership & Collaboration", "primary": "leadership-initiative", "backup": "team-conflict", "pivot": "Anchor 2 traits (clear interfaces, unblocking peers) directly in this real story."},
    # Learning Fast (6)
    {"id": "q37", "question": "Tell me about a time you had to learn something complex very quickly.", "category": "Adaptability & Learning", "primary": "learning-fast", "backup": "flagship-project", "pivot": "Walk through your repeatable loop: official docs -> 30-line spike -> tested module."},
    {"id": "q38", "question": "You don't know our exact tech stack—why should we bet on you?", "category": "Adaptability & Learning", "primary": "learning-fast", "backup": "flagship-project", "pivot": "Use this story as hard proof you ramp from zero to verified shipping in days."},
    {"id": "q39", "question": "Describe a time you operated in high ambiguity with unclear instructions.", "category": "Adaptability & Learning", "primary": "learning-fast", "backup": "flagship-project", "pivot": "Show how you bounded assumptions early with a small prototype and feedback."},
    {"id": "q40", "question": "How do you keep your technical skills up to date outside college syllabus?", "category": "Adaptability & Learning", "primary": "learning-fast", "backup": "why-company-role", "pivot": "Contrast passive video watching with building and testing small real tools."},
    {"id": "q41", "question": "Tell me about a time you stepped outside your comfort zone.", "category": "Adaptability & Learning", "primary": "learning-fast", "backup": "leadership-initiative", "pivot": "Highlight what felt unfamiliar on day 1 and what gave you confidence by day 5."},
    {"id": "q42", "question": "What if we assign you to an unfamiliar domain, QA automation, or backend tool?", "category": "Adaptability & Learning", "primary": "learning-fast", "backup": "why-company-role", "pivot": "Express honest interest + prove you treat any unfamiliar codebase systematically."},
    # Why Company / Role (6)
    {"id": "q43", "question": "Tell me about yourself.", "category": "Motivation & Career Fit", "primary": "why-company-role", "backup": "flagship-project", "pivot": "30s Present -> Flagship Proof -> Target Role arc."},
    {"id": "q44", "question": "Why do you want to join our company specifically?", "category": "Motivation & Career Fit", "primary": "why-company-role", "backup": "flagship-project", "pivot": "Cite concrete product/engineering work + early ownership curve."},
    {"id": "q45", "question": "Why should we hire you over someone with a higher CGPA?", "category": "Motivation & Career Fit", "primary": "why-company-role", "backup": "flagship-project", "pivot": "Respect grades calmly; pivot to verifiable end-to-end builder proof."},
    {"id": "q46", "question": "Where do you see yourself in 3 to 5 years?", "category": "Motivation & Career Fit", "primary": "why-company-role", "backup": "leadership-initiative", "pivot": "1–2y dependable service owner -> 4–5y technical lead mentoring new engineers."},
    {"id": "q47", "question": "What does a strong first 90 days look like for you here?", "category": "Motivation & Career Fit", "primary": "why-company-role", "backup": "learning-fast", "pivot": "30d learn & fix small bugs -> 60d own scoped feature -> 90d improve docs/reliability."},
    {"id": "q48", "question": "Do you have any questions for us?", "category": "Motivation & Career Fit", "primary": "why-company-role", "backup": "team-conflict", "pivot": "Ask about first-90-days expectations and the team's toughest engineering bottleneck."},
)


# ---------------------------------------------------------------------------
# 3. GD & JAM (Just A Minute) Studio Content & Evaluators
# ---------------------------------------------------------------------------

JAM_TOPICS: tuple[dict[str, Any], ...] = (
    {
        "id": "jam-ai-copilot-campus",
        "title": "Is AI Making Junior Developers Faster or Weaker?",
        "category": "Tech & Placements",
        "keywords": ["ai", "developer", "code", "debugging", "fundamentals", "learning", "testing", "speed"],
        "cue": "Hook (10s) -> Benefit (20s) -> Risk/Guardrail (20s) -> Crisp close (10s).",
    },
    {
        "id": "jam-hybrid-vs-office",
        "title": "First Job: Office Mentorship vs. Remote Flexibility",
        "category": "Workplace",
        "keywords": ["office", "remote", "hybrid", "mentorship", "team", "focus", "commute", "fresher"],
        "cue": "Take a clear stance up front, contrast pairing speed vs deep focus, land a 1-line close.",
    },
    {
        "id": "jam-skills-vs-degrees",
        "title": "Do Engineering Degrees Still Matter in the Skill Economy?",
        "category": "Education & Career",
        "keywords": ["degree", "skills", "college", "projects", "fundamentals", "hiring", "portfolio"],
        "cue": "Acknowledge what degrees still signal, show what projects prove, wrap cleanly.",
    },
    {
        "id": "jam-open-source-students",
        "title": "Why Every College Student Should Ship One Open-Source Project",
        "category": "Tech & Placements",
        "keywords": ["open", "source", "github", "project", "code", "review", "users", "portfolio"],
        "cue": "Contrast private assignments with real public repos, PR reviews, and documentation.",
    },
    {
        "id": "jam-social-media-attention",
        "title": "Short-Form Video and Deep Technical Focus",
        "category": "Society & Habits",
        "keywords": ["focus", "attention", "scroll", "study", "deep", "work", "habit", "time"],
        "cue": "Open with a relatable campus observation, explain the cost on debugging focus, give 1 practical fix.",
    },
    {
        "id": "jam-digital-upi-india",
        "title": "What India's UPI Stack Teaches Us About System Design",
        "category": "India & Tech",
        "keywords": ["upi", "payments", "scale", "latency", "reliability", "india", "public", "digital"],
        "cue": "Highlight interoperability, low-latency reliability, and offline-first lessons.",
    },
    {
        "id": "jam-failure-resume",
        "title": "Why Your Hardest Failure Teaches More Than Your Easiest Win",
        "category": "Personal Growth",
        "keywords": ["failure", "mistake", "learn", "debug", "resilience", "feedback", "growth"],
        "cue": "Frame failure as fast feedback, give 1 concrete example, close with a crisp lesson.",
    },
    {
        "id": "jam-startup-vs-mnc",
        "title": "Early-Stage Startup vs. Established MNC for Freshers",
        "category": "Workplace",
        "keywords": ["startup", "mnc", "ownership", "mentorship", "scale", "learning", "career"],
        "cue": "Contrast breadth & ownership speed vs structured training & large-scale systems.",
    },
    {
        "id": "jam-cyber-privacy",
        "title": "Convenience vs. Privacy in Everyday Mobile Apps",
        "category": "Tech & Ethics",
        "keywords": ["privacy", "data", "consent", "local", "security", "apps", "trust"],
        "cue": "Give one everyday permission example, weigh convenience vs risk, conclude with local-first design.",
    },
    {
        "id": "jam-communication-engineers",
        "title": "Why Clear English & Listening Matter as Much as DSA",
        "category": "Tech & Placements",
        "keywords": ["communication", "clarity", "interview", "team", "explain", "dsa", "listening"],
        "cue": "Show why great code loses impact if you cannot explain trade-offs or align a team.",
    },
    {
        "id": "jam-tier2-talent",
        "title": "How Internet Access Is Leveling Tier-2/3 Engineering Campuses",
        "category": "India & Tech",
        "keywords": ["tier", "campus", "internet", "access", "talent", "open", "opportunity", "students"],
        "cue": "Contrast legacy brand barriers with open docs, GitHub portfolios, and remote communities.",
    },
    {
        "id": "jam-green-computing",
        "title": "Writing Efficient Software in an Era of Cheap Cloud Compute",
        "category": "Tech & Placements",
        "keywords": ["efficiency", "cloud", "cost", "memory", "latency", "optimize", "energy"],
        "cue": "Explain how sloppy queries/bloat compound at scale and why lean systems win on both cost and speed.",
    },
)

GD_ROOM_DRILLS: tuple[dict[str, Any], ...] = (
    {
        "id": "gd-drill-aggressive-interrupter",
        "title": "Handling an Aggressive Speaker Cutting You Off",
        "scenario_tag": "High-Pressure GD",
        "peer_speaker": "Rohan (Aggressive Interrupter)",
        "peer_line": "No, no, wait—that makes zero sense! Obviously AI is going to wipe out every fresher coding job in two years, so talking about testing is pointless!",
        "task": "Respond in 35 seconds without raising your voice or insulting Rohan. Acknowledge the real disruption, reclaim the floor politely, and pivot to concrete evidence.",
        "model_phrase": "I hear your urgency, Rohan, and routine boilerplate is definitely shrinking. If I may complete my point, that shift is exactly why teams value freshers who can test, debug, and verify AI-generated code.",
        "target_cues": ["i hear", "fair point", "if i may", "respectfully", "while i see", "building on", "another angle", "however"],
    },
    {
        "id": "gd-drill-build-on-peer",
        "title": "Polite Entry & Building on a Quiet Peer's Point",
        "scenario_tag": "Collaborative Leadership",
        "peer_speaker": "Ananya (Quiet Contributor)",
        "peer_line": "Um, I think hybrid work helps students from smaller towns afford big-city opportunities without paying high rent immediately.",
        "task": "Enter smoothly in 30–35 seconds, explicitly credit Ananya by name, and add one concrete engineering or employer benefit to strengthen her point.",
        "model_phrase": "Building on Ananya's point about talent access, hybrid roles also let companies widen their hiring funnel beyond three metro cities while still scheduling in-person onboarding sprints during month one.",
        "target_cues": ["building on", "ananya", "to add to", "supporting", "echoing", "strengthen"],
    },
    {
        "id": "gd-drill-chaotic-redirect",
        "title": "Steering an Off-Topic / Chaotic Room Back to the Prompt",
        "scenario_tag": "Moderator Signal",
        "peer_speaker": "Room Cross-Talk (2 Peers Arguing)",
        "peer_line": "Peer 1: 'My college Wi-Fi doesn't even work!' Peer 2: 'Yeah, hostel food is terrible too, forget semiconductor fabs!'",
        "task": "In 30 seconds, calmly bridge the room back to the actual GD topic ('India's Semiconductor & EV Push') without scolding anyone.",
        "model_phrase": "Those campus infrastructure frustrations are relatable—and bringing us back to India's semiconductor and EV push, upgrading college hardware labs is actually the first bottleneck we need to solve.",
        "target_cues": ["bringing us back", "coming back", "steer", "refocus", "connect", "to tie", "back to the topic"],
    },
    {
        "id": "gd-drill-fish-market-entry",
        "title": "Entering a Fast-Moving 'Fish Market' GD Cleanly",
        "scenario_tag": "Entry Timing",
        "peer_speaker": "3 Peers Speaking Rapidly",
        "peer_line": "Everyone is repeating 'AI is good / AI is bad' at high volume with barely a 1-second gap between sentences.",
        "task": "Deliver a sharp 25-second entry using a crisp 2-dimension framework (e.g., short-term vs long-term, or student vs employer) so evaluators immediately notice clarity.",
        "model_phrase": "If I may add a quick framework here—looking at this across two timelines, short-term entry screening is getting stricter, while long-term productivity rises for engineers who pair AI tools with strong CS fundamentals.",
        "target_cues": ["if i may", "framework", "two", "perspective", "short-term", "long-term", "from a", "angle"],
    },
    {
        "id": "gd-drill-summarize-conflict",
        "title": "Neutral 35-Second Summary of a Split Room",
        "scenario_tag": "Closing Summary",
        "peer_speaker": "Panelist: '30 seconds left — please wrap up.'",
        "peer_line": "Half the table argued mandatory coding helps all branches; the other half argued it dilutes core Mechanical/Electrical depth.",
        "task": "Synthesize both sides neutrally in 35 seconds without introducing a brand-new argument or taking a one-sided victory lap.",
        "model_phrase": "To summarize our discussion, we heard two strong perspectives: basic scripting boosts productivity across every branch, while core engineering depth must not be sacrificed. A balanced path is teaching branch-specific automation projects rather than generic web frameworks.",
        "target_cues": ["to summarize", "in summary", "bringing both", "balanced", "two", "perspectives", "consensus", "overall"],
    },
    {
        "id": "gd-drill-silent-opener",
        "title": "Cold-Start Opener When Nobody Speaks First",
        "scenario_tag": "Initiative Opener",
        "peer_speaker": "Evaluator: 'Your topic is Data Localization & AI Ethics. You may begin.'",
        "peer_line": "(Five seconds of awkward silence around the table.)",
        "task": "Open the GD cleanly in 35 seconds: define the core tension in one sentence, give one concrete Indian example, and invite peers in.",
        "model_phrase": "To start us off, data localization balances two real goals: protecting citizen privacy under frameworks like India's DPDP Act while keeping compliance practical for early-stage startups. I'd love to hear how everyone views that trade-off.",
        "target_cues": ["to start", "to frame", "open", "balance", "trade-off", "invite", "hear", "perspective"],
    },
)

GD_POLITE_PHRASES: tuple[dict[str, str], ...] = (
    {"move": "Cold Open", "phrase": "To frame our discussion cleanly, there are two sides to consider…"},
    {"move": "Build on Peer", "phrase": "Building on [Name]'s point about X, a concrete example is…"},
    {"move": "Polite Counter", "phrase": "While I see that constraint, another angle worth considering is…"},
    {"move": "Reclaim After Cut-Off", "phrase": "I hear your point—if I may finish my thought in ten seconds…"},
    {"move": "Refocus Chaos", "phrase": "Bringing us back to the core prompt, the real trade-off is…"},
    {"move": "Balanced Summary", "phrase": "Bringing both viewpoints together, the balanced takeaway is…"},
)

JAM_FILLER_RE = re.compile(
    r"\b(um+|uh+|erm+|basically|actually|literally|like|you know|sort of|kind of)\b",
    re.I,
)
AGGRESSIVE_RE = re.compile(
    r"\b(shut up|you are wrong|you're wrong|nonsense|rubbish|stupid|obviously wrong|don't interrupt me)\b",
    re.I,
)
STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with", "by", "from",
    "is", "are", "was", "were", "be", "been", "being", "it", "its", "this", "that", "these", "those",
    "i", "we", "you", "they", "he", "she", "my", "our", "your", "their", "as", "so", "if", "not",
    "do", "does", "did", "can", "could", "will", "would", "should", "have", "has", "had", "more",
    "most", "very", "also", "just", "about", "than", "into", "while", "when", "where", "which", "who",
}
FIRST_PERSON_RE = re.compile(
    r"\b(i|my|myself)\b",
    re.I,
)
EVIDENCE_RE = re.compile(
    r"\b(test|tests|tested|pytest|verified|verify|benchmark|measured|ms|seconds|minutes|hours|%|percent|users|logs|ci|rollback|migration|reduced|cut|improved|0|1|2|3|4|5|6|7|8|9)\b",
    re.I,
)
EXAMPLE_REASON_RE = re.compile(
    r"\b(for example|for instance|because|since|therefore|trade[- ]?off|such as|specifically|first|second|overall)\b",
    re.I,
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower())


def diagnose_star_story(row: dict[str, Any] | None) -> dict[str, Any]:
    if not row:
        return {
            "status": "empty",
            "word_count": 0,
            "estimated_seconds": 0,
            "completed_fields": 0,
            "total_fields": 5,
            "checks": [],
        }
    fields = {
        "situation": str(row.get("situation") or "").strip(),
        "task": str(row.get("task") or "").strip(),
        "action": str(row.get("action") or "").strip(),
        "result": str(row.get("result") or "").strip(),
        "reflection": str(row.get("reflection") or "").strip(),
    }
    completed = sum(1 for v in fields.values() if v)
    combined = " ".join(v for v in fields.values() if v)
    wc = len(_words(combined))
    est_sec = round((wc / 140.0) * 60) if wc else 0

    has_star = all(fields[k] for k in ("situation", "task", "action", "result"))
    has_i_action = bool(FIRST_PERSON_RE.search(fields["action"]))
    has_evidence = bool(EVIDENCE_RE.search(fields["result"] + " " + fields["action"]))
    good_length = 60 <= wc <= 240

    checks = [
        {
            "label": "All 4 STAR beats filled",
            "passed": has_star,
            "hint": "Fill Situation, Task, Action, and Result." if not has_star else "Complete STAR arc present.",
        },
        {
            "label": "Personal 'I' ownership in Action",
            "passed": has_i_action,
            "hint": "Use explicit 'I' statements in Action rather than only 'we'." if not has_i_action else "Personal ownership is clear in Action.",
        },
        {
            "label": "Concrete proof or metric in Result",
            "passed": has_evidence,
            "hint": "Anchor Result with a test, timing, log, or verifiable outcome." if not has_evidence else "Verifiable evidence cue detected.",
        },
        {
            "label": "60–90s spoken length (60–240 words)",
            "passed": good_length,
            "hint": f"Currently {wc} words (~{est_sec}s); aim for 90–190 words (~40–80s)." if not good_length else f"Crisp spoken length ({wc} words, ~{est_sec}s).",
        },
    ]

    if completed == 0:
        status = "empty"
    elif has_star and has_i_action and has_evidence and wc >= 45:
        status = "ready"
    else:
        status = "draft"

    return {
        "status": status,
        "word_count": wc,
        "estimated_seconds": est_sec,
        "completed_fields": completed,
        "total_fields": 5,
        "checks": checks,
    }


def evaluate_gd_jam(
    mode: Literal["jam", "gd_drill"],
    topic_id: str,
    answer_text: str,
    elapsed_seconds: float,
) -> dict[str, Any]:
    tokens = _words(answer_text)
    wc = len(tokens)
    sec = max(1.0, float(elapsed_seconds or 1.0))
    wpm = round((wc / sec) * 60.0, 1) if wc else 0.0
    fillers = [m.group(0).lower() for m in JAM_FILLER_RE.finditer(answer_text)]
    filler_count = len(fillers)

    strengths: list[str] = []
    fixes: list[str] = []

    if mode == "jam":
        topic = next((t for t in JAM_TOPICS if t["id"] == topic_id), None)
        if topic is None:
            raise HTTPException(status_code=404, detail="JAM topic not found.")
        content_words = [w for w in tokens if len(w) >= 4 and w not in STOPWORDS]
        counts = Counter(content_words)
        repeated = [w for w, c in counts.most_common(4) if c >= 4]
        lower_ans = answer_text.lower()
        topic_hits = [kw for kw in topic["keywords"] if kw in lower_ans]
        on_topic = len(topic_hits) >= 2
        has_structure = bool(EXAMPLE_REASON_RE.search(answer_text))

        # 3 Classic JAM Rules: Hesitation, Repetition, Deviation
        hesitation_ok = filler_count <= 1 and (wpm >= 95 if wc >= 20 else False)
        repetition_ok = len(repeated) == 0
        deviation_ok = on_topic

        if hesitation_ok:
            strengths.append(f"No Hesitation: clean flow at {wpm} WPM with {filler_count} filler(s).")
        else:
            fixes.append(f"Hesitation cue: {filler_count} filler(s) at {wpm} WPM — keep steady 120–155 WPM without 'um/basically'.")
        if repetition_ok:
            strengths.append("No Repetition: varied vocabulary without looping the same word.")
        else:
            fixes.append(f"Repetition cue: overused word(s) {', '.join(repeated)} (4+ times) — vary phrasing across beats.")
        if deviation_ok:
            strengths.append(f"No Deviation: stayed anchored on topic ({', '.join(topic_hits[:4])}).")
        else:
            fixes.append("Deviation cue: anchor explicitly to the topic's core terms in your opening and close.")
        if wc >= 80:
            strengths.append(f"Solid 60-second coverage ({wc} words).")
        else:
            fixes.append(f"Short JAM turn ({wc} words); aim for 100–150 words to fill a full 60-second slot confidently.")
        if has_structure:
            strengths.append("Clear reasoning/signpost connectors observed.")

        rules_passed = sum([hesitation_ok, repetition_ok, deviation_ok])
        band = "consistent" if rules_passed == 3 and wc >= 80 else ("developing" if rules_passed >= 2 and wc >= 40 else "needs_drill")
        return {
            "mode": "jam",
            "topic_id": topic["id"],
            "topic_title": topic["title"],
            "band": band,
            "metrics": {
                "word_count": wc,
                "elapsed_seconds": round(sec, 1),
                "wpm": wpm,
                "filler_count": filler_count,
                "hesitation_ok": hesitation_ok,
                "repetition_ok": repetition_ok,
                "deviation_ok": deviation_ok,
                "repeated_words": repeated,
                "topic_keywords_hit": topic_hits,
            },
            "strengths": strengths,
            "fixes": fixes,
            "model_reference": topic["cue"],
        }

    # GD Room Drill (aggressive interrupter, chaotic redirect, polite build-on, summary)
    drill = next((d for d in GD_ROOM_DRILLS if d["id"] == topic_id), None)
    if drill is None:
        raise HTTPException(status_code=404, detail="GD room drill not found.")
    lower_ans = answer_text.lower()
    matched_cues = [c for c in drill["target_cues"] if c in lower_ans]
    aggressive_hits = [m.group(0).lower() for m in AGGRESSIVE_RE.finditer(answer_text)]
    has_reasoning = bool(EXAMPLE_REASON_RE.search(answer_text))

    if matched_cues:
        strengths.append(f"Polite GD control cue used ({', '.join(matched_cues[:3])}).")
    else:
        fixes.append("Open with an explicit GD transition cue (e.g., 'Building on…', 'If I may add…', 'Bringing us back…').")
    if not aggressive_hits:
        strengths.append("Composed, non-confrontational tone maintained.")
    else:
        fixes.append(f"Avoid combative wording ({', '.join(aggressive_hits)}); panels penalize hostility immediately.")
    if has_reasoning:
        strengths.append("Added concrete reasoning or example to elevate the table.")
    else:
        fixes.append("Back your entry with one specific example or trade-off ('for example…', 'because…').")
    if 30 <= wc <= 115:
        strengths.append(f"Crisp GD turn length ({wc} words, ~{round(wc/2.3)}s) — doesn't monopolize the room.")
    elif wc < 30:
        fixes.append(f"Very brief turn ({wc} words); aim for 40–85 words (~25–35s) to leave an impression.")
    else:
        fixes.append(f"Long GD turn ({wc} words); tighten to under 95 words so you don't hog airtime.")
    if filler_count > 1:
        fixes.append(f"Trim {filler_count} hesitation filler(s) for sharper vocal presence.")

    band = (
        "consistent"
        if matched_cues and not aggressive_hits and has_reasoning and 30 <= wc <= 115
        else ("developing" if not aggressive_hits and wc >= 25 else "needs_drill")
    )
    return {
        "mode": "gd_drill",
        "topic_id": drill["id"],
        "topic_title": drill["title"],
        "band": band,
        "metrics": {
            "word_count": wc,
            "elapsed_seconds": round(sec, 1),
            "wpm": wpm,
            "filler_count": filler_count,
            "polite_cues_hit": matched_cues,
            "aggressive_phrases": aggressive_hits,
            "has_reasoning": has_reasoning,
        },
        "strengths": strengths,
        "fixes": fixes,
        "model_reference": drill["model_phrase"],
    }


def initialize_study_library_database(db_path: Path) -> None:
    with connect_database(Path(db_path)) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS star_bank_stories (
            slot_id TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            situation TEXT NOT NULL DEFAULT '',
            task TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL DEFAULT '',
            result TEXT NOT NULL DEFAULT '',
            reflection TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS gd_jam_sessions (
            id TEXT PRIMARY KEY,
            mode TEXT NOT NULL CHECK (mode IN ('jam', 'gd_drill')),
            topic_id TEXT NOT NULL,
            topic_title TEXT NOT NULL,
            answer_text TEXT NOT NULL,
            elapsed_seconds REAL NOT NULL,
            band TEXT NOT NULL,
            evaluation_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_gd_jam_created
            ON gd_jam_sessions(created_at DESC);
        """)


class SaveStarStoryPayload(BaseModel):
    title: str = Field(default="", max_length=160)
    situation: str = Field(default="", max_length=1200)
    task: str = Field(default="", max_length=1200)
    action: str = Field(default="", max_length=2000)
    result: str = Field(default="", max_length=1200)
    reflection: str = Field(default="", max_length=1000)

    @field_validator("title", "situation", "task", "action", "result", "reflection")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class EvaluateGdJamPayload(BaseModel):
    mode: Literal["jam", "gd_drill"]
    topic_id: str = Field(min_length=1, max_length=80)
    answer_text: str = Field(min_length=1, max_length=4000)
    elapsed_seconds: float = Field(default=45.0, ge=1.0, le=180.0)

    @field_validator("answer_text")
    @classmethod
    def non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Speak or type your response before evaluating.")
        return cleaned


def create_study_library_router(db_path: Path) -> APIRouter:
    router = APIRouter(prefix="/api/study", tags=["study library"])

    # --- 2-Min Cheat Sheets ---
    @router.get("/cheatsheets")
    def list_cheatsheets() -> dict[str, Any]:
        sheets = [
            dict(sheet) | {"markdown": cheat_sheet_to_markdown(sheet)}
            for sheet in CHEAT_SHEETS
        ]
        categories = list(dict.fromkeys(s["category"] for s in CHEAT_SHEETS))
        return {"cheatsheets": sheets, "count": len(sheets), "categories": categories}

    @router.get("/cheatsheets/{sheet_id}")
    def get_cheatsheet(sheet_id: str) -> dict[str, Any]:
        sheet = CHEAT_SHEET_INDEX.get(sheet_id)
        if sheet is None:
            raise HTTPException(status_code=404, detail="Cheat sheet not found.")
        return {"cheatsheet": dict(sheet) | {"markdown": cheat_sheet_to_markdown(sheet)}}

    # --- 8-Story STAR Bank Workbook ---
    @router.get("/star-bank")
    def get_star_bank() -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute("SELECT * FROM star_bank_stories").fetchall()
        saved_map = {row["slot_id"]: dict(row) for row in rows}
        stories_out: list[dict[str, Any]] = []
        ready_slots: set[str] = set()
        draft_slots: set[str] = set()

        for arch in STAR_ARCHETYPES:
            slot_id = arch["slot_id"]
            saved = saved_map.get(slot_id)
            diag = diagnose_star_story(saved)
            if diag["status"] == "ready":
                ready_slots.add(slot_id)
            elif diag["status"] == "draft":
                draft_slots.add(slot_id)
            mapped_q_count = sum(1 for q in STAR_QUESTION_MAP if q["primary"] == slot_id or q["backup"] == slot_id)
            stories_out.append({
                **arch,
                "saved": saved or {
                    "slot_id": slot_id,
                    "title": "",
                    "situation": "",
                    "task": "",
                    "action": "",
                    "result": "",
                    "reflection": "",
                    "updated_at": None,
                },
                "diagnostics": diag,
                "mapped_question_count": mapped_q_count,
            })

        covered_questions = sum(
            1 for q in STAR_QUESTION_MAP
            if q["primary"] in ready_slots or q["backup"] in ready_slots
        )
        return {
            "stories": stories_out,
            "question_map": list(STAR_QUESTION_MAP),
            "summary": {
                "total_slots": len(STAR_ARCHETYPES),
                "ready_count": len(ready_slots),
                "draft_count": len(draft_slots),
                "total_mapped_questions": len(STAR_QUESTION_MAP),
                "covered_questions": covered_questions,
            },
        }

    @router.put("/star-bank/{slot_id}")
    def save_star_story(slot_id: str, payload: SaveStarStoryPayload) -> dict[str, Any]:
        if slot_id not in STAR_SLOT_INDEX:
            raise HTTPException(status_code=404, detail="STAR story slot not found.")
        now = _now()
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """INSERT INTO star_bank_stories
                   (slot_id, title, situation, task, action, result, reflection, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(slot_id) DO UPDATE SET
                     title = excluded.title,
                     situation = excluded.situation,
                     task = excluded.task,
                     action = excluded.action,
                     result = excluded.result,
                     reflection = excluded.reflection,
                     updated_at = excluded.updated_at""",
                (
                    slot_id,
                    payload.title,
                    payload.situation,
                    payload.task,
                    payload.action,
                    payload.result,
                    payload.reflection,
                    now,
                ),
            )
            row = dict(conn.execute("SELECT * FROM star_bank_stories WHERE slot_id = ?", (slot_id,)).fetchone())
        return {"story": row, "diagnostics": diagnose_star_story(row)}

    @router.delete("/star-bank/{slot_id}", status_code=204)
    def clear_star_story(slot_id: str) -> None:
        if slot_id not in STAR_SLOT_INDEX:
            raise HTTPException(status_code=404, detail="STAR story slot not found.")
        with connect_database(Path(db_path)) as conn:
            conn.execute("DELETE FROM star_bank_stories WHERE slot_id = ?", (slot_id,))
        return None

    @router.get("/star-bank/export")
    def export_star_bank_markdown() -> dict[str, Any]:
        bank = get_star_bank()
        lines = [
            "# My 8-Story STAR Bank Workbook (Prepped)",
            f"*Ready stories: {bank['summary']['ready_count']}/8 · Behavioral questions covered: {bank['summary']['covered_questions']}/{bank['summary']['total_mapped_questions']}*",
            "",
        ]
        for st in bank["stories"]:
            s = st["saved"]
            diag = st["diagnostics"]
            heading = f"## {st['label']}" + (f" — {s['title']}" if s["title"] else "")
            lines.append(heading)
            lines.append(f"*Status: {diag['status'].upper()} · {diag['word_count']} words (~{diag['estimated_seconds']}s)*")
            lines.append("")
            for key in ("situation", "task", "action", "result", "reflection"):
                val = s.get(key) or "(Not drafted yet)"
                lines.append(f"- **{key.title()}:** {val}")
            lines.append("")
        lines.append("## 48 Behavioral Questions → Story Mapping")
        for q in STAR_QUESTION_MAP:
            p_label = STAR_SLOT_INDEX[q["primary"]]["label"]
            b_label = STAR_SLOT_INDEX[q["backup"]]["label"]
            lines.append(f"- **{q['question']}** -> Primary: *{p_label}* | Backup: *{b_label}* ({q['pivot']})")
        return {"markdown": "\n".join(lines), "summary": bank["summary"]}

    # --- GD & JAM (Just A Minute) Studio ---
    @router.get("/gd-jam/catalog")
    def gd_jam_catalog() -> dict[str, Any]:
        return {
            "jam_topics": list(JAM_TOPICS),
            "gd_drills": list(GD_ROOM_DRILLS),
            "polite_phrases": list(GD_POLITE_PHRASES),
        }

    @router.post("/gd-jam/evaluate", status_code=201)
    def submit_gd_jam(payload: EvaluateGdJamPayload) -> dict[str, Any]:
        evaluation = evaluate_gd_jam(
            payload.mode,
            payload.topic_id,
            payload.answer_text,
            payload.elapsed_seconds,
        )
        sid = str(uuid4())
        now = _now()
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """INSERT INTO gd_jam_sessions
                   (id, mode, topic_id, topic_title, answer_text, elapsed_seconds, band, evaluation_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    sid,
                    evaluation["mode"],
                    evaluation["topic_id"],
                    evaluation["topic_title"],
                    payload.answer_text,
                    payload.elapsed_seconds,
                    evaluation["band"],
                    json.dumps(evaluation, ensure_ascii=False),
                    now,
                ),
            )
        return {
            "session": {
                "id": sid,
                "mode": evaluation["mode"],
                "topic_id": evaluation["topic_id"],
                "topic_title": evaluation["topic_title"],
                "answer_text": payload.answer_text,
                "elapsed_seconds": payload.elapsed_seconds,
                "band": evaluation["band"],
                "evaluation": evaluation,
                "created_at": now,
            }
        }

    @router.get("/gd-jam/sessions")
    def list_gd_jam_sessions() -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute(
                "SELECT * FROM gd_jam_sessions ORDER BY created_at DESC, rowid DESC LIMIT 25"
            ).fetchall()
        sessions = [
            {
                "id": r["id"],
                "mode": r["mode"],
                "topic_id": r["topic_id"],
                "topic_title": r["topic_title"],
                "answer_text": r["answer_text"],
                "elapsed_seconds": r["elapsed_seconds"],
                "band": r["band"],
                "evaluation": json.loads(r["evaluation_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
        return {"sessions": sessions, "count": len(sessions)}

    @router.delete("/gd-jam/sessions/{session_id}", status_code=204)
    def delete_gd_jam_session(session_id: str) -> None:
        with connect_database(Path(db_path)) as conn:
            cursor = conn.execute("DELETE FROM gd_jam_sessions WHERE id = ?", (session_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="GD/JAM session not found.")
        return None

    return router
