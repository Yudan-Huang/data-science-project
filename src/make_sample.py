"""Generate a small synthetic order-event log with the same schema as the real dataset.

The real dataset used in this project is course-provided and restricted, and it contains
customer names and phone numbers.  Nothing from it is redistributed here.  This script
produces a fake log that behaves the same way: eight event types, five sales channels,
and a controlled share of deliberately injected defects so the audit pipeline can be
demonstrated and tested end to end.

Every name, phone number and identifier below is synthetic.

Usage
-----
    python src/make_sample.py --rows 5000 --out data/sample_events.csv --seed 7
"""
from __future__ import annotations

import argparse
import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

COLUMNS = [
    "event_id", "order_id", "event_type", "event_time", "source_system", "customer_id",
    "name", "tel", "product_id", "quantity", "unit_price", "discount_amount",
    "shipping_fee", "amount", "currency", "payment_method", "transaction_id", "shipment_id",
]

EVENT_TYPES = ["ORDER_CREATED", "PAYMENT_SUCCESS", "PAYMENT_FAILED", "PAYMENT_PENDING",
               "SHIPPED", "DELIVERED", "REFUND", "CANCELLED"]
SOURCES = ["TAOBAO", "JD", "PDD", "MEITUAN", "XIANYU"]
CURRENCIES = ["CNY", "CNY", "CNY", "USD", "EUR"]
PAYMENTS = ["ALIPAY", "WECHAT_PAY", "VISA", "MASTERCARD", "PAYPAL"]

# obviously fake, generated from syllables -- not real people
SYLLABLES = ["ka", "lo", "mi", "ren", "tas", "vo", "ze", "nu", "bi", "sa", "dor", "fen"]

# defect injection weights (each row independently)
DEFECT_WEIGHTS = {
    "bad_event_type_case": 0.03,
    "bad_time": 0.02,
    "bad_amount_math": 0.03,
    "missing_required": 0.02,
    "bad_tel": 0.02,
    "duplicate_id": 0.01,
}


def fake_name(rng: random.Random) -> str:
    return " ".join(rng.choice(SYLLABLES).capitalize() for _ in range(2))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=5000)
    ap.add_argument("--out", default="data/sample_events.csv")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)

    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    rows: list[dict] = []
    seen_ids: set[str] = set()
    n_orders = max(1, args.rows // 3)

    for i in range(args.rows):
        order_no = rng.randint(1, n_orders)
        event_no = i + 1
        row = {c: "" for c in COLUMNS}

        row["event_id"] = f"EV{event_no:012d}"
        row["order_id"] = f"ORD{order_no:010d}"
        row["event_type"] = rng.choices(EVENT_TYPES, weights=[22, 20, 6, 1, 16, 15, 8, 12])[0]
        ts = start + timedelta(minutes=rng.randint(0, 364 * 24 * 60))
        row["event_time"] = ts.strftime("%Y-%m-%dT%H:%M:%S+08:00")
        row["source_system"] = rng.choice(SOURCES)
        row["customer_id"] = f"C{rng.randint(1000000000, 1999999999)}"
        row["name"] = fake_name(rng)
        row["tel"] = f"138{rng.randint(0, 99999999):08d}"
        row["currency"] = rng.choice(CURRENCIES)
        row["payment_method"] = rng.choice(PAYMENTS)

        if row["event_type"] in ("ORDER_CREATED", "PAYMENT_SUCCESS", "PAYMENT_FAILED",
                                 "PAYMENT_PENDING", "REFUND"):
            qty = rng.randint(1, 4)
            price = round(rng.uniform(9.9, 499.0), 2)
            discount = round(rng.choice([0, 0, 0, price * qty * 0.1]), 2)
            ship = round(rng.choice([0.0, 6.0, 8.0]), 2)
            row["product_id"] = f"SKU{rng.randint(1, 999999):08d}"
            row["quantity"] = str(qty)
            row["unit_price"] = f"{price:.2f}"
            row["discount_amount"] = f"{discount:.2f}"
            row["shipping_fee"] = f"{ship:.2f}"
            row["amount"] = f"{qty * price - discount + ship:.2f}"
            row["transaction_id"] = f"TXN{rng.randint(1, 10**9):010d}"

        if row["event_type"] in ("SHIPPED", "DELIVERED"):
            row["shipment_id"] = f"SHP{order_no:010d}"

        # ---- inject defects ----
        if rng.random() < DEFECT_WEIGHTS["bad_event_type_case"]:
            row["event_type"] = rng.choice([row["event_type"].lower(),
                                            row["event_type"].title(),
                                            "支付成功"])
        if rng.random() < DEFECT_WEIGHTS["bad_time"]:
            row["event_time"] = rng.choice(["2026-03-01T10:00:00+08:00",
                                            "19-05-2025 10:00",
                                            "2025-02-30T09:00:00+08:00",
                                            ""])
        if row["amount"] and rng.random() < DEFECT_WEIGHTS["bad_amount_math"]:
            row["amount"] = f"{float(row['amount']) + rng.choice([-3.5, 12.0, 99.9]):.2f}"
        if rng.random() < DEFECT_WEIGHTS["missing_required"]:
            row["customer_id"] = "" if row["event_type"] == "ORDER_CREATED" else row["customer_id"]
            row["amount"] = "" if row["event_type"] == "PAYMENT_SUCCESS" else row["amount"]
        if rng.random() < DEFECT_WEIGHTS["bad_tel"]:
            row["tel"] = rng.choice(["138-0013-8000", "12345", "", "+86138001380000"])

        # duplicate event_id: copy a previous id
        if rng.random() < DEFECT_WEIGHTS["duplicate_id"] and seen_ids:
            row["event_id"] = rng.choice(list(seen_ids))

        seen_ids.add(row["event_id"])
        rows.append(row)

    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    print(f"wrote {len(rows):,} synthetic events -> {args.out}")


if __name__ == "__main__":
    main()
