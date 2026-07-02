# governed-write-boundary

A minimal, runnable demonstration of why AI-built apps fail in production — and of the fix:
put identity, permissions, approval gates, and audit logging in the **runtime boundary**
around the app, not in the app code itself.

## The problem

Ask a coding agent for "a support console with a button that issues an account credit" and it
will build exactly that: a working endpoint that UPDATEs production rows and moves real money
the instant anyone calls it. The model isn't the weak link — the code is fine. What's missing
is everything *around* the code: who is allowed to click, whether a human signs off on a
mutating write, and any record of what happened. The agent never adds that boundary because
it was never in the prompt, and prompt instructions are guidance the model can override, not
enforcement.

The durable answer is to make the boundary a property of the platform the app runs on:
credentials scoped server-side, access via shared permission groups, and writes gated and
logged centrally. Hosted runtimes like [Retool](https://retool.com) implement this pattern —
you can build the app anywhere (Claude Code, Cursor, etc.) and let the runtime supply
identity, permissions, approvals, and audit on the way to production. This repo implements
the same pattern from scratch, in ~300 lines, so you can see exactly what the boundary does.

## What it shows

- `app/ungoverned.py` — the app as the agent shipped it: `POST /credit` commits immediately,
  for any caller, with no trace.
- `app/governed.py` — the identical business function (`Store.apply_credit`) wrapped by a
  boundary layer: token → identity (SSO stand-in), role → permission groups, an approval
  gate that holds every mutating write for a human decision, and a central audit log.
- `demo.py` — runs both apps in-process and prints the contrast, ending with the audit trail.

## CODE MAP

| File | Responsibility |
|------|----------------|
| `app/store.py` | SQLite store: accounts ledger, pending approvals, audit log. Contains the one "dangerous" write, `apply_credit`. |
| `app/ungoverned.py` | FastAPI app with the raw credit endpoint — no identity, no gate, no log. |
| `app/governed.py` | FastAPI app wrapping the same store behind identity, permission groups, an approval gate, and audit logging. |
| `demo.py` | In-process walkthrough of both flows using FastAPI's TestClient. |
| `requirements.txt` | fastapi, uvicorn, httpx (for TestClient), pydantic. |
| `.gitignore` | Caches, DB files, artifacts. |

## Architecture

```mermaid
flowchart LR
    subgraph before [Ungoverned]
        A[Any caller] -->|POST /credit| W1[apply_credit UPDATE] --> DB1[(accounts)]
    end
    subgraph after [Governed boundary]
        B[Caller + token] --> ID[Identity resolution]
        ID --> PG[Permission groups]
        PG -->|allowed| GATE[Approval gate<br/>pending approval]
        GATE -->|human approves| W2[apply_credit UPDATE] --> DB2[(accounts)]
        ID --> LOG[(Audit log)]
        PG --> LOG
        GATE --> LOG
        W2 --> LOG
    end
```

## Run

```bash
pip install -r requirements.txt

# the full side-by-side walkthrough (no servers needed)
python demo.py

# or run the apps as real servers
uvicorn app.ungoverned:app --port 8001
uvicorn app.governed:app --port 8002
```

Demo identities (placeholders, not secrets): `token-ana` (support — can request credits),
`token-lee` (approver — can decide approvals), `token-bot` (viewer — read-only). Pass them
in the `X-API-Token` header.

Example against the governed server:

```bash
curl -X POST localhost:8002/credit \
  -H 'X-API-Token: token-ana' -H 'Content-Type: application/json' \
  -d '{"account_id": "cust_001", "amount_cents": 10000}'
# -> {"status": "pending_approval", "approval_id": "..."}

curl -X POST localhost:8002/approvals/<id>/approve -H 'X-API-Token: token-lee'
curl localhost:8002/audit -H 'X-API-Token: token-lee'
```

## Takeaway

The model makes writing the code almost free. It does nothing for the identity, permissions,
and audit trail that make the code safe to run — those have to come from where the app runs.
Keep the boundary in the runtime, and every app it hosts inherits it.
