"""Summary of the time saved compared with manual work: python measure/summarize.py

Prints a Markdown table that can be pasted straight into the README.

- measure/timing.csv: records you fill in yourself (one line per notice)
    file          notice PDF file name (exactly the file name given to cli.py)
    order         manual_first (by hand first) or tool_first (tool first)
    manual_min    time it took to build the checklist by hand (minutes)
    review_min    time it took to review and fix the tool's result against the notice (minutes)
    missed_items  number of items in the hand-made checklist that the tool missed
    wrong_items   number of items in the tool's result that were wrong and had to be fixed
    notes         notes (optional)
- measure/runs.csv: run log that cli.py writes automatically (tool_sec = tool run time)

Tool-side time = run time + review time. If the same file was run several times, the last run is used.
"""
import csv
import sys
from pathlib import Path
from statistics import mean

HERE = Path(__file__).parent


def read_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    for encoding in ("utf-8-sig", "cp949"):  # a file saved from Excel on Korean Windows may be cp949
        try:
            with path.open(encoding=encoding, newline="") as file:
                return [r for r in csv.DictReader(file) if any((v or "").strip() for v in r.values())]
        except UnicodeDecodeError:
            continue
    raise SystemExit(f"Could not read {path.name}. Please save it in the 'CSV UTF-8' format.")


def number(value, field: str, name: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        raise SystemExit(f"Row {name}: the {field} value is not a number: {value!r}") from None


def summarize(timing_path: Path, runs_path: Path) -> str:
    runs = {row["file"].strip(): row for row in read_rows(runs_path)}  # for the same file, the last run wins
    records, notes = [], []
    for row in read_rows(timing_path):
        name = row["file"].strip()
        run = runs.get(name)
        if run is None:
            notes.append(f"- {name}: left out because runs.csv has no run for it (run it with cli.py on the real API).")
            continue
        tool_run = number(run["tool_sec"], "tool_sec", name) / 60
        review = number(row["review_min"], "review_min", name)
        records.append({
            "file": name,
            "order": (row.get("order") or "").strip(),
            "pages": run.get("pages", ""),
            "manual": number(row["manual_min"], "manual_min", name),
            "tool_run": tool_run,
            "review": review,
            "tool": tool_run + review,
            "items": int(run.get("items") or 0),
            "missed": int(number(row.get("missed_items") or 0, "missed_items", name)),
            "wrong": int(number(row.get("wrong_items") or 0, "wrong_items", name)),
        })
    if not records:
        return "\n".join(notes + ["measure/timing.csv has no records to summarize."])

    def saved(manual: float, tool: float) -> str:
        return f"{1 - tool / manual:.0%}" if manual else "-"

    lines = [
        "| Notice | Pages | Manual (min) | Run (min) | Review (min) | Tool total (min) | Saved | Items | Missed | Wrong |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in records:
        lines.append(f"| {r['file']} | {r['pages']} | {r['manual']:.1f} | {r['tool_run']:.1f} | {r['review']:.1f} | "
                     f"{r['tool']:.1f} | {saved(r['manual'], r['tool'])} | {r['items']} | {r['missed']} | {r['wrong']} |")
    manual_avg, tool_avg = mean(r["manual"] for r in records), mean(r["tool"] for r in records)
    lines.append(f"| **Average (n={len(records)})** | | **{manual_avg:.1f}** | {mean(r['tool_run'] for r in records):.1f} | "
                 f"{mean(r['review'] for r in records):.1f} | **{tool_avg:.1f}** | **{saved(manual_avg, tool_avg)}** | "
                 f"{sum(r['items'] for r in records)} | {sum(r['missed'] for r in records)} | "
                 f"{sum(r['wrong'] for r in records)} |")
    for order, label in (("manual_first", "By hand first"), ("tool_first", "Tool first")):
        group = [r for r in records if r["order"] == order]
        if group:
            notes.append(f"- {label} (n={len(group)}): manual {mean(r['manual'] for r in group):.1f} min → "
                         f"tool {mean(r['tool'] for r in group):.1f} min")
    return "\n".join(lines + [""] + notes)


if __name__ == "__main__":
    print(summarize(HERE / "timing.csv", HERE / "runs.csv"))
    sys.exit(0)
