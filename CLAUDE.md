# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

This is an MD&A (Management Discussion & Analysis) Second Brain application that extracts structured insights from financial documents (10-Ks, Annual Reports, DRHPs) using Claude API and stores them in a searchable SQLite database.

## Setup and Environment

**Virtual Environment:**
```bash
source venv/bin/activate
pip install -r requirements.txt
```

**API Key Required:**
```bash
export ANTHROPIC_API_KEY='your-api-key-here'
```

## Key Commands

**Process PDFs from inbox:**
```bash
python extract.py
```
This will extract text from PDFs, parse with Claude API, store in database, save JSON extracts, and move PDFs to processed/.

**Search the knowledge base:**
```bash
# By company name
python search.py --company "Reliance"

# By sector
python search.py --sector "logistics"

# Full-text theme search
python search.py --theme "rural demand"

# By category
python search.py --category "risk"
# Categories: strategy | competitive | risk | opportunity | market_trend | operational

# List all companies
python search.py --list

# List all themes
python search.py --themes

# Show full document details
python search.py --detail "Company Name"
```

**Generate PDF reports from JSON extracts:**
```bash
# Generate for all extracts
python generate_report.py

# Generate for specific file
python generate_report.py extracts/company.json
```

## Architecture

**Data Flow:**
1. PDFs dropped in `inbox/`
2. `extract.py` extracts text using PyMuPDF
3. Text sent to Claude API with schema.yaml template for structured extraction
4. Parsed JSON stored in `extracts/` directory
5. Data inserted into SQLite database with full-text search (FTS5) enabled on insights
6. PDF reports auto-generated from extracts
7. Processed PDFs moved to `processed/`

**Database Schema (brain.db):**
- `documents` - Core metadata (company, ticker, document type, period, sector)
- `business_summary` - Business model, segments, competitive moat
- `insights` - Strategic observations with categories (linked to FTS5 virtual table)
- `insights_fts` - FTS5 virtual table for full-text search
- `data_points` - Key facts and figures
- `management_tone` - Sentiment analysis
- `themes` - Thematic tags
- `document_themes` - Many-to-many junction table

**Key Technical Details:**
- SQLite FTS5 (full-text search) enabled on insights table with triggers to maintain sync
- Claude API model: `claude-sonnet-4-20250514` with 4096 max tokens
- Document text limited to 50k characters for API processing
- Database uses WAL mode for better concurrency
- JSON extracts serve as backup/reference data

**Extraction Schema (schema.yaml):**
Defines the structured data format for Claude to extract:
- metadata: company_name, ticker, document_type, period, sector
- business_summary: model, segments, moat
- insights: insight, category, source_quote
- data_points: fact, context
- management_tone: overall, notable_framing
- themes: list of tags

**Processing Pipeline (extract.py):**
1. `init_database()` - Creates tables with indexes and FTS5 setup
2. `extract_text_from_pdf()` - PyMuPDF text extraction
3. `parse_with_claude()` - API call with schema.yaml template
4. `generate_pdf_report()` - ReportLab PDF generation
5. `store_in_database()` - Multi-table inserts with transaction
6. Move PDF to processed/

**Search Capabilities (search.py):**
- Company search: Partial case-insensitive match on company name
- Sector search: Partial match on sector field
- Theme search: FTS5 full-text search + theme table lookup (combined results)
- Category search: Exact match on insight category field
- Detail view: Complete document breakdown with all related data

## File Structure

```
second-brain/
├── inbox/              # Drop PDFs here for processing
├── processed/          # Processed PDFs moved here
├── extracts/           # JSON output + PDF reports per document
├── venv/               # Python virtual environment
├── brain.db            # SQLite database (auto-created)
├── schema.yaml         # Extraction template for Claude API
├── extract.py          # Main extraction pipeline
├── search.py           # Search CLI tool
├── generate_report.py  # PDF report generator
├── requirements.txt    # Python dependencies
└── README.md           # User documentation
```

## Dependencies

- **pymupdf (fitz)**: PDF text extraction
- **anthropic**: Claude API client
- **pyyaml**: Schema loading
- **reportlab**: PDF report generation
- **sqlite3**: Built-in (database operations)

## Important Notes

- Database initialization is automatic on first run of extract.py
- Full-text search requires triggers to maintain FTS5 sync (already configured)
- Claude API responses must be valid JSON (no markdown formatting)
- Duplicate filenames are prevented via UNIQUE constraint on documents.filename
- Theme deduplication handled via INSERT OR IGNORE pattern
- PDF reports are auto-generated during extraction process
