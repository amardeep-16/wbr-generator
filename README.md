# Automated Weekly Business Review (WBR) Generator

## 1. Project Overview

E-commerce teams spend hours every Monday morning copying numbers from dashboards into slide decks. This tool eliminates that manual work: given a date, it queries ~1 million raw transactions, computes weekly KPIs, detects statistical anomalies, and — using GPT-4o-mini — writes a 250-word analyst-quality narrative. The final output is a self-contained, one-page A4 PDF that can be shared directly with stakeholders.

**Business problem solved:** Reduce the time from "data is ready" to "shareable business review" from 2–4 hours to under 60 seconds, while adding an anomaly-detection layer that human analysts frequently miss on weekly review cadences.

---

## 2. Sample Output

```
[ Screenshot of the generated PDF will go here ]
```

The PDF contains:
- A KPI table (Revenue, Orders, AOV, Unique Customers) with WoW and YoY % changes, colour-coded green/red
- A 12-week revenue trend line chart
- A top-5 countries horizontal bar chart
- A daily revenue chart with anomaly markers
- A 250-word AI-generated executive narrative

---

## 3. Architecture

```
online_retail_II.csv
        │
        ▼
┌──────────────────┐
│  load_data.py    │  read_csv_auto → clean → DuckDB in-memory table
└────────┬─────────┘
         │  duckdb.Connection
         ▼
┌──────────────────┐     ┌─────────────────────┐
│  metrics.py      │────▶│  anomalies.py        │
│  SQL KPI queries │     │  rolling z-score     │
└────────┬─────────┘     └──────────┬───────────┘
         │ metrics dict             │ anomalies list
         └──────────┬───────────────┘
                    │
        ┌───────────▼──────────┐
        │   charts.py          │  matplotlib → PNG × 3
        └───────────┬──────────┘
                    │
        ┌───────────▼──────────┐
        │   narrative.py       │  OpenAI gpt-4o-mini → 250-word prose
        └───────────┬──────────┘
                    │
        ┌───────────▼──────────┐
        │   validator.py       │  regex number extraction + data cross-check
        └───────────┬──────────┘
                    │ (regenerate once if invalid)
        ┌───────────▼──────────┐
        │   report.py          │  reportlab → one-page A4 PDF
        └───────────┬──────────┘
                    │
              output/wbr_YYYY-Www.pdf
```

---

## 4. Setup

### Prerequisites
- Python 3.10+
- An OpenAI API key (GPT-4o-mini access)

### Steps

```bash
# 1. Clone the repo
git clone <your-repo-url>
cd wbr-generator

# 2. Create and activate a virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure your OpenAI API key
cp .env.example .env
# Edit .env and replace "your_key_here" with your actual key

# 5. Download the dataset
#    Go to: https://www.kaggle.com/datasets/mashlyn/online-retail-ii-uci
#    Download "online_retail_II.csv" and place it at:
#       wbr-generator/data/online_retail_II.csv
```

---

## 5. Usage

```bash
python generate_wbr.py --week-ending 2011-11-13
```

The tool validates that the date is a Sunday (WBR weeks run Mon–Sun). Output is written to:

```
output/wbr_2011-W45.pdf
```

You can process any Sunday that falls within the dataset's date range (2009–2011).

---

## 6. How the AI Piece Works

### Prompt Engineering

The system prompt (`prompts/narrative_prompt.txt`) is a role-and-rules template that:
1. Assigns the model the persona of a "senior business analyst"
2. Specifies the four required structural elements (headline, drivers, anomalies, recommendation)
3. Hard-prohibits inventing numbers and filler language
4. Instructs the model to acknowledge missing data rather than guess

The user message is a JSON dump of the full metrics + anomalies dict, which grounds the model in structured numbers rather than free text.

### Validation Layer (`src/validator.py`)

After generation, a regex extracts every numeric token from the narrative (including currency-prefixed and percentage-suffixed forms). Each token is normalised to a float and checked against every numeric value in the source data, with a 5% rounding tolerance.

If any number fails verification, the pipeline:
1. Sends a corrective follow-up message listing the unverified tokens and asks the model to rewrite using only data-sourced numbers
2. Validates the corrected narrative once more
3. If it still fails, logs a warning and proceeds (graceful degradation)

This two-round correction loop catches the most common hallucination pattern — the model interpolating or extrapolating a number that is close-but-wrong.

---

## 7. Limitations

| Limitation | Mitigation |
|---|---|
| **LLM can hallucinate causes.** The model may offer plausible-sounding but incorrect explanations for metric changes. | The prompt feeds only structured numbers, not raw text. The validator enforces that every cited figure exists in the data. The narrative explicitly labels anomaly explanations as "hypotheses." |
| **Anomaly detection is simple (z-score).** A two-standard-deviation threshold on a rolling 8-week window does not account for trend or seasonality. Real systems would use STL decomposition (statsmodels) or Meta's Prophet. | Clearly surfaced in the PDF as "statistical anomalies" rather than "root causes." |
| **Single-tenant, single-dataset.** The tool is hard-coded to the Online Retail II schema. A different CSV requires code changes. | — |
| **No caching of LLM calls.** Running the tool twice for the same week makes two API calls. | — |

---

## 8. What I'd Do at Scale

| Concern | Solution |
|---|---|
| **Data volume** | Swap DuckDB for BigQuery or Snowflake; use partitioned tables on `InvoiceDate`. The SQL in `metrics.py` is already database-agnostic SQL-92. |
| **Scheduling** | Schedule via Airflow (weekly DAG triggered Sunday 23:59) or GitHub Actions cron (`0 23 * * 0`). The script is already CLI-first and returns a non-zero exit code on failure. |
| **Narrative quality assurance** | Add an LLM-as-judge evaluation step: a second GPT-4o call that scores the narrative on factual accuracy (1–5), conciseness, and actionability, and logs results to a metrics store. |
| **Human feedback loop** | Add a thumbs-up/thumbs-down reaction to the Slack message that delivers the PDF. Store feedback in a database keyed on (week, prompt_version). Use negative feedback examples to improve the prompt via few-shot examples or fine-tuning. |
| **Prompt versioning** | Store `narrative_prompt.txt` in a prompt registry (e.g., LangSmith or a simple Git-tracked YAML) so prompt changes are auditable and rollbacks are possible. |

---

## 9. Tech Stack

| Library | Version | Purpose |
|---|---|---|
| pandas | ≥2.1 | Data manipulation helpers |
| numpy | ≥1.26 | Statistical computations (z-score) |
| duckdb | ≥0.10 | In-process SQL engine — runs queries directly on the CSV |
| matplotlib | ≥3.8 | Chart generation (PNG) |
| openai | ≥1.30 | GPT-4o-mini API client |
| reportlab | ≥4.1 | PDF generation |
| python-dotenv | ≥1.0 | `.env` file loading for API key |
