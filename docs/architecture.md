# Architecture

Solid boxes are working code. Dashed boxes are simulated.

```mermaid
flowchart LR
    subgraph Inputs
        V[Vendor list]:::sim
        P[Pay-app export]:::sim
        D[PDF documents]:::sim
    end
    D --> X["Extraction<br/>AI reads, never decides"]
    X --> DB[("SQLite<br/>values, decisions, audit log")]
    V --> DB
    P --> DB
    R[rules.yaml] --> E
    DB --> E["Rules engine<br/>plain Python"]
    E --> C[READY / WARN / HOLD]
    C --> A["Review app<br/>a person approves"]
    C --> T[Excel tracker and weekly summary]
    C --> M[Email drafts, never sent]:::sim
    C --> N[Teams card, never posted]:::sim
    A --> Q[QuickBooks bills, written to files]:::sim
    classDef sim stroke-dasharray: 5 5
```

## Why it is built this way

- **The AI and the decision are separate.** The same readings and rules always give the same decision, and the rules can
  be tested without an AI.
- **The AI provider can be swapped.** OpenAI, Claude and the offline mock share one interface in `gate/providers/`.
- **History is kept.** Each run adds new readings and decisions. The database itself blocks changes to the audit log.
- **Approvals can lapse.** If a later run finds a new reason to hold a bill, the earlier approval no longer counts.
- **Tax IDs stay out.** Only the last four digits are stored or shown.
