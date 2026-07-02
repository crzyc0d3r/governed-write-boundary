"""The same credit button, behind a runtime boundary.

The application code that applies the credit is untouched (``Store.apply_credit``).
What changed is everything around it, supplied by the runtime rather than the model:

- **Identity**: callers present a token; the boundary resolves it to a user + role.
  (Stands in for SSO.)
- **Permission groups**: roles map to allowed actions; issuing credit requires the
  ``support`` group, deciding approvals requires ``approver``.
- **Approval gate**: mutating actions do not commit silently -- they become pending
  approvals that wait for a human with the right role.
- **Audit log**: every attempt, decision, and committed write lands in a central log
  with a name and a timestamp.

Run:
    uvicorn app.governed:app --port 8002
"""

from __future__ import annotations

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

from .store import Store

store = Store()
store.ensure_account("cust_001", balance_cents=5_000)

app = FastAPI(title="Support console (governed)")

# ---------------------------------------------------------------------------
# Identity + permission groups. In a real runtime this comes from SSO and
# centrally managed groups; tokens here are demo placeholders, not secrets.
# ---------------------------------------------------------------------------
USERS = {
    "token-ana": {"user": "ana@example.com", "role": "support"},
    "token-lee": {"user": "lee@example.com", "role": "approver"},
    "token-bot": {"user": "agent-bot", "role": "viewer"},
}

PERMISSIONS = {
    "issue_credit": {"support", "approver"},
    "decide_approval": {"approver"},
    "read": {"viewer", "support", "approver"},
}


def identity(x_api_token: str = Header(default="")) -> dict:
    caller = USERS.get(x_api_token)
    if caller is None:
        store.audit("unknown", "-", "auth", f"token={x_api_token[:8]}...", "rejected")
        raise HTTPException(status_code=401, detail="unknown identity")
    return caller


def require(action: str, caller: dict) -> None:
    if caller["role"] not in PERMISSIONS[action]:
        store.audit(caller["user"], caller["role"], action, "", "forbidden")
        raise HTTPException(
            status_code=403,
            detail=f"role '{caller['role']}' is not allowed to {action}",
        )


class CreditRequest(BaseModel):
    account_id: str
    amount_cents: int


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.post("/credit")
def request_credit(req: CreditRequest, caller: dict = Depends(identity)) -> dict:
    """Same button, same function behind it -- but the write now waits for a human."""
    require("issue_credit", caller)
    approval_id = store.queue_approval(
        "issue_credit", req.account_id, req.amount_cents, requested_by=caller["user"]
    )
    store.audit(
        caller["user"], caller["role"], "issue_credit",
        f"account={req.account_id} amount_cents={req.amount_cents}"
        f" approval={approval_id}", "pending_approval",
    )
    return {"status": "pending_approval", "approval_id": approval_id}


@app.get("/approvals")
def list_approvals(caller: dict = Depends(identity)) -> list[dict]:
    require("read", caller)
    return store.list_approvals()


@app.post("/approvals/{approval_id}/{decision}")
def decide(approval_id: str, decision: str, caller: dict = Depends(identity)) -> dict:
    require("decide_approval", caller)
    if decision not in {"approve", "deny"}:
        raise HTTPException(status_code=400, detail="decision must be approve|deny")
    try:
        approval = store.decide_approval(approval_id, caller["user"],
                                         approve=(decision == "approve"))
    except KeyError:
        raise HTTPException(status_code=404, detail="no such approval")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    result = {"approval": approval}
    if approval["status"] == "approved":
        new_balance = store.apply_credit(approval["account_id"], approval["amount_cents"])
        result["new_balance_cents"] = new_balance
        store.audit(
            caller["user"], caller["role"], "commit_credit",
            f"approval={approval_id} account={approval['account_id']}"
            f" amount_cents={approval['amount_cents']}", "committed",
        )
    else:
        store.audit(caller["user"], caller["role"], "deny_credit",
                    f"approval={approval_id}", "denied")
    return result


@app.get("/balance/{account_id}")
def balance(account_id: str, caller: dict = Depends(identity)) -> dict:
    require("read", caller)
    return {"account_id": account_id, "balance_cents": store.balance(account_id)}


@app.get("/audit")
def audit(caller: dict = Depends(identity)) -> list[dict]:
    require("read", caller)
    return store.audit_entries()
