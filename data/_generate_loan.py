"""
Generates a realistic event log inspired by BPI Challenge 2017 (loan applications).
This is NOT the real BPIC data (which is downloadable separately) — it's a
plausible synthetic version with similar structure: applications, multiple
offers per application, abandonment, rework loops, multiple resources.

Multi-entity structure:
  - Each event belongs to an application (case_id)
  - Each event also references a customer
  - Each event also references at most one offer (offer_id)
  - Each event has a resource (employee or 'System')

Run:
    python data/_generate_loan.py
"""

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

random.seed(7)

OUT = Path(__file__).parent / "bpic_loan_sample.csv"

EMPLOYEES = [f"User_{i:03d}" for i in range(1, 21)]
SYSTEM = "System"

# Some employees are slower at offer validation (drives cycle-time RCA)
SLOW_EMPLOYEES = set(random.sample(EMPLOYEES, 4))

# Some employees have higher denial rates (drives outcome RCA)
HARSH_EMPLOYEES = set(random.sample(EMPLOYEES, 3))

START = datetime(2024, 1, 1, 8, 0, 0)


def hours(low, high):
    return random.uniform(low, high)


def make_application(app_idx, t0):
    """Generate one application's events. Returns (rows, outcome)."""
    app_id = f"App_{app_idx:05d}"
    customer = f"Cust_{random.randint(1, 600):04d}"
    requested = random.choice([5_000, 10_000, 15_000, 20_000, 25_000, 30_000, 50_000])
    rows = []
    t = t0

    handler = random.choice(EMPLOYEES)

    def add(activity, res, offer_id="", dt_hours=None):
        nonlocal t
        if dt_hours is None:
            dt_hours = hours(0.05, 1.5)
        if res in SLOW_EMPLOYEES and activity.startswith("O_"):
            dt_hours *= random.uniform(2.0, 4.0)
        t = t + timedelta(hours=dt_hours)
        rows.append({
            "case_id": app_id,
            "activity": activity,
            "timestamp": t.isoformat(timespec="seconds"),
            "resource": res,
            "customer": customer,
            "offer_id": offer_id,
            "requested_amount": requested,
        })

    # --- Application phase ---
    add("A_Created", SYSTEM, dt_hours=0.0)
    add("A_Submitted", SYSTEM, dt_hours=hours(0.01, 0.1))

    # 8% of submissions are incomplete and end here
    if random.random() < 0.08:
        add("A_Pincomplete", handler, dt_hours=hours(0.5, 4))
        return rows, "A_Pincomplete"

    add("A_Concept", handler, dt_hours=hours(0.5, 6))
    add("A_Accepted", handler, dt_hours=hours(0.5, 4))

    # --- Offer phase: 1 to 3 offers, each with a small lifecycle ---
    n_offers = random.choices([1, 2, 3], weights=[0.55, 0.30, 0.15])[0]
    offers = []
    for j in range(n_offers):
        oid = f"Offer_{app_idx:05d}_{j+1}"
        offers.append(oid)
        offer_handler = random.choice(EMPLOYEES)
        add("O_Created", offer_handler, offer_id=oid)
        add("O_Sent", SYSTEM, offer_id=oid, dt_hours=hours(0.1, 2))

        # Customer responds (or doesn't)
        r = random.random()
        if r < 0.55:
            add("O_Returned", offer_handler, offer_id=oid, dt_hours=hours(8, 72))
        elif r < 0.85:
            add("O_Cancelled", offer_handler, offer_id=oid, dt_hours=hours(48, 240))
        else:
            # No response — abandoned offer
            pass

    # --- Final decision ---
    # Harsh employees deny more often. Higher requested amounts denied more often.
    base_deny = 0.18
    if handler in HARSH_EMPLOYEES:
        base_deny += 0.20
    if requested >= 30_000:
        base_deny += 0.10
    # If all offers were cancelled, much more likely to deny
    if all(any(rw["offer_id"] == o and rw["activity"] == "O_Cancelled" for rw in rows) for o in offers):
        base_deny += 0.25

    deny_prob = min(base_deny, 0.85)

    # ~5% of applications are abandoned with no decision event
    if random.random() < 0.05:
        return rows, "Abandoned"

    if random.random() < deny_prob:
        add("A_Denied", handler, dt_hours=hours(2, 24))
        return rows, "A_Denied"
    else:
        add("A_Validating", handler, dt_hours=hours(2, 24))
        # Small rework loop
        if random.random() < 0.20:
            add("A_Incomplete", handler, dt_hours=hours(4, 48))
            add("A_Validating", handler, dt_hours=hours(4, 48))
        add("A_Approved", handler, dt_hours=hours(1, 12))
        add("A_Pending", SYSTEM, dt_hours=hours(0.5, 4))
        return rows, "A_Approved"


def main():
    all_rows = []
    outcomes = {"A_Approved": 0, "A_Denied": 0, "A_Pincomplete": 0, "Abandoned": 0}
    t = START
    for i in range(1, 501):
        rows, outcome = make_application(i, t)
        all_rows.extend(rows)
        outcomes[outcome] += 1
        # Stagger application arrivals
        t = t + timedelta(minutes=random.randint(15, 240))

    fields = ["case_id", "activity", "timestamp", "resource",
              "customer", "offer_id", "requested_amount"]
    with OUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"Wrote {len(all_rows)} events across 500 applications -> {OUT}")
    print("Outcome distribution:")
    for k, v in outcomes.items():
        print(f"  {k:18s} {v}")


if __name__ == "__main__":
    main()
