import sqlite3
from dataclasses import replace

import pytest

from checklist.store import get_run, list_runs, open_db, save_run

PDF = b"%PDF the bytes of one notice"  # save_run only takes the hash and the size of the file
OTHER_PDF = b"%PDF the bytes of another notice"


@pytest.fixture
def db(tmp_path):
    with open_db(tmp_path / "test.db") as connection:
        yield connection


def count(db, table: str) -> int:
    # a table name cannot be a ? placeholder; it is put into the text here because the tests pass fixed names only
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_saved_run_reads_back_with_every_field_of_result_json(db, sample_result):
    run_id = save_run(db, sample_result, PDF)
    saved = get_run(db, run_id)
    expected = sample_result.to_dict()  # what cli.py writes to result.json
    assert {key: saved[key] for key in expected} == expected  # rows included, in the same order
    assert (saved["id"], saved["notice_id"], len(saved["sha256"])) == (1, 1, 64)
    positions = [position for (position,) in db.execute("SELECT position FROM items ORDER BY id")]
    assert positions == list(range(1, 22))  # the place of each row in the checklist is stored, from 1


def test_counts_are_counted_in_sql_and_match_the_result(db, sample_result):
    save_run(db, sample_result, PDF)
    [listed] = list_runs(db)
    assert (listed["items"], listed["verified"], listed["needs_review"]) == (21, 18, 3)
    assert (sample_result.verified_count, sample_result.review_count) == (18, 3)
    assert "rows" not in listed  # the list leaves the rows out


def test_same_file_is_one_notice_with_many_runs(db, sample_result):
    first = save_run(db, sample_result, PDF)
    again = save_run(db, replace(sample_result, source_name="renamed.pdf"), PDF)
    other = save_run(db, replace(sample_result, source_name="other.pdf"), OTHER_PDF)
    assert [get_run(db, run_id)["notice_id"] for run_id in (first, again, other)] == [1, 1, 2]
    assert (count(db, "notices"), count(db, "runs"), count(db, "items")) == (2, 3, 63)
    notices = db.execute("SELECT file_name, size_bytes, created_at FROM notices ORDER BY id").fetchall()
    assert [tuple(notice) for notice in notices] == [  # a notice keeps the name of its first upload
        ("sample_notice.pdf", len(PDF), sample_result.created_at),
        ("other.pdf", len(OTHER_PDF), sample_result.created_at),
    ]
    assert get_run(db, again)["source_name"] == "renamed.pdf"  # the run keeps the name of its own upload


def test_list_is_newest_first_and_can_be_paged(db, sample_result):
    for _ in range(3):
        save_run(db, sample_result, PDF)
    assert [run["id"] for run in list_runs(db)] == [3, 2, 1]
    assert [run["id"] for run in list_runs(db, limit=2)] == [3, 2]
    assert [run["id"] for run in list_runs(db, limit=2, offset=2)] == [1]


def test_run_without_rows_is_still_listed_with_zero_counts(db, sample_result):
    run_id = save_run(db, replace(sample_result, rows=[]), PDF)
    [listed] = list_runs(db)
    assert (listed["id"], listed["items"], listed["verified"], listed["needs_review"]) == (run_id, 0, 0, 0)
    assert get_run(db, run_id)["rows"] == []


def test_skipped_model_notes_are_kept_as_a_list(db, sample_result):
    notes = [
        "gemini-3.8-flash: 503 UNAVAILABLE high demand (1.9초)",
        'm2: 응답이 "체크리스트" 형식에 맞지 않음(2곳) (0.4초)',  # quotes and Korean must survive the JSON column
    ]
    run_id = save_run(db, replace(sample_result, model="m3", skipped=notes), PDF)
    assert get_run(db, run_id)["skipped"] == notes
    assert list_runs(db)[0]["skipped"] == notes


def test_failed_save_leaves_nothing_behind(db, sample_result):
    broken_row = replace(sample_result.rows[1], item=None)  # `item` is NOT NULL, so the second row cannot be saved
    broken = replace(sample_result, rows=[sample_result.rows[0], broken_row])
    with pytest.raises(sqlite3.IntegrityError):
        save_run(db, broken, PDF)
    # the notice, the run and the first row had already been written when the second row failed: all rolled back
    assert (count(db, "notices"), count(db, "runs"), count(db, "items")) == (0, 0, 0)
    assert save_run(db, sample_result, PDF) == 1  # and the next save starts clean


def test_run_that_does_not_exist_is_none(db, sample_result):
    assert get_run(db, 1) is None
    save_run(db, sample_result, PDF)
    assert get_run(db, 2) is None


def test_item_cannot_point_at_a_run_that_does_not_exist(db):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute(
            'INSERT INTO items (run_id, position, category, item, evidence, page, model_page, "when", required,'
            " date, time, status, score, verified) VALUES (99, 1, '일정', 'x', 'x', 1, 1, '', '', '', '', 'ok', 100, 1)"
        )


def test_verified_flag_can_only_be_0_or_1(db, sample_result):
    save_run(db, sample_result, PDF)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):  # the counts add this column up, so 2 must not get in
        db.execute("UPDATE items SET verified = 2 WHERE position = 1")


def test_data_is_still_there_when_the_file_is_opened_again(tmp_path, sample_result):
    path = tmp_path / "data" / "checklist.db"  # the folder does not exist yet: open_db creates it
    with open_db(path) as connection:
        run_id = save_run(connection, sample_result, PDF)
    with open_db(path) as connection:  # the table script runs again and must not touch what is there
        assert get_run(connection, run_id)["program_name"] == sample_result.program_name
        assert count(connection, "items") == 21
