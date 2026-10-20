# Auditing a 9.85-million-row e-commerce event log

A rule-based data-quality audit of an order-event log, and the reasoning behind each rule.

---

## The problem

Order-event logs are the audit trail behind every sale: an order is created, paid for,
shipped, delivered, sometimes refunded. Downstream systems (revenue reporting, fulfilment,
fraud detection) assume that log is clean. It usually is not.

This project asks one question:

> **Given a 9.85-million-row order-event log, which rows are defective, and what kind of
> defect is each one?**

A row is defective if it breaks a documented rule: a malformed identifier, an impossible
timestamp, an amount that does not equal quantity x price - discount + shipping, a field
that is required for its event type but blank, a duplicate event, a phone number that
cannot be dialled, or a refund larger than the payment it refers to.

The output is a set of original `event_id` values, each with the rule it violated.

---

## Dataset

**Source.** The log was supplied as course material for CISC7201 *Data Science
Programming* (University of Macau), as eight CSV files forming one event table with 18
columns (`event_id`, `order_id`, `event_type`, `event_time`, `source_system`,
`customer_id`, `name`, `tel`, `product_id`, `quantity`, `unit_price`,
`discount_amount`, `shipping_fee`, `amount`, `currency`, `payment_method`,
`transaction_id`, `shipment_id`).

**Usage permission.** Course-provided and used only for coursework. **Not redistributed
here.** The log contains customer names and phone numbers, so no real row is published in
this repository.

**What is in this repository instead.** `src/make_sample.py` generates a synthetic log with
the same schema and the same failure modes, so the pipeline runs end to end without any
restricted data. Every name, phone number and identifier it produces is fake.

**Scale.** 9,850,564 unique events across 8 CSV files, about 1 GB uncompressed. A 1% row
sample (96,743 events) is what the figures below were computed from; the table under
*Results* reports the full-scale numbers.

---

## Methods and tools

**Tools.** Python 3, pandas, matplotlib, pytest-style assertions. No database: the whole
pipeline is single-pass Pandas over chunked CSV reads.

**Approach.** Nine independent rules, each a pure function from a DataFrame to a boolean
series. A row is flagged if any rule fires; because rules are independent, every flag can
be traced to one explainable reason.

| Rule | What it catches |
| --- | --- |
| `event_type_not_canonical` | Labels outside the eight allowed event types, including `Paid`, `Dispatched`, `已签收` |
| `event_time_invalid` | Unparseable timestamps, impossible dates (`2025-02-30`), years outside 2025 |
| `amount_mismatch` | `amount != quantity * unit_price - discount_amount + shipping_fee` |
| `required_field_missing` | A field required for that event type is blank |
| `duplicate_event_id` | The same `event_id` appears more than once |
| `id_format_invalid` | `event_id` not `EV` + 12 digits, or `order_id` not `ORD` + 10 digits |
| `phone_invalid` | A non-blank phone that is not an 11-digit mainland mobile number |
| `vocabulary_variant` | `source_system` / `currency` / `payment_method` only match after case-folding, trimming or translation |
| `refund_exceeds_payment` | Order-level: refunded amount exceeds successfully paid amount |

Two design choices worth stating:

1. **Rules are row-local except one.** Eight rules can be evaluated on a single row. The
   refund rule needs the whole order, so it is computed with a grouped transform rather
   than a row-wise function.
2. **Normalisation is not correction.** `Paid` is reported as a defect, not silently
   rewritten to `PAYMENT_SUCCESS`. The audit reports what is wrong; deciding how to repair
   it is a separate, deliberate step.

---

## Key findings

| | |
| --- | --- |
| Unique events in the full log | 9,850,564 |
| Events judged defective by the course evaluator | 1,328,973 (13.49%) |
| Precision / recall / F1 of the submitted rule set | 96.01% / 93.34% / **94.66** |

Those scores come from the full course submission: a larger rule set, roughly 1,300 lines,
evaluated on all 9.85 million events by the course's EvalAI grader. **This repository is a
cleaned-up nine-rule version of the same approach**, written so that each rule can be read
and tested on its own. It reproduces the method and the qualitative findings; it does not
reproduce the exact score.

The breakdown below comes from the 1% row sample (96,743 events), where 8,090 events
(8.36%) were flagged.

**Finding 1 - the dominant defect is a formatting one, not a business-logic one.**

![Events flagged by rule](figures/fig1_flags_by_rule.png)

Identifier and vocabulary problems (`id_format_invalid`, `vocabulary_variant`,
`event_type_not_canonical`) account for roughly three quarters of all flags. Arithmetic
inconsistency (`amount_mismatch`) is the *rarest* category. The log does not mainly
mis-state money; it mis-spells things.

**Finding 2 - the worst rows are the ones with a hand-typed label.**

![Flag rate by event type](figures/fig2_by_event_type.png)

Once labels are normalised to their intended event type, defect rates sit between 5% and
13%, with refunds highest. The interesting part is what normalisation hides: *every*
row carrying a non-canonical label such as `ORDER CREATED` or `Delivery Complete` is
defective by construction - a 100% failure rate on a small population. The defect is not
spread evenly; it concentrates wherever a human typed the vocabulary instead of a system
emitting it.

**Finding 3 - defects are shallow: bad rows are bad in exactly one way.**

![Rules violated per flagged event](figures/fig3_rules_per_event.png)

94.9% of flagged events violate exactly one rule. This is the most actionable result:
because defects do not cascade, repair can be local and mechanical - fix the label, fix
the timestamp, fix the amount - rather than requiring a systemic reconstruction.

**Limitation.** The rule set was written by reading the specification, so its recall is
capped by how completely that specification can be turned into checks. The 6.66% of
defective rows the script misses are concentrated in exactly the places the written rules
are vaguest: conditions that depend on evidence spread across several events of the same
order. The evaluator also returns only aggregate precision and recall, not per-row labels,
so error analysis beyond the aggregate is coarse - we know *how many* defects we miss, not
confidently *which kind*.

---

## Running the analysis

```bash
git clone <this-repo-url>
cd data-science-project
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. generate a synthetic log (no restricted data required)
python src/make_sample.py --rows 6000 --out data/sample_events.csv

# 2. run the audit; writes reports/summary.json and reports/flagged_events.csv
python src/validate.py --data data/sample_events.csv --out reports

# 3. redraw the three figures
python src/analyze.py --data data/sample_events.csv --figures figures
```

To reproduce the published figures, point step 3 at the course dataset's 1% row sample
instead:

```bash
python src/analyze.py --data /path/to/project_01_1pct.csv --figures figures
```

`python src/validate.py --help` lists the options. Expected runtime on the 96,743-row
sample is about two seconds; the full 9.85M-row log takes a few minutes and needs roughly
4 GB of RAM.

---

## Repository layout

```
.
├── README.md
├── requirements.txt
├── src/
│   ├── make_sample.py   # synthetic log generator (no real data)
│   ├── validate.py      # the nine rules + driver
│   └── analyze.py       # figures
└── figures/
    ├── fig1_flags_by_rule.png
    ├── fig2_by_event_type.png
    └── fig3_rules_per_event.png
```

## Licence

Code: MIT. The dataset is course material and is not included or redistributed.
