# MD&A Second Brain

Extract insights from Management Discussion & Analysis sections of financial documents and build a searchable knowledge base.

## Features

- Extract text from PDF financial documents (10-Ks, Annual Reports, DRHPs)
- Parse and structure insights using Claude API
- Store in SQLite database with full-text search
- Query by company, sector, theme, or category
- Track business models, competitive moats, risks, and opportunities

## Setup

1. Install dependencies:
```bash
# Virtual environment is already created in venv/
source venv/bin/activate
pip install -r requirements.txt
```

2. Set your Anthropic API key:
```bash
export ANTHROPIC_API_KEY='your-api-key-here'
```

## Usage

### Processing Documents

1. Drop PDF files into the `inbox/` directory

2. Run the extraction script:
```bash
python extract.py
```

The tool will:
- Extract text from each PDF
- Parse with Claude API to extract structured insights
- Store in SQLite database
- Save JSON extracts to `extracts/`
- Move processed PDFs to `processed/`

### Searching the Knowledge Base

**Search by company:**
```bash
python search.py --company "Reliance"
```

**Search by sector:**
```bash
python search.py --sector "logistics"
```

**Search by theme (full-text search):**
```bash
python search.py --theme "rural demand"
```

**Search by category:**
```bash
python search.py --category "risk"
```
Categories: strategy | competitive | risk | opportunity | market_trend | operational

**List all companies:**
```bash
python search.py --list
```

**List all themes:**
```bash
python search.py --themes
```

**Show full document details:**
```bash
python search.py --detail "Company Name"
```

## Data Structure

### Extracted Information

- **Metadata**: Company name, ticker, document type, period, sector
- **Business Summary**: Business model, segments, competitive moat
- **Insights**: Strategic observations with categories and source quotes
- **Data Points**: Key facts and figures with context
- **Management Tone**: Overall sentiment and notable framing
- **Themes**: Tags for cross-document querying

### Database Schema

- `documents`: Document metadata
- `business_summary`: Business model and positioning
- `insights`: Strategic insights (with FTS enabled)
- `data_points`: Key facts and figures
- `management_tone`: Management sentiment analysis
- `themes`: Thematic tags
- `document_themes`: Many-to-many relationship

## Files

```
second-brain/
├── inbox/              # Drop PDFs here
├── processed/          # Processed PDFs
├── extracts/           # JSON output per document
├── schema.yaml         # Extraction template
├── extract.py          # Main extraction script
├── search.py           # Search CLI
├── brain.db            # SQLite database
├── requirements.txt
└── README.md
```

## Example Workflow

```bash
# 1. Add your API key
export ANTHROPIC_API_KEY='sk-ant-...'

# 2. Drop a PDF in inbox/
cp ~/Downloads/company-10k.pdf inbox/

# 3. Process it
python extract.py

# 4. Search insights
python search.py --company "Company Name"
python search.py --theme "market expansion"
python search.py --category "risk"

# 5. View full details
python search.py --detail "Company Name"
```

## Notes

- First extraction initializes the database automatically
- PDFs are limited to ~50k characters for Claude API processing
- Full-text search is enabled on insights for efficient theme queries
- JSON extracts are saved for reference and backup
