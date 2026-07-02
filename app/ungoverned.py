"""The app exactly as a coding agent tends to ship it.

One button, one endpoint, and the credit lands in production the instant anyone
calls it. No identity, no role check, no approval, no audit trail -- because none
of that was in the prompt.

Run:
    uvicorn app.ungoverned:app --port 8001
"""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

from .store import Store

store = Store()
store.ensure_account("cust_001", balance_cents=5_000)

app = FastAPI(title="Support console (ungoverned)")


class CreditRequest(BaseModel):
    account_id: str
    amount_cents: int


@app.post("/credit")
def issue_credit(req: CreditRequest) -> dict:
    """Anyone who can reach this endpoint moves real money. Immediately."""
    new_balance = store.apply_credit(req.account_id, req.amount_cents)
    return {
        "status": "applied",
        "account_id": req.account_id,
        "credited_cents": req.amount_cents,
        "new_balance_cents": new_balance,
    }


@app.get("/balance/{account_id}")
def balance(account_id: str) -> dict:
    return {"account_id": account_id, "balance_cents": store.balance(account_id)}
