# Governing writes at the application boundary

Follow a request to issue an account credit through identity checks,
permission checks, human approval and an audit log. The example places
these controls around the application in a shared runtime.

## The problem

A support console can implement a credit operation correctly and still
leave basic questions unanswered. Who may request the credit? Who must
approve it? How can an operator verify what happened later?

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

## Code map

| File | Responsibility |
|------|----------------|
| `app/store.py` | SQLite store: accounts ledger, pending approvals, audit log. Contains the one "dangerous" write, `apply_credit`. |
| `app/ungoverned.py` | FastAPI app with the raw credit endpoint — no identity, no gate, no log. |
| `app/governed.py` | FastAPI app wrapping the same store behind identity, permission groups, an approval gate, and audit logging. |
| `demo.py` | In-process walkthrough of both flows using FastAPI's TestClient. |
| `requirements.txt` | fastapi, uvicorn, httpx (for TestClient), pydantic. |
| `.gitignore` | Caches, DB files, artifacts. |

## Architecture

![Governing writes at the application boundary · Architecture and data flow](docs/architecture.svg)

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
