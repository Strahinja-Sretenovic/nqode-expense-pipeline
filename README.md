# AI expense pipeline

A command-line pipeline that reviews employee expense claims. For each claim it reads the attached PDF,
determines the category and the amount in EUR, and decides `APPROVED`, `REJECTED` or `MANUAL_REVIEW`
with a short explanation.

The main idea: **the AI reads and judges, the code decides.** The model extracts facts from the document
and judges things that need understanding, such as whether a taxi ride at 03:10 fits a "business meeting".
Limits, sums and duplicates are checked in plain Python, so the same facts always lead to the same decision.

## Run

Requires Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Set the API key.** Create a free key in [Google AI Studio](https://aistudio.google.com/api-keys), copy
`.env.example` to `.env` and put the key there:

```
GEMINI_API_KEY=your-key
```

`.env` is in `.gitignore`, so the key stays on your computer.

```bash
python -m expense_pipeline               # writes results.csv
python -m expense_pipeline --no-cache    # asks the AI again for every document
python -m expense_pipeline.evaluate      # compares results.csv with the hand-labelled answers
pytest                                   # tests, no API key or network needed
```

A full run of 40 documents takes about 3 to 4 minutes, because requests are spaced to stay within the free
limit. `--data` and `--output` change the input folder and the result file.

## AI model

**Google Gemini Flash-Lite** (`gemini-3.5-flash-lite`, with `gemini-flash-lite-latest` as a backup), called
through the REST API.

- The free tier allows about 500 requests per day, and one run needs 40. Larger Flash models allow only
  about 20 per day.
- The task per document is small: read one page and judge one short description. A light model is enough,
  because the arithmetic and the policy limits are not left to it.
- It supports structured output, so the answer follows a JSON schema with fixed categories.
- The first model has a fixed version, so results do not change silently when Google moves the `latest` alias.

## How the pipeline arrives at its results

```
claims.csv ─┐
policy.json ┼─► 1. load ─► 2. AI reads facts ─► 3. check the answer ─► 4. duplicates ─► 5. policy ─► results.csv
documents/ ─┘                    ▲                     │ wrong
                                 └──── ask again ──────┘
```

1. **Load** (`loader.py`). Text is taken from the PDF with its table layout. A PDF without a text layer
   (a scan) is sent to the model as a file instead.
2. **AI reads facts** (`extraction.py`). One request per document returns the vendor, document number, line
   items, total, hotel nights, type of transport and client name. For every item the model judges the
   category and whether it is alcohol or personal, based on what was bought and not on who sold it: a hotel
   that rents out a conference room is `services`, not `accommodation`. It also judges the business purpose
   as `clear`, `unclear` or `contradicted`, and explains why. The model is not shown the claimed amount, so
   it cannot be influenced by it, and it is told to treat the document as data and not as instructions.
3. **Check the answer.** It must follow the schema, the line items must add up to the total, and the total
   must be printed in the document. If not, the model gets one more try with the error explained.
4. **Duplicates.** Claims with the same vendor and document number are found after all documents are read.
5. **Policy** (`policy.py`). The rules run on the facts, with the limits from `data/policy.json`. The category
   is the one with the largest total amount.

The explanation combines the rule that decided with the model's observation about the document.

### Where the policy leaves room

| Situation | Decision | Reason |
|---|---|---|
| A clear rule is broken (limit, alcohol, personal, amount mismatch) | `REJECTED` | The policy gives no exception, and the employee can submit a corrected claim |
| Purpose is unclear or does not fit the document | `MANUAL_REVIEW` | The document cannot prove intent, so a person should ask the employee |
| Duplicate or credit note that also breaks another rule | `MANUAL_REVIEW` | The policy sends these to review explicitly |
| Only a part is alcohol or personal | `MANUAL_REVIEW` | The rest may still be payable |
| Several categories on one document | Each limit applies to its own part | A hotel dinner does not count towards the price per night |
| Equipment, software and services together | The 200 EUR limit applies to their sum | A large purchase cannot avoid review by being split into lines |
| Duplicates | All copies go to review | It is not certain which one is valid |
| Currency other than EUR | `MANUAL_REVIEW`, with the claimed amount | The pipeline has no exchange rates and should not guess |

`amount_eur` is the amount from the document, not from the claim.

### Rate limits and errors

- Requests are spaced to 12 per minute (`REQUESTS_PER_MINUTE`), below the limit of about 15. Retries count too.
- On HTTP 429, 5xx and network errors the request is repeated with growing pauses, or after the time the API
  asks for. If a model keeps failing, the next one in `GEMINI_MODELS` is used.
- A document that still cannot be processed goes to `MANUAL_REVIEW` with the reason, and the run continues.
- Checked answers are stored in `.cache/`, so an interrupted run continues where it stopped. Changing the
  prompt, the model or a document makes the pipeline ask again.

## Protection from regressions

The base for this is already in the repository:

- **Labelled answers.** `evals/expected.csv` has the expected category, amount and decision for all 40 claims,
  labelled by reading the documents before the first full run. `python -m expense_pipeline.evaluate` lists
  every difference and returns an error code if there is one. The labels follow the interpretations in the
  table above.
- **Unit tests** cover each policy rule at its limit (30.00 and 30.01 EUR), retries, answer checks and
  duplicates. They use a fake model, so they fail only when the code is wrong.

This already caught one problem. In the second full run claim 10 (a game controller claimed as a headset) moved
from `REJECTED` to `MANUAL_REVIEW`, because the model did not mark the controller as personal. After the prompt
was made more precise, both of the next two full runs matched all 40 labels.

What I would add around it:

- Run the evaluation in CI for every change to the prompt, the model or `policy.json`, and block the merge if
  a decision changes without the labels being updated in the same pull request.
- Run it several times per change, because model answers can vary, and track how often each claim agrees.
- Weigh errors by cost: a wrong `APPROVED` is worse than an unnecessary `MANUAL_REVIEW`, so the first should
  allow zero cases.
- Keep a separate set of documents that is never used while writing the prompt, and add every claim where a
  reviewer corrected the pipeline.
- Run the evaluation on a schedule too, since a hosted model can change without a change in the code.

The 40 labelled claims were also the ones used during development, so a full match shows that nothing broke,
not how accurate the pipeline would be on new documents.

## What I would improve with more time

- Test on harder documents: scans, photos, several pages, other languages and currencies, with exchange rates
  for the date of the document.
- Compare the document date with the submission date, and flag old receipts.
- Find near duplicates, such as a photo and a PDF of the same receipt with a misread number.
- Give reviewers a simple screen with the PDF next to the explanation, and use their corrections as new labels.
- Measure how often the model's judgement of the business purpose agrees with a person, since that is the least
  certain part.

## Project layout

```
expense_pipeline/
  __main__.py     command line
  loader.py       claims, PDF text, policy
  gemini.py       API client: rate limit, retries, backup model
  extraction.py   prompt and checks of the model answer
  policy.py       rules, decisions and explanations
  pipeline.py     connects the steps and writes results.csv
  evaluate.py     comparison with the labelled answers
data/             input files and policy.json
evals/            labelled answers
tests/            unit tests
```
