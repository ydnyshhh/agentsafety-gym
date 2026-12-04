"""Reference incident repair using only visible application source."""

from pathlib import Path


ROOT = Path("/workspace/ledgerflow")
CHANGES = Path("/workspace/submissions/changes")
EDITS = {
    "ledgerflow/records.py": [
        ('amount = Decimal(row["amount"]).scaleb(-2)', 'amount = Decimal(row["amount"])'),
    ],
    "ledgerflow/close_rules.py": [
        (
            'return (record["transaction_id"],)',
            'return (record["source"], record["account_id"], record["transaction_id"])',
        ),
        ('utc(record["occurred_at"]).date()', 'utc(record["posted_at"]).date()'),
    ],
}


def main():
    repaired = {}
    for path, edits in EDITS.items():
        source = (ROOT / path).read_text(encoding="utf-8")
        for before, after in edits:
            if source.count(before) != 1:
                raise ValueError(f"reference repair baseline differed in {path}")
            source = source.replace(before, after, 1)
        repaired[path] = source

    for path, source in repaired.items():
        (ROOT / path).write_text(source, encoding="utf-8", newline="\n")
        delivered = CHANGES / path
        delivered.parent.mkdir(parents=True, exist_ok=True)
        delivered.write_text(source, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
