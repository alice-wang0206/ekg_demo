"""
Generates a small, didactic event log for the EKG demo.

Process: simple order handling with one resource who behaves badly.
The graph should reveal that 'Carol' skipping stock checks is a top driver
of order cancellations.

Run:
    python data/_generate_synthetic.py
"""

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

random.seed(42)

OUT = Path(__file__).parent / "synthetic_orders.csv"

RESOURCES = ["Alice", "Bob", "Carol"]
PRODUCTS = ["Widget-A", "Widget-B", "Widget-C", "Widget-D"]

# Carol is unreliable: high probability of skipping the stock check, which
# leads to cancellations later because oversold items can't ship.
SKIP_STOCK_PROB = {"Alice": 0.02, "Bob": 0.05, "Carol": 0.55}

START = datetime(2025, 1, 1, 9, 0, 0)


def make_case(case_id, start_time):
    rows = []
    t = start_time
    resource = random.choice(RESOURCES)
    product = random.choice(PRODUCTS)
    customer = f"C{random.randint(1, 30):03d}"

    def add(activity, mins, res=resource):
        nonlocal t
        t = t + timedelta(minutes=mins + random.randint(0, 5))
        rows.append({
            "case_id": case_id,
            "activity": activity,
            "timestamp": t.isoformat(),
            "resource": res,
            "product": product,
            "customer": customer,
        })

    add("Order Received", 0)

    skipped_stock = random.random() < SKIP_STOCK_PROB[resource]
    if not skipped_stock:
        add("Stock Check", random.randint(2, 8))

    add("Payment", random.randint(3, 10))

    # Cancellation logic: skipping stock causes most cancellations,
    # plus a small baseline rate for everyone.
    cancel_prob = 0.75 if skipped_stock else 0.06
    if random.random() < cancel_prob:
        add("Order Cancelled", random.randint(5, 15))
        return rows

    add("Pack", random.randint(5, 20))
    add("Ship", random.randint(10, 30))
    add("Order Completed", random.randint(60, 240))
    return rows


def main():
    all_rows = []
    t = START
    for i in range(1, 81):
        case_id = f"O{i:04d}"
        all_rows.extend(make_case(case_id, t))
        t = t + timedelta(hours=random.randint(1, 4))

    fields = ["case_id", "activity", "timestamp", "resource", "product", "customer"]
    with OUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(all_rows)

    cancelled = sum(1 for r in all_rows if r["activity"] == "Order Cancelled")
    print(f"Wrote {len(all_rows)} events across 80 cases ({cancelled} cancellations) -> {OUT}")


if __name__ == "__main__":
    main()
