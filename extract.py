#!/usr/bin/env python3
"""
MD&A Second Brain - Extract Script
Processes PDFs from inbox, extracts insights using Claude API, stores in SQLite database
"""

import os
import sys
import json
import sqlite3
from pathlib import Path
from datetime import datetime
import fitz  # pymupdf
import anthropic
import yaml
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from reportlab.lib.colors import HexColor


# Configuration
BASE_DIR = Path(__file__).parent
INBOX_DIR = BASE_DIR / "inbox"
PROCESSED_DIR = BASE_DIR / "processed"
EXTRACTS_DIR = BASE_DIR / "extracts"
DB_PATH = BASE_DIR / "brain.db"
SCHEMA_PATH = BASE_DIR / "schema.yaml"


def init_database():
    """Initialize SQLite database with schema"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Enable full-text search
    cursor.execute("PRAGMA journal_mode=WAL;")

    # Documents table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL,
            company_name TEXT NOT NULL,
            ticker TEXT,
            document_type TEXT,
            period TEXT,
            sector TEXT,
            processed_date TEXT NOT NULL,
            UNIQUE(filename)
        )
    """)

    # Business summary table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS business_summary (
            document_id INTEGER PRIMARY KEY,
            model TEXT,
            segments TEXT,
            moat TEXT,
            FOREIGN KEY (document_id) REFERENCES documents(id)
        )
    """)

    # Insights table with FTS
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS insights (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            insight TEXT NOT NULL,
            category TEXT,
            source_quote TEXT,
            FOREIGN KEY (document_id) REFERENCES documents(id)
        )
    """)

    # Create FTS virtual table for insights
    cursor.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS insights_fts USING fts5(
            insight, category, source_quote,
            content=insights,
            content_rowid=id
        )
    """)

    # Triggers to keep FTS in sync
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS insights_ai AFTER INSERT ON insights BEGIN
            INSERT INTO insights_fts(rowid, insight, category, source_quote)
            VALUES (new.id, new.insight, new.category, new.source_quote);
        END;
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS insights_ad AFTER DELETE ON insights BEGIN
            DELETE FROM insights_fts WHERE rowid = old.id;
        END;
    """)

    # Data points table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS data_points (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            fact TEXT NOT NULL,
            context TEXT,
            FOREIGN KEY (document_id) REFERENCES documents(id)
        )
    """)

    # Management tone table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS management_tone (
            document_id INTEGER PRIMARY KEY,
            overall TEXT,
            notable_framing TEXT,
            FOREIGN KEY (document_id) REFERENCES documents(id)
        )
    """)

    # Themes table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS themes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            theme TEXT UNIQUE NOT NULL
        )
    """)

    # Document-themes junction table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS document_themes (
            document_id INTEGER NOT NULL,
            theme_id INTEGER NOT NULL,
            PRIMARY KEY (document_id, theme_id),
            FOREIGN KEY (document_id) REFERENCES documents(id),
            FOREIGN KEY (theme_id) REFERENCES themes(id)
        )
    """)

    # Create indexes
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_company ON documents(company_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_sector ON documents(sector)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_insights_document ON insights(document_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_insights_category ON insights(category)")

    conn.commit()
    conn.close()
    print("Database initialized successfully")


def extract_text_from_pdf(pdf_path):
    """Extract text from PDF using pymupdf"""
    print(f"Extracting text from {pdf_path.name}...")

    try:
        doc = fitz.open(pdf_path)
        text = ""
        page_count = len(doc)

        for page_num in range(page_count):
            page = doc[page_num]
            text += page.get_text()

        doc.close()
        print(f"Extracted {len(text)} characters from {page_count} pages")
        return text
    except Exception as e:
        print(f"Error extracting text from PDF: {e}")
        return None


def parse_with_claude(text, api_key):
    """Send text to Claude API for structured extraction"""
    print("Parsing document with Claude API...")

    # Load schema
    with open(SCHEMA_PATH, 'r') as f:
        schema_content = f.read()

    client = anthropic.Anthropic(api_key=api_key)

    prompt = f"""You are analyzing a financial document (10-K, Annual Report, or DRHP) to extract structured insights.

Here is the extraction schema you should follow:

{schema_content}

Extract information from the following document text according to this schema. Focus on:
- Management Discussion & Analysis (MD&A) sections if identifiable
- Business overview and strategy
- Risk factors
- Market trends and opportunities
- Competitive positioning
- Key financial data points

Return ONLY valid JSON matching this structure (no markdown formatting):

{{
  "metadata": {{
    "company_name": "...",
    "ticker": "...",
    "document_type": "...",
    "period": "...",
    "sector": "..."
  }},
  "business_summary": {{
    "model": "...",
    "segments": [...],
    "moat": "..."
  }},
  "insights": [
    {{
      "insight": "...",
      "category": "strategy|competitive|risk|opportunity|market_trend|operational",
      "source_quote": "..."
    }}
  ],
  "data_points": [
    {{
      "fact": "...",
      "context": "..."
    }}
  ],
  "management_tone": {{
    "overall": "confident|cautious|defensive|neutral",
    "notable_framing": "..."
  }},
  "themes": [...]
}}

Document text:

{text[:50000]}"""  # Limit to ~50k chars to avoid token limits

    try:
        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=4096,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )

        response_text = message.content[0].text

        # Parse JSON response
        parsed_data = json.loads(response_text)
        print("Successfully parsed document with Claude")
        return parsed_data

    except json.JSONDecodeError as e:
        print(f"Error parsing Claude response as JSON: {e}")
        print(f"Response was: {response_text[:500]}")
        return None
    except Exception as e:
        print(f"Error calling Claude API: {e}")
        return None


def store_in_database(pdf_filename, extracted_data):
    """Store extracted data in SQLite database"""
    print("Storing data in database...")

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    try:
        # Insert document
        metadata = extracted_data['metadata']
        cursor.execute("""
            INSERT INTO documents (filename, company_name, ticker, document_type, period, sector, processed_date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            pdf_filename,
            metadata['company_name'],
            metadata.get('ticker'),
            metadata.get('document_type'),
            metadata.get('period'),
            metadata.get('sector'),
            datetime.now().isoformat()
        ))

        document_id = cursor.lastrowid

        # Insert business summary
        summary = extracted_data['business_summary']
        cursor.execute("""
            INSERT INTO business_summary (document_id, model, segments, moat)
            VALUES (?, ?, ?, ?)
        """, (
            document_id,
            summary.get('model'),
            json.dumps(summary.get('segments', [])),
            summary.get('moat')
        ))

        # Insert insights
        for insight in extracted_data.get('insights', []):
            cursor.execute("""
                INSERT INTO insights (document_id, insight, category, source_quote)
                VALUES (?, ?, ?, ?)
            """, (
                document_id,
                insight['insight'],
                insight.get('category'),
                insight.get('source_quote')
            ))

        # Insert data points
        for dp in extracted_data.get('data_points', []):
            cursor.execute("""
                INSERT INTO data_points (document_id, fact, context)
                VALUES (?, ?, ?)
            """, (
                document_id,
                dp['fact'],
                dp.get('context')
            ))

        # Insert management tone
        tone = extracted_data.get('management_tone', {})
        cursor.execute("""
            INSERT INTO management_tone (document_id, overall, notable_framing)
            VALUES (?, ?, ?)
        """, (
            document_id,
            tone.get('overall'),
            tone.get('notable_framing')
        ))

        # Insert themes
        for theme in extracted_data.get('themes', []):
            # Insert theme if it doesn't exist
            cursor.execute("""
                INSERT OR IGNORE INTO themes (theme) VALUES (?)
            """, (theme,))

            # Get theme_id
            cursor.execute("SELECT id FROM themes WHERE theme = ?", (theme,))
            theme_id = cursor.fetchone()[0]

            # Link document to theme
            cursor.execute("""
                INSERT INTO document_themes (document_id, theme_id)
                VALUES (?, ?)
            """, (document_id, theme_id))

        conn.commit()
        print(f"Successfully stored data for document ID {document_id}")
        return document_id

    except Exception as e:
        conn.rollback()
        print(f"Error storing data in database: {e}")
        return None
    finally:
        conn.close()


def generate_pdf_report(json_path, data):
    """Generate a PDF report from extracted data"""
    try:
        output_path = json_path.parent / (json_path.stem + "_report.pdf")

        doc = SimpleDocTemplate(
            str(output_path),
            pagesize=letter,
            rightMargin=0.75*inch,
            leftMargin=0.75*inch,
            topMargin=0.75*inch,
            bottomMargin=0.75*inch
        )

        elements = []
        styles = getSampleStyleSheet()

        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            textColor=HexColor('#1a1a1a'),
            spaceAfter=12,
            alignment=TA_CENTER
        )

        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=16,
            textColor=HexColor('#2c5aa0'),
            spaceAfter=10,
            spaceBefore=20
        )

        subheading_style = ParagraphStyle(
            'CustomSubHeading',
            parent=styles['Heading3'],
            fontSize=12,
            textColor=HexColor('#555555'),
            spaceAfter=8,
            spaceBefore=12
        )

        body_style = ParagraphStyle(
            'CustomBody',
            parent=styles['Normal'],
            fontSize=10,
            textColor=HexColor('#333333'),
            alignment=TA_JUSTIFY,
            spaceAfter=8
        )

        quote_style = ParagraphStyle(
            'CustomQuote',
            parent=styles['Normal'],
            fontSize=9,
            textColor=HexColor('#666666'),
            leftIndent=20,
            rightIndent=20,
            spaceAfter=10,
            fontName='Helvetica-Oblique'
        )

        # Title
        metadata = data['metadata']
        title = Paragraph(f"<b>{metadata['company_name']}</b>", title_style)
        elements.append(title)
        elements.append(Spacer(1, 0.1*inch))

        # Metadata
        meta_text = f"{metadata['document_type']} | {metadata['period']} | {metadata['sector']}"
        if metadata.get('ticker') and metadata['ticker'] != 'Not available':
            meta_text = f"({metadata['ticker']}) | " + meta_text

        elements.append(Paragraph(meta_text, ParagraphStyle('center', alignment=TA_CENTER, fontSize=10)))
        elements.append(Spacer(1, 0.3*inch))

        # Business Summary
        elements.append(Paragraph("<b>BUSINESS SUMMARY</b>", heading_style))

        summary = data['business_summary']
        elements.append(Paragraph(f"<b>Business Model:</b> {summary['model']}", body_style))
        elements.append(Spacer(1, 0.1*inch))

        segments_text = "<b>Business Segments:</b><br/>" + "<br/>".join([f"• {seg}" for seg in summary['segments']])
        elements.append(Paragraph(segments_text, body_style))
        elements.append(Spacer(1, 0.1*inch))

        elements.append(Paragraph(f"<b>Competitive Moat:</b> {summary['moat']}", body_style))

        # Insights
        elements.append(Paragraph("<b>KEY INSIGHTS</b>", heading_style))

        insights_by_category = {}
        for insight in data['insights']:
            cat = insight['category'].replace('_', ' ').title()
            if cat not in insights_by_category:
                insights_by_category[cat] = []
            insights_by_category[cat].append(insight)

        for category, insights in insights_by_category.items():
            elements.append(Paragraph(f"<b>{category}</b>", subheading_style))
            for insight in insights:
                elements.append(Paragraph(f"• {insight['insight']}", body_style))
                if insight.get('source_quote'):
                    quote_text = insight['source_quote']
                    if len(quote_text) > 300:
                        quote_text = quote_text[:300] + "..."
                    elements.append(Paragraph(f'<i>"{quote_text}"</i>', quote_style))

        # Data Points
        if data.get('data_points'):
            elements.append(Paragraph("<b>KEY DATA POINTS</b>", heading_style))
            for dp in data['data_points']:
                elements.append(Paragraph(f"<b>• {dp['fact']}</b>", body_style))
                if dp.get('context'):
                    elements.append(Paragraph(f"  {dp['context']}", body_style))

        # Management Tone
        if data.get('management_tone'):
            elements.append(Paragraph("<b>MANAGEMENT TONE</b>", heading_style))
            tone = data['management_tone']
            elements.append(Paragraph(f"<b>Overall Sentiment:</b> {tone['overall'].title()}", body_style))
            if tone.get('notable_framing'):
                elements.append(Paragraph(f"<b>Notable Framing:</b> {tone['notable_framing']}", body_style))

        # Themes
        if data.get('themes'):
            elements.append(Paragraph("<b>THEMES</b>", heading_style))
            themes_text = ", ".join(data['themes'])
            elements.append(Paragraph(themes_text, body_style))

        # Build PDF
        doc.build(elements)
        print(f"Generated PDF report: {output_path}")
        return True
    except Exception as e:
        print(f"Warning: Failed to generate PDF report: {e}")
        return False


def process_pdf(pdf_path, api_key):
    """Main processing pipeline for a single PDF"""
    print(f"\n{'='*60}")
    print(f"Processing: {pdf_path.name}")
    print(f"{'='*60}")

    # Extract text
    text = extract_text_from_pdf(pdf_path)
    if not text:
        print("Failed to extract text, skipping...")
        return False

    # Parse with Claude
    extracted_data = parse_with_claude(text, api_key)
    if not extracted_data:
        print("Failed to parse with Claude, skipping...")
        return False

    # Save JSON extract
    extract_filename = pdf_path.stem + ".json"
    extract_path = EXTRACTS_DIR / extract_filename
    with open(extract_path, 'w') as f:
        json.dump(extracted_data, f, indent=2)
    print(f"Saved extract to {extract_path}")

    # Generate PDF report
    generate_pdf_report(extract_path, extracted_data)

    # Store in database
    doc_id = store_in_database(pdf_path.name, extracted_data)
    if not doc_id:
        print("Failed to store in database, skipping...")
        return False

    # Move to processed
    processed_path = PROCESSED_DIR / pdf_path.name
    pdf_path.rename(processed_path)
    print(f"Moved to {processed_path}")

    print(f"\n✓ Successfully processed {pdf_path.name}")
    return True


def main():
    """Main entry point"""
    print("MD&A Second Brain - Extract Tool")
    print("=" * 60)

    # Initialize database
    init_database()

    # Get API key
    api_key = os.environ.get('ANTHROPIC_API_KEY')
    if not api_key:
        print("\nError: ANTHROPIC_API_KEY environment variable not set")
        print("Please set your API key:")
        print("  export ANTHROPIC_API_KEY='your-api-key-here'")
        sys.exit(1)

    # Find PDFs in inbox
    pdf_files = list(INBOX_DIR.glob("*.pdf"))

    if not pdf_files:
        print(f"\nNo PDF files found in {INBOX_DIR}")
        print("Drop some PDFs in the inbox directory and run again.")
        sys.exit(0)

    print(f"\nFound {len(pdf_files)} PDF(s) to process:")
    for pdf in pdf_files:
        print(f"  - {pdf.name}")

    # Process each PDF
    success_count = 0
    for pdf_path in pdf_files:
        if process_pdf(pdf_path, api_key):
            success_count += 1

    print(f"\n{'='*60}")
    print(f"Processed {success_count}/{len(pdf_files)} documents successfully")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
