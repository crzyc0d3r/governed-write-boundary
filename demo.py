"""Side-by-side demo: the same credit button with and without a runtime boundary.

Runs both FastAPI apps in-process (no servers needed) and prints what happens:

    python demo.py
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.governed import app as governed_app
from app.ungoverned import app as ungoverned_app


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def main() -> None:
    # ------------------------------------------------------------------ #
    section("1) UNGOVERNED: what the agent shipped")
    c = TestClient(ungoverned_app)
    print("balance before:", c.get("/balance/cust_001").json())
    r = c.post("/credit", json={"account_id": "cust_001", "amount_cents": 10_000})
    print("anonymous caller hits /credit:", r.json())
    print("balance after :", c.get("/balance/cust_001").json())
    print("-> committed instantly, by nobody in particular, recorded nowhere.")

    # ------------------------------------------------------------------ #
    section("2) GOVERNED: same function, behind the boundary")
    g = TestClient(governed_app)

    print("\n[a] anonymous caller is rejected:")
    r = g.post("/credit", json={"account_id": "cust_001", "amount_cents": 10_000})
    print("   ", r.status_code, r.json())

    print("\n[b] viewer role (the bot) lacks the permission group:")
    r = g.post("/credit", json={"account_id": "cust_001", "amount_cents": 10_000},
               headers={"X-API-Token": "token-bot"})
    print("   ", r.status_code, r.json())

    print("\n[c] support agent requests the credit -> approval gate trips:")
    r = g.post("/credit", json={"account_id": "cust_001", "amount_cents": 10_000},
               headers={"X-API-Token": "token-ana"})
    print("   ", r.status_code, r.json())
    approval_id = r.json()["approval_id"]

    print("\n[d] balance is unchanged while the write waits for a human:")
    r = g.get("/balance/cust_001", headers={"X-API-Token": "token-ana"})
    print("   ", r.json())

    print("\n[e] support agent cannot approve their own request:")
    r = g.post(f"/approvals/{approval_id}/approve", headers={"X-API-Token": "token-ana"})
    print("   ", r.status_code, r.json())

    print("\n[f] an approver signs off and the write commits:")
    r = g.post(f"/approvals/{approval_id}/approve", headers={"X-API-Token": "token-lee"})
    print("   ", r.status_code, r.json())

    print("\n[g] the audit log has a name and a timestamp for every step:")
    for entry in g.get("/audit", headers={"X-API-Token": "token-lee"}).json():
        print(f"    ts={entry['ts']:.0f} actor={entry['actor']:<18}"
              f" role={entry['role']:<9} action={entry['action']:<15}"
              f" outcome={entry['outcome']}")

    print("\nSame app code moved the money in both cases. The difference is the "
          "boundary the runtime put in front of it.")


if __name__ == "__main__":
    main()
