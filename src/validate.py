"""Rule-based audit of an e-commerce order-event log.

Each rule is a pure function ``df -> boolean Series``; a row is flagged if any rule fires.
The rules are intentionally small and independent so that a flag can be traced back to a
single, explainable reason.

Column contract (18 columns, same as the course dataset):
    event_id, order_id, event_type, event_time, source_system, customer_id, name, tel,
    product_id, quantity, unit_price, discount_amount, shipping_fee, amount, currency,
    payment_method, transaction_id, shipment_id

Usage
-----
    python src/validate.py --data data/sample_events.csv --out reports
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------- vocabularies
EVENT_TYPES = {
    "ORDER_CREATED", "PAYMENT_SUCCESS", "PAYMENT_FAILED", "PAYMENT_PENDING",
    "SHIPPED", "DELIVERED", "REFUND", "CANCELLED",
}
SOURCES = {"TAOBAO", "JD", "PDD", "MEITUAN", "XIANYU"}
CURRENCIES = {"CNY", "USD", "EUR"}
PAYMENTS = {"ALIPAY", "WECHAT_PAY", "VISA", "MASTERCARD", "PAYPAL"}

REQUIRED_FIELDS = {
    "ORDER_CREATED": ["customer_id", "product_id", "quantity", "unit_price", "amount"],
    "PAYMENT_SUCCESS": ["amount", "payment_method", "transaction_id"],
    "PAYMENT_FAILED": ["amount", "payment_method"],
    "PAYMENT_PENDING": ["amount", "payment_method"],
    "SHIPPED": ["shipment_id"],
    "DELIVERED": ["shipment_id"],
    "REFUND": ["amount", "transaction_id"],
    "CANCELLED": [],
}

EVENT_ID_RE = re.compile(r"^EV\d{12}$")
ORDER_ID_RE = re.compile(r"^ORD\d{10}$")
TEL_RE = re.compile(r"^1[3-9]\d{9}$")

# free-text variants that should be folded into a canonical value
EVENT_SYNONYMS = {
    "order created": "ORDER_CREATED", "创建订单": "ORDER_CREATED", "下单": "ORDER_CREATED",
    "payment success": "PAYMENT_SUCCESS", "支付成功": "PAYMENT_SUCCESS", "paid": "PAYMENT_SUCCESS",
    "payment failed": "PAYMENT_FAILED", "payment failure": "PAYMENT_FAILED", "支付失败": "PAYMENT_FAILED",
    "payment pending": "PAYMENT_PENDING", "待支付": "PAYMENT_PENDING",
    "shipped": "SHIPPED", "dispatched": "SHIPPED", "已发货": "SHIPPED",
    "delivered": "DELIVERED", "delivery complete": "DELIVERED", "已签收": "DELIVERED",
    "refund": "REFUND", "refunded": "REFUND", "退款": "REFUND",
    "cancelled": "CANCELLED", "canceled": "CANCELLED", "已取消": "CANCELLED",
}

SOURCE_SYNONYMS = {"淘宝": "TAOBAO", "taobao": "TAOBAO", "京东": "JD", "jd": "JD",
                   "美团": "MEITUAN", "meituan": "MEITUAN", "拼多多": "PDD", "pdd": "PDD",
                   "闲鱼": "XIANYU", "xianyu": "XIANYU"}
CURRENCY_SYNONYMS = {"rmb": "CNY", "人民币": "CNY", "us dollar": "USD", "美元": "USD",
                     "euro": "EUR", "欧元": "EUR"}
PAYMENT_SYNONYMS = {"支付宝": "ALIPAY", "ali pay": "ALIPAY", "alipay": "ALIPAY",
                    "微信支付": "WECHAT_PAY", "wechat pay": "WECHAT_PAY",
                    "wechat_pay": "WECHAT_PAY", "paypal": "PAYPAL"}


# ---------------------------------------------------------------- helpers
def to_number(series: pd.Series) -> pd.Series:
    """'1,234.50' / '$12.3' / '12元' -> float, unparseable -> NaN."""
    cleaned = (series.astype("string")
                     .str.replace(r"[,\s$¥€元]", "", regex=True)
                     .str.strip())
    return pd.to_numeric(cleaned, errors="coerce")


def normalise(series: pd.Series, synonyms: dict[str, str]) -> pd.Series:
    base = series.astype("string").fillna("").str.strip()
    lowered = base.str.lower()
    mapped = lowered.map(lambda v: synonyms.get(v, v.upper()))
    return mapped


def is_blank(series: pd.Series) -> pd.Series:
    return series.astype("string").fillna("").str.strip().eq("")


# ---------------------------------------------------------------- rules
def rule_event_type(df: pd.DataFrame) -> pd.Series:
    """event_type must be one of the eight canonical values (exact spelling)."""
    return ~df["event_type"].astype("string").isin(EVENT_TYPES)


def rule_time(df: pd.DataFrame) -> pd.Series:
    """event_time must parse as a real timestamp inside the 2025 reporting year."""
    parsed = pd.to_datetime(df["event_time"], errors="coerce", utc=True,
                            format="ISO8601")
    return parsed.isna() | (parsed.dt.year != 2025)


def rule_amount_math(df: pd.DataFrame) -> pd.Series:
    """amount must equal quantity * unit_price - discount_amount + shipping_fee."""
    qty = to_number(df["quantity"])
    price = to_number(df["unit_price"])
    discount = to_number(df["discount_amount"]).fillna(0.0)
    shipping = to_number(df["shipping_fee"]).fillna(0.0)
    amount = to_number(df["amount"])

    computable = qty.notna() & price.notna() & amount.notna()
    expected = qty * price - discount + shipping
    mismatch = computable & ((amount - expected).abs() > 0.02)
    return mismatch


def rule_required_fields(df: pd.DataFrame) -> pd.Series:
    """Fields required for a given event type must not be blank."""
    flagged = pd.Series(False, index=df.index)
    for etype, fields in REQUIRED_FIELDS.items():
        if not fields:
            continue
        rows = df["event_type"].astype("string").eq(etype)
        for field in fields:
            flagged |= rows & is_blank(df[field])
    return flagged


def rule_duplicate_event_id(df: pd.DataFrame) -> pd.Series:
    return df["event_id"].duplicated(keep=False)


def rule_id_format(df: pd.DataFrame) -> pd.Series:
    ev_ok = df["event_id"].astype("string").str.match(EVENT_ID_RE)
    or_ok = df["order_id"].astype("string").str.match(ORDER_ID_RE)
    return ~(ev_ok & or_ok)


def rule_tel(df: pd.DataFrame) -> pd.Series:
    """A provided phone number must be an 11-digit mainland mobile number."""
    tel = df["tel"].astype("string").fillna("").str.strip()
    return ~is_blank(tel) & ~tel.str.match(TEL_RE)


def rule_vocabulary_variants(df: pd.DataFrame) -> pd.Series:
    """Values that only match after case-folding, trimming or translation."""
    src = df["source_system"].astype("string").fillna("").str.strip()
    cur = df["currency"].astype("string").fillna("").str.strip()
    pay = df["payment_method"].astype("string").fillna("").str.strip()
    return (
        ~is_blank(src) & src.ne(normalise(df["source_system"], SOURCE_SYNONYMS))
        | ~is_blank(cur) & cur.ne(normalise(df["currency"], CURRENCY_SYNONYMS))
        | ~is_blank(pay) & pay.ne(normalise(df["payment_method"], PAYMENT_SYNONYMS))
    )


def rule_refund_exceeds_payment(df: pd.DataFrame) -> pd.Series:
    """Order-level: money refunded can never exceed money successfully paid."""
    amount = to_number(df["amount"]).fillna(0.0)
    etype = df["event_type"].astype("string")
    paid = amount.where(etype.eq("PAYMENT_SUCCESS"), 0.0).groupby(df["order_id"]).transform("sum")
    refunded = amount.where(etype.eq("REFUND"), 0.0).groupby(df["order_id"]).transform("sum")
    return etype.eq("REFUND") & (refunded > paid + 0.02)


RULES = {
    "event_type_not_canonical": rule_event_type,
    "event_time_invalid": rule_time,
    "amount_mismatch": rule_amount_math,
    "required_field_missing": rule_required_fields,
    "duplicate_event_id": rule_duplicate_event_id,
    "id_format_invalid": rule_id_format,
    "phone_invalid": rule_tel,
    "vocabulary_variant": rule_vocabulary_variants,
    "refund_exceeds_payment": rule_refund_exceeds_payment,
}


# ---------------------------------------------------------------- driver
def load(path: str | Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype="string", keep_default_na=False, encoding="utf-8-sig")


def audit(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (per-rule flags, per-row flags)."""
    rule_flags = pd.DataFrame({name: fn(df).fillna(False).astype(bool)
                               for name, fn in RULES.items()}, index=df.index)
    return rule_flags, rule_flags.any(axis=1)


