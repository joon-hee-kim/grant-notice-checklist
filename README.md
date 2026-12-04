# Grant Notice Checklist (지원사업 공고 체크리스트)

[![CI](https://github.com/joon-hee-kim/grant-notice-checklist/actions/workflows/ci.yml/badge.svg)](https://github.com/joon-hee-kim/grant-notice-checklist/actions/workflows/ci.yml)

Upload the PDF of a Korean government or public-agency grant notice, and this tool turns it into a checklist of **eligibility · exclusions · documents · schedule**.
An LLM (Gemini) attaches an evidence quote from the notice and its page number to every item, and the code then **checks again that each quote really is in the source text**, so that items the AI copied wrongly or made up are flagged separately.

The tool is made for Korean notices and for applicants who read Korean, so its screens, its output files, and the instructions it gives the LLM are in Korean. The code comments and this README are in English.

- Output: on-screen checklist, Markdown, Excel, schedule calendar (.ics, with a reminder one day before a deadline)
- API server (FastAPI): upload a PDF and get the checklist as JSON; every run is saved in an SQLite database (see [How to run](#how-to-run-macos))
- Docker image of the API server; every push to GitHub runs the tests and builds and tries the image (GitHub Actions)

![The web app showing the checklist of the fictional demo notice, with the source check result of each row](docs/screenshot.png)

*A run of the fictional demo notice (`samples/sample_notice.pdf`, the `예시 공고로 해 보기` button) with `gemini-3.5-flash-lite` on 2026-12-04.*

## Why I built it

Grant notices are long and every agency uses its own format, so pulling out the eligibility conditions, exclusions, required documents, and deadlines by hand takes time, and things are easy to miss.
Summarizing with an LLM is fast, but one problem remains: **the summary cannot be trusted as it is**. So this tool puts "extract quickly" and "check what was extracted against the source" into a single flow.

How well this works was measured afterwards on six real notices, which were short. The values the tool extracted were right, but checking every row took longer than making the list by hand: see [Measured results](#measured-results).

## How it works

```
PDF ─▶ text per page ─▶ Gemini structured output ───────▶ source check ─▶ checklist · Excel · calendar
       [p.1] [p.2]…     item + evidence + page number       ✅ ⚠️ ❌
```

1. **Text extraction** (`checklist/pdf_text.py`): extracts the text of each page and puts a `[p.N]` marker in front of it. The same text is used as the LLM input and for the source check.
   Sorting the text by position would mix text that wraps inside a table cell with the text of the next cell (e.g. `동의서 1 … 붙임 서식 2 … 부`), so the text is used in the order it is written in the PDF.
   Two repairs are made on the way, both for PDFs saved from the Hangul word processor. Some of them store no space characters, so the text reads `청년이중심이되는`: a wide gap between two characters becomes a space. And bullets drawn in a symbol font come out as letters (`y`): a letter in a symbol font becomes `•`.
2. **Extraction** (`checklist/extract.py`): the Pydantic schema is passed to Gemini structured output, so the JSON always comes back in the same shape.
   Every item must come with evidence copied verbatim from the source and a page number. If a model cannot be used (temporarily overloaded, no access, free quota used up), the next model is tried, and the result shows which models were skipped and why.
3. **Source check** (`checklist/verify.py`): compares the texts after stripping spaces, line breaks, and symbols. The result is shown in the `원문 대조` column.

   | Result on screen | Meaning |
   |---|---|
   | ✅ 원문 확인 | **Verified in source.** The evidence is on the page the model gave, exactly as quoted. Pieces that are apart in the source are shown with `…` between them |
   | ✅ 원문 확인(쪽 바로잡음) | **Verified, page corrected.** It is on another page → the page number is corrected |
   | ⚠️ 숫자·날짜가 근거와 다름 | **Number or date mismatch.** The evidence is in the source, but a number in the item (age, years in business, date, …) is not in the evidence |
   | ⚠️ 원문과 일부 다름 | **Partly differs from source.** It is not there as quoted; only a similar span is (rapidfuzz score of 90 or higher) |
   | ❌ 원문에 없음 | **Not in source.** It was not found in the source (the evidence may be made up) |
   | ❓ 근거가 짧아 판단 못 함 | **Evidence too short to judge.** The evidence has fewer than 5 letters and digits, so it could match by chance |

   Tables need a few rules of their own, because a model quotes them line by line:

   - **A quote in pieces.** A model may build its quote from lines that are apart in the source, typically the name of a step and its date from different cells (`1차 서류심사` / `2026.12.16.(수) 14시`). If every piece is in the source word for word, one after another on one page, the quote counts as found and is shown as `1차 서류심사 … 2026.12.16.(수) 14시`. A piece of fewer than 5 letters and digits must consist of whole source lines. The pieces are the lines of the quote, or its parts around a `…`; pieces that the model joined with a space are not recognized (the reason is given below).
   - **A quote cut at a line break.** Before the numbers are compared, the lines that follow the quote are added to it as long as the item repeats them: the rest of a wrapped cell (`납세증명서 각` / `1 부`) or the note column of the same row (`직전 3개년(24/25/26년)`). In a schedule, only a line that is nothing but a time of day (`13:00~17:00 예정`) is joined with the date on the line before it. A date is never taken from a neighboring line, because it may belong to another step.
   - **A short date cell.** A very short quote such as `1/22(금)` is accepted only if it is in the source exactly as written, punctuation included.

   These rules come from running three real notices twice. The checker of the time raised 7 warnings in each run, 14 in all, and none of them pointed at a wrong date or number. With the rules, 1 of the 14 remains (an item that merges a sentence with its footnote but quotes only the sentence), and the mistakes planted in the mock response are still caught.

   A third run of the same notices, with the rules in place, raised 3 warnings on 87 items, again all on items that were right: two quotes in pieces that the model had joined with a space instead of a line break, and one quote of four characters (`매월 1일`). These are left as they are. To recognize pieces joined by a space, the quote would have to be cut wherever the source stops matching, and a quote that leaves out words in the middle of a sentence would then pass as well (`사업자등록을 하지 아니한 예비창업자` quoted as `사업자등록을 한 예비창업자`). A warning on a correct item costs one look at the notice; a ✅ on a quote like that would defeat the purpose of the check.

4. **Export** (`checklist/export.py`): on-screen checklist, Markdown, Excel, calendar (.ics). The calendar only gets the schedule items that have a date, and items with `마감` (deadline) in the name get a reminder one day before.

## Measured results

Measured on six real notices:

- **The draft is fast, and it got the dates, numbers, and documents right.** The tool wrote each checklist in 4 to 10 seconds, and none of its 110 rows had a wrong date, time, number, or document.
- **It did not save time.** Making the list by hand took 5.0 minutes per notice on average. Running the tool and then checking every row against the notice took 8.0 minutes, and the tool side was the slower one for every notice.
- **Its result still has to be checked.** 6 of the 110 rows said something the notice does not say: 5 carried a wrong label, such as `가점` (extra points) on documents that the notice lists only as `해당시` (if applicable), and 1 attached a note to a different document. The tool also left out 14 of the 103 pieces in the hand-made lists.

| Notice | Pages | Manual (min) | Run (min) | Review (min) | Tool total (min) | Saved | Items | Missed | Wrong |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| m1.pdf | 6 | 15.1 | 0.1 | 15.8 | 15.9 | -6% | 35 | 0 | 4 |
| m2.pdf | 6 | 5.1 | 0.1 | 8.8 | 8.9 | -75% | 26 | 0 | 0 |
| m3.pdf | 5 | 3.0 | 0.1 | 8.6 | 8.7 | -190% | 22 | 2 | 2 |
| m4.pdf | 4 | 2.1 | 0.1 | 3.3 | 3.4 | -61% | 6 | 0 | 0 |
| m5.pdf | 12 | 3.4 | 0.2 | 7.0 | 7.2 | -111% | 17 | 2 | 3 |
| m6.pdf | 3 | 1.4 | 0.1 | 3.6 | 3.7 | -163% | 4 | 2 | 0 |
| **Average (n=6)** | | **5.0** | 0.1 | 7.9 | **8.0** | **-59%** | 110 | 6 | 9 |

- By hand first (n=3): manual 7.2 min → tool 10.6 min
- Tool first (n=3): manual 2.9 min → tool 5.3 min

This is the output of `python measure/summarize.py` for the records of 2026-12-02 (`measure/timing.csv` and `measure/runs.csv`): one person, one run per notice. `Saved` is 1 − tool total ÷ manual, so a negative value means that the tool side took longer. `Missed` and `Wrong` are the counts noted during the review; the recount further down replaces them.

### What was compared

- **The notices are short.** They have 3 to 12 pages and 1,186 to 6,397 characters. In m5 only 4 of the 12 pages are the notice and the rest are forms; in m4, 2 of 4.
- **They were chosen by rule, not by reading them.** They are the first six notices in K-Startup's list of open notices (115 on 2026-12-01, in the default order) that met rules fixed beforehand: a notice PDF with a text layer and 3 to 30 pages, one notice per agency, at most two per support field, and no agency whose notices had been used while building the tool. Their K-Startup notice numbers are 179920, 179921, 179860, 177275, 176497, and 176442. Only 6 of the 43 notices opened on the way had such a PDF; 21 had no PDF at all.
- **By hand** means that the passages with the four kinds of information were copied out of the PDF into a text file while a stopwatch ran; little was retyped. In five of the six lists, 71 to 100% of the characters lie in stretches of 15 or more characters that are identical to the notice. In the first one, where most of the content comes from table cells that were copied one at a time, it is 29% (72% for stretches of 8 or more). That first list took 15.1 minutes and the other five 1.4 to 5.1. It was the first try, and it is the least clean of the six: its lines for conditions that did not apply to me were added after the tool's result had been seen, and the time for adding them is part of the 15.1 minutes.
- **With the tool** means one run of `python cli.py` and then a timed review, in which every row of `checklist.md` was looked up in the PDF by searching for its quote, whether it was ✅ or not. Rows that differed from the notice were noted, not corrected. What the tool had left out was looked for afterwards, untimed, with the hand-made list.
- **Model.** `gemini-3.8-flash` answered `503 UNAVAILABLE` on all six runs, so every result comes from the second model, `gemini-3.5-flash-lite`. The run time (4.4 to 9.7 s) includes the 1.9 to 6.1 s that the failed first call took. One run of m6 failed on all three models and was repeated; failed runs are not logged.
- **Order.** m1, m3, and m5 were done by hand first and m2, m4, and m6 with the tool first, which was fixed before the notices were known. The second pass over a notice is the faster one, and the tool side was still slower in both orders. The two groups are not alike, though: the by-hand-first notices have 23 pages in all and the tool-first ones 13.

### What the checklists were like

After the measurement, all 110 rows were compared with the notices once more, and the hand-made lists were gone through piece by piece. A piece is one bullet, table row, or note of the notice.

| Notice | Rows | ⚠️ | Not what the notice says | Pieces in the hand-made list | …not in the tool's result | Tool rows not in the hand-made list |
|---|---:|---:|---:|---:|---:|---:|
| m1 | 35 | 6 | 2 | 35 | 2 | 2 |
| m2 | 26 | 0 | 0 | 14 | 0 | 0 |
| m3 | 22 | 2 | 0 | 18 | 3 | 1 |
| m4 | 6 | 0 | 0 | 6 | 0 | 0 |
| m5 | 17 | 0 | 3 | 23 | 7 | 1 |
| m6 | 4 | 0 | 1 | 7 | 2 | 0 |
| **Total** | 110 | 8 | 6 | 103 | 14 | 4 |

- **No row had a wrong date, time, number, or document.**
- **Six rows said something the notice does not say, and four of them were ✅.** Five carried a wrong label. Three documents that the notice lists as `해당시` (if applicable) came out as `(가점: …)`, documents for extra points, although the word `가점` is nowhere in that notice; the instructions to the LLM ask for this label on documents for extra points. A 20% score penalty was filed under exclusions as an `예외:` (exception), and an example of an excluded case was introduced with `예외:` as well. In the sixth row the model had moved a note on which ID cards are accepted from the table row below, where the notice prints it, to the ID copy, where it seems to belong. The review caught four of the six.
- **Seven of the eight warnings were false alarms.** The number in the item is right and is in the notice, but not in the quote: it stands on the next line (5 rows) or in the heading of the table group (1 row), or the notice only says `공고일` (the day of the notice) where the item gives the date (1 row). The eighth warning was on the row with the moved note.
- **The tool left out 14 of the 103 pieces in the hand-made lists:** 7 notes and footnotes, 5 periods or steps without a single date (a program period, `상시`, `매월 첫째 주 예정`), and 2 lines about preferred fields.
- **The hand-made lists lacked 4 rows that the tool had:** a headcount rule for one kind of room, the 20% penalty, a condition for companies with joint representatives, and a line from an application form at the back of the PDF. They also lacked the closing time of one deadline (23:50).
- **`Missed` and `Wrong` in the first table are not these counts.** `Wrong` (9) is 4 rows with a wrong label (the 3 `가점` rows and the penalty) and 5 rows where only the warning was wrong. `Missed` (6) is 2 pieces that the tool lacked, 1 that it has under another name, and 3 rows noted the other way round (tool rows that the hand-made list lacked or had under another heading).

### Why no time was saved

This part is a reading of the numbers, not a measurement.

- **A copied passage needs no checking; a rewritten row does.** On a short notice the passages are found within minutes, and what is copied is the notice itself. Each row that a model has written has to be compared with it.
- **The review grew with the number of rows, and the tool writes many.** The six bullets of m2's document list became 17 rows. The review took 47.1 minutes for 110 rows, about 26 seconds a row (20 to 54).
- **The review did by hand what the source check had already done.** Searching the PDF for a quote is what ✅ stands for. It was done all the same, so that one pass would also catch what ✅ cannot see and count the tool's mistakes. How long a review takes that relies on ✅ for the quote and only compares each item with its quote was not measured.
- **✅ cannot replace reading the row.** Four of the five wrong labels were on ✅ rows.

What the tool added was not a shorter total time. It was a draft within seconds, a second reading (the 4 rows and the closing time above), and a fixed form: one row per condition, document, or date, an Excel file, and a calendar with reminders.

### How to measure

1. Download about six PDF notices from K-Startup (k-startup.go.kr) or Bizinfo (bizinfo.go.kr) and put them in `samples/real/` (this folder is not uploaded to GitHub). A mix of page counts is best.
2. To reduce the order effect, do half of them **by hand first** and half **with the tool first**. The second pass over the same notice is faster because it has already been read.
3. **By hand**: time with a stopwatch how long it takes to read the notice and write down the eligibility conditions, exclusions, documents, and schedule.
4. **With the tool**: run `python cli.py samples/real/notice.pdf`, and the run time is logged to `measure/runs.csv` automatically. Then time how long it takes to check the result against the notice and fix it (the review time).
5. Taking the hand-made checklist as the reference, count the items the tool missed and the items it got wrong.
6. Add one line per notice to `measure/timing.csv` (the columns are described at the top of `measure/summarize.py`) and run `python measure/summarize.py`.

The time on the tool side is **run time + review time**. The comparison is never against using the AI result as it is, without a review.

## How to run (macOS)

Python 3.11 or later is required. In a terminal, go to the folder you cloned or unzipped (`grant-notice-checklist`), then create a virtual environment and install the packages:

```bash
cd grant-notice-checklist
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**API key**: create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey) (the free tier is enough).
The models your key can use and their daily quotas are shown on the [Rate limit](https://aistudio.google.com/rate-limit) page of AI Studio.

```bash
export GEMINI_API_KEY="your_api_key"
```

To choose the model(s), which is optional, set `GEMINI_MODEL`. List several separated by commas and they are tried in order:

```bash
export GEMINI_MODEL="gemini-3.5-flash-lite"
```

If no model is chosen, `gemini-3.8-flash` → `gemini-3.5-flash-lite` → `gemini-3.1-flash-lite` are tried in that order, and the name of the model that actually answered is recorded in the result.

**Command line**

The first line runs the fictional demo notice. The second is an example for notices of your own; several can be given at once.

```bash
python cli.py samples/sample_notice.pdf
python cli.py samples/real/notice1.pdf samples/real/notice2.pdf
```

The results are saved in `results/<file name>/` (checklist.md, checklist.xlsx, schedule.ics, result.json).

To see the flow without an API key, run it with the mock response. It contains three deliberately wrong items (an altered quote, a made-up quote, a wrongly copied date) and one item with a wrong page number, so you can see what the source check catches.

```bash
python cli.py samples/sample_notice.pdf --mock tests/fixtures/sample_mock_response.json
```

**Web app**

Copy the example settings file, then open `.streamlit/secrets.toml`, put in your API key, and save it:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Then start the app:

```bash
streamlit run app.py
```

If the `GEMINI_API_KEY` environment variable is already set, secrets.toml is not needed.

The app keeps each result for a day: the same PDF under the same name is not sent to the API again in that time, so pressing the sample button twice calls the API once.

**API server**

```bash
uvicorn api:app
```

`api:app` means the object named `app` in `api.py`. The server then answers at http://127.0.0.1:8000:

| Request | What it does |
|---|---|
| `POST /runs` | Upload a notice PDF (form field `file`). The pipeline runs on it; the result is saved and returned as JSON |
| `GET /runs` | The saved runs, newest first, without their rows (`limit` 1 to 100, `offset`) |
| `GET /runs/{id}` | One saved run with its rows |
| `GET /health` | `{"status": "ok"}`, to check that the server is up |

http://127.0.0.1:8000/docs is a page that FastAPI builds from the code, where each request can be tried in the browser. Or, from a second terminal while the server runs:

```bash
curl -F "file=@samples/sample_notice.pdf" http://127.0.0.1:8000/runs
curl http://127.0.0.1:8000/runs
curl http://127.0.0.1:8000/runs/1
```

The JSON of a run has every field of `result.json`, plus its ids (`id`, `notice_id`, `sha256`) and its counts (`items`, `verified`, `needs_review`). An error comes back as `{"detail": "..."}` with a status code: 400 (the file cannot be read as a PDF with text), 413 (over 20 MB), 404 (no such run), 500 (the server has no API key), 502 (no model gave a usable answer). A malformed request (no file, a `limit` out of range) is answered by FastAPI itself with 422.

The server reads `GEMINI_API_KEY` and `GEMINI_MODEL` like the command line. To try it without a key, start it with the mock response: `CHECKLIST_MOCK=tests/fixtures/sample_mock_response.json uvicorn api:app`. It has no login and no limit on the number of requests, and every upload is a call to the Gemini API, so it is meant to run on your own machine.

**Database**

The API server saves every run in an SQLite file, `data/checklist.db` (listed in `.gitignore`; set `CHECKLIST_DB` to use another path). `checklist/store.py` creates three tables and reads and writes them in plain SQL:

| Table | One row per | Note |
|---|---|---|
| `notices` | PDF file | A file is told apart by its SHA-256 hash, so the same file under another name is the same notice |
| `runs` | run of the pipeline on a notice | A notice can have many runs, and each one is kept |
| `items` | checklist row of a run | Kept in the order of the checklist |

The counts in the JSON are not stored; they are counted from `items` in SQL. A run and its rows are saved in one transaction, so a failed save leaves nothing behind. The file can also be queried directly, for example for the share of rows that passed the source check, per model:

```bash
sqlite3 -header -column data/checklist.db "
  SELECT runs.model, COUNT(DISTINCT runs.id) AS runs, COUNT(items.id) AS items,
         ROUND(100.0 * SUM(items.verified) / COUNT(items.id), 1) AS verified_pct
  FROM runs JOIN items ON items.run_id = runs.id
  GROUP BY runs.model;"
```

**Docker**

The API server also runs in a container. The image holds Python 3.13, the packages in `requirements.txt`, `api.py`, and `checklist/`. The API key is handed in when the container starts and is never part of the image.

```bash
docker build -t grant-notice-checklist .
docker run --rm -p 127.0.0.1:8000:8000 -e GEMINI_API_KEY grant-notice-checklist
```

`-e GEMINI_API_KEY` without a value passes on the key that is set in your terminal, and `127.0.0.1` makes the server reachable from your own machine only. To try it without a key, start it with the mock response, which is in the image:

```bash
docker run --rm -p 127.0.0.1:8000:8000 -e CHECKLIST_MOCK=tests/fixtures/sample_mock_response.json grant-notice-checklist
```

The runs are saved inside the container, so they are gone once it is removed (`--rm` removes it when it stops).

**Troubleshooting**: when a run fails, one error line is shown for each model, with the seconds that model took to fail. When a later model answers instead, the same lines are shown as the skipped models (`건너뛴 모델`).

- `503 UNAVAILABLE`: the model is temporarily overloaded on Google's side. The tool moves on to the next model; try again later if you want the first model. If the seconds in that line are large, most of the run went into waiting for this answer: put a model that answers first in `GEMINI_MODEL`.
- `429 RESOURCE_EXHAUSTED`: the free quota of that model is used up. Try again a little later, or choose another model with `GEMINI_MODEL`.
- `404 NOT_FOUND`: the model name does not exist or has changed. Check the available model names in AI Studio and put one in `GEMINI_MODEL`.
- `400 … API key not valid`: check the API key again.
- `응답이 체크리스트 형식에 맞지 않음` (the response does not match the checklist format): the response may have been cut off because the notice is long. Try another model.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests do not call the Gemini API. With the fictional notice PDF and the mock response, they check the text repairs, the source check (verified, page corrected, partly different, not in source, number mismatch, quotes in pieces, quotes cut at a line break), the exports (Markdown, Excel, calendar), the model fallback, the web app, the API server and its database, and the measurement summary.
`tests/fixtures/sample_ideal_response.json` is the answer key for the sample notice (20 items); a run on the sample can be compared against it.

On GitHub, every push and pull request runs these tests on Python 3.11 and 3.13, then builds the Docker image, starts it with the mock response, and uploads the demo notice to it (`.github/workflows/ci.yml`).

## Limitations

- `✅ 원문 확인` (verified in source) means that **the evidence quote is in the source**. It does not guarantee that the summary in the item is right. Numbers and dates are checked separately, but the rest of the meaning has to be checked by a person. In a schedule table the quote is often just the date cell, or the step name and the date as two pieces, so ✅ then says that the date is in the notice, not that it belongs to that step. In the measurement, four ✅ rows carried a wrong label, one that the notice does not back (`가점` on three documents, `예외:` on an example of an excluded case); their quotes were the name of the document and the sentence itself.
- `제출 시점` (when to submit) and `제출 대상` (who must submit) are the model's reading of the notice and are not checked against the source. In three of four runs on one real notice, a document that everyone must submit came out as `해당자` (only those it applies to), and nothing flagged it. In the text of that table the document stands right above the label of the next group of documents, and it is listed once more as proof for extra points. Three lines added to the instructions for these two cases did not change the answer in the next run and were taken out again. These two columns have to be checked by a person.
- Items that are in the notice but that the model did not extract (omissions) cannot be caught by the source check. That is why the measurement counts omissions separately. What gets left out can differ from run to run and from model to model. On the three real notices, the usual omissions were conditions in footnotes, documents for extra points, and steps without a fixed date. After the instructions to the LLM were extended to ask for these, the next two runs extracted 11 and 12 of the 16 items missed at first, but not the same ones: a second deadline at midnight was found in one run and missing in the other, and the steps without a fixed date the other way round. In the measurement, the tool's results lacked 14 of the 103 pieces in the hand-made lists, again mostly notes and steps without a single date.
- Only four kinds of information are extracted: eligibility, exclusions, documents, and schedule. Anything else in the notice, such as how to submit the application, is not in the checklist.
- Scanned (image) PDFs cannot be read. A notice in HWP format has to be saved as a PDF in the Hangul word processor before it is uploaded. Of the 43 open notices looked at on K-Startup when the notices for the measurement were chosen, 13 had the notice only as an HWP or HWPX file.
- In PDFs with complex tables or several columns, the text order can get mixed up, so items may be missed or more of them may come out as `⚠️ 원문과 일부 다름` (partly differs from source).
- The text of the uploaded PDF is sent to the Gemini API. On the free tier, the input may be used to improve Google products, so only publicly available notices should be uploaded.

## Folder layout

```
app.py                web app (Streamlit)
api.py                API server (FastAPI)
cli.py                command line + run-time log
checklist/
  pdf_text.py         PDF → text per page
  schema.py           LLM output format (Pydantic)
  extract.py          Gemini call, model fallback
  verify.py           source check
  export.py           Markdown · Excel · calendar
  pipeline.py         the run function that chains the steps above
  store.py            SQLite database: saves runs and reads them back
docs/                 the screenshot at the top of this README
measure/              time-saving records (timing.csv, runs.csv) and the summary script
samples/              fictional demo notice and the script that generates it
tests/                tests (run without the Gemini API)
Dockerfile            container image of the API server
.github/workflows/    CI on GitHub Actions: the tests and the Docker image
```

## How it was built

An AI coding tool (Claude) was used for the design and the implementation. In the measurement it also applied the selection rules to K-Startup's list and did the recount of the results. The hand-made lists, the timed reviews, and the counts in the first table are mine.
