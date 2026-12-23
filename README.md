# Document Data Extractor

An AI agent that takes a messy invoice, receipt or purchase order (PDF, photo or text) and produces clean JSON, together with a report on whether the numbers, dates and IDs make sense.

Built for the Rooman 24-Hour AI Agent Challenge.

![The app showing an invoice whose total is wrong](docs/screenshot.png)

## Run it

You need Python 3.11. No other software is required; OCR installs with the Python packages.

```bash
git clone https://github.com/BhavyaRooman/document-data-extractor.git
cd document-data-extractor
python -m venv .venv
```

Activate the environment:

```bash
.venv\Scripts\activate           # Windows
source .venv/bin/activate        # macOS / Linux
```

Install and start:

```bash
pip install -r requirements.txt
python server.py
```

Open **http://localhost:8000** and click a sample document. To use another port, set the `PORT` environment variable.

### Add the AI model (recommended)

The app runs without a key by using its offline rules. To use Gemini:

1. Get a key at https://aistudio.google.com/apikey.
2. Copy `.env.example` to `.env`.
3. Set `GEMINI_API_KEY` in `.env` and restart the server.

With Gemini, documents are sent to Google. Read its data terms before using real business documents.

### Command line

```bash
python -m docextract samples -o outputs             # a whole folder
python -m docextract my_invoice.pdf                 # print one result
python -m docextract samples -o outputs --engine offline
```

### Tests and accuracy

```bash
python -m pytest
python scripts/evaluate.py --engine offline
```

## How it works

```
file -> Read -> Extract -> Validate -> (failed?) Repair once -> JSON + report
```

| Step | What happens | Code |
|---|---|---|
| Read | Takes the PDF text layer. Photos and scanned PDFs go through local OCR | `docextract/loader.py` |
| Extract | Gemini reads the original file and must answer in a fixed JSON schema. Without a key, layout rules do this | `docextract/gemini.py`, `docextract/offline.py` |
| Validate | Ordinary code runs the sanity checks. No AI is involved | `docextract/validate.py` |
| Repair | Gemini only: failed checks are sent back and the model looks again. The new answer is kept only if it fails fewer checks | `docextract/agent.py` |

In the web app every field can be edited, and the checks run again after each edit.

## Samples and outputs

`samples/` has nine fictional documents: a ruled GST invoice, a US studio invoice, a European text invoice, two receipt photos, a purchase order, an order written as an email, an invoice with deliberate errors, and a scanned PDF. The correct answers are in `samples/expected/`.

`outputs/` has the JSON for each one. **These files were produced by the offline engine**, so you can reproduce them without a key.

Offline engine accuracy on these samples: **205 of 223 fields (91.9%)**. Of the 18 misses, 14 are in the email, which has no layout for rules to follow. The rules were developed on these same samples, so expect lower accuracy on new layouts.

Gemini accuracy has not been measured yet. Run `python scripts/evaluate.py --engine gemini` with a key to get it.

## Validation and known failure cases

See [docs/VALIDATION.md](docs/VALIDATION.md).

## Design choices and tradeoffs

- **The model reads; code judges.** Language models are good at reading layouts and unreliable at arithmetic, so the model never decides whether a total is right.
- **Report errors, do not fix them.** If an invoice is wrong, the printed values are kept and flagged. A silently corrected total would hide the problem from the person paying it.
- **Gemini 3.8 Flash.** It accepts images and PDFs directly, supports schema-constrained output and has a free tier. Sending the original file keeps layout that OCR would lose.
- **An offline fallback.** Reviewers can run everything without a key, and an API outage does not stop the app. The cost is a second extractor to maintain, which is weaker on unfamiliar layouts.
- **One repair attempt.** It gives the model a second look at a misread digit without open-ended cost.
- **No database.** Results are downloaded as JSON. This keeps setup short, but there is no history.

With more time I would test on real documents, record Gemini accuracy, show where on the page each value was found, and add batch upload to the web app.