def summarise(df: pd.DataFrame, rule_flags: pd.DataFrame, row_flags: pd.Series) -> dict:
    summary = {
        "rows": int(len(df)),
        "flagged_rows": int(row_flags.sum()),
        "flagged_rate": round(float(row_flags.mean()), 4) if len(df) else 0.0,
        "by_rule": {c: int(rule_flags[c].sum()) for c in rule_flags.columns},
        "by_event_type": (
            df.assign(_flag=row_flags)
              .groupby(df["event_type"].astype("string").fillna(""))["_flag"]
              .agg(["size", "sum"])
              .rename(columns={"size": "events", "sum": "flagged"})
              .assign(rate=lambda d: (d["flagged"] / d["events"]).round(4))
              .to_dict("index")
        ),
    }
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/sample_events.csv")
    ap.add_argument("--out", default="reports")
    args = ap.parse_args()

    df = load(args.data)
    rule_flags, row_flags = audit(df)
    summary = summarise(df, rule_flags, row_flags)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
    df.loc[row_flags, ["event_id", "order_id", "event_type"]].to_csv(
        out / "flagged_events.csv", index=False)
    rule_flags.to_csv(out / "rule_matrix.csv", index=False)

    print(f"rows={summary['rows']:,}  flagged={summary['flagged_rows']:,} "
          f"({summary['flagged_rate']:.2%})")
    for name, count in sorted(summary["by_rule"].items(), key=lambda kv: -kv[1]):
        print(f"  {name:<26} {count:>7,}")


if __name__ == "__main__":
    main()
