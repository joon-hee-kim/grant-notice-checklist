"""Command line: python cli.py notice.pdf [notice2.pdf ...]

Results are saved under results/<file name>/ (checklist .md, table .xlsx, schedule .ics, raw result .json),
and each run against the real API adds one line to measure/runs.csv (used to measure the time saved).
"""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

from checklist.dates import today_kst
from checklist.export import dated_rows, to_excel, to_ics, to_markdown
from checklist.extract import ExtractError, parse_models
from checklist.pdf_text import PdfError
from checklist.pipeline import Result, run

ROOT = Path(__file__).parent
RUNS_CSV = ROOT / "measure" / "runs.csv"
RUNS_HEADER = ["run_at", "file", "pages", "chars", "model", "tool_sec", "items", "verified", "needs_review"]


def save_outputs(result: Result, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    today = today_kst()
    (out_dir / "checklist.md").write_text(to_markdown(result, today), encoding="utf-8")
    (out_dir / "checklist.xlsx").write_bytes(to_excel(result, today))
    if dated_rows(result):
        (out_dir / "schedule.ics").write_text(to_ics(result), encoding="utf-8", newline="")
    (out_dir / "result.json").write_text(
        json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
    )


def append_run(result: Result, path: Path = RUNS_CSV) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        if is_new:
            writer.writerow(RUNS_HEADER)
        writer.writerow([result.created_at, result.source_name, result.pages, result.chars, result.model,
                         result.seconds, len(result.rows), result.verified_count, result.review_count])


def print_summary(result: Result, out_dir: Path) -> None:
    print(f"✔ {result.source_name} → {result.title}")
    print(f"  {result.pages}쪽 · 모델 {result.model} · {result.seconds:.1f}초")
    for note in result.skipped:
        print(f"  건너뛴 모델 | {note}")
    print(f"  항목 {len(result.rows)}개: 원문 확인 {result.verified_count} · 직접 확인 필요 {result.review_count}")
    for row in result.rows:
        if not row.verified:
            print(f"    {row.status_label} | [{row.category}] {row.item} (p.{row.page})")
    print(f"  저장: {out_dir}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="지원사업 공고문 PDF → 신청 체크리스트")
    parser.add_argument("pdfs", nargs="+", type=Path, help="공고문 PDF 파일")
    parser.add_argument("--out", type=Path, default=ROOT / "results", help="결과를 저장할 폴더")
    parser.add_argument("--model", help="쓸 모델(쉼표로 여러 개). 기본: GEMINI_MODEL 환경 변수 또는 내장 목록")
    parser.add_argument("--mock", help="API 대신 쓸 응답 JSON(테스트용, 실행 기록을 남기지 않음)")
    parser.add_argument("--no-log", action="store_true", help="measure/runs.csv에 기록하지 않음")
    args = parser.parse_args(argv)

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key and not args.mock:
        print("GEMINI_API_KEY 환경 변수가 없어요. README의 'How to run'을 참고하세요.", file=sys.stderr)
        return 2
    models = parse_models(args.model or os.environ.get("GEMINI_MODEL"))

    failed = 0
    for pdf in args.pdfs:
        try:
            result = run(pdf.read_bytes(), pdf.name, api_key=api_key, models=models, mock_path=args.mock)
        except (PdfError, ExtractError, OSError) as exc:
            print(f"✘ {pdf.name}: {exc}", file=sys.stderr)
            failed += 1
            continue
        out_dir = args.out / pdf.stem
        save_outputs(result, out_dir)
        if not args.mock and not args.no_log:
            append_run(result, RUNS_CSV)
        print_summary(result, out_dir)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
