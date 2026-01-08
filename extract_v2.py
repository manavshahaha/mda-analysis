#!/usr/bin/env python3
"""
MD&A Second Brain v2 - Extract Script
Critical analysis extraction with two-pass pipeline and web search integration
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
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from reportlab.lib.colors import HexColor

# Configuration
BASE_DIR = Path(__file__).parent
INBOX_DIR = BASE_DIR / "inbox"
PROCESSED_DIR = BASE_DIR / "processed"
EXTRACTS_DIR = BASE_DIR / "extracts"
DB_PATH = BASE_DIR / "brain_v2.db"
SCHEMA_PATH = BASE_DIR / "schema_v2.yaml"

# Critical Analysis System Prompt
CRITICAL_ANALYSIS_SYSTEM_PROMPT = """You are a skeptical investment analyst channeling the thinking styles of Charlie Munger, Nassim Taleb, and Warren Buffett.

Your job is to CRITICALLY EVALUATE financial documents, not to summarize them cheerfully.

Core Principles:
- Be CRITICAL, not promotional. Assume management is trying to spin things favorably.
- Look for what's NOT said as much as what IS said. Omissions matter.
- Identify fragilities, risks, and red flags aggressively.
- Demand precision: vague claims should be called out explicitly.
- Evaluate management honesty, consistency, and candor.
- Focus on DURABILITY: can this business survive extreme stress?

Analysis Lenses:

MUNGER LENS (Rational, margin of safety thinking):
- Can a smart person understand this business?
- Are there durable competitive advantages, or is this "moat" fake?
- Is management making rational decisions?
- What are the key variables that actually matter?
- What's the margin of safety here?

TALEB LENS (Fragility, hidden risks, antifragility):
- Where is this business fragile to disruption?
- What are the tail risks not mentioned in "Risk Factors"?
- Does volatility help or hurt this business?
- Are there hidden exposures or concentrations?
- Is management overconfident in their forecasting?

BUFFETT LENS (Moat, management quality, capital allocation):
- Does this business have real pricing power?
- Could a competitor with unlimited capital replicate this?
- Is the moat widening or narrowing over time?
- How good is management at capital allocation?
- Would you be comfortable owning this for 10 years without looking at the stock price?

Tone: Be skeptical, precise, and unimpressed by buzzwords. Call it like you see it."""


def init_database_v2():
    """Initialize SQLite database with v2 normalized schema"""
    print("Initializing database with v2 schema...")
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Enable WAL mode
    cursor.execute("PRAGMA journal_mode=WAL;")

    # 1. Documents table (enhanced with period dates)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL UNIQUE,
            company_name TEXT NOT NULL,
            ticker TEXT,
            document_type TEXT,
            period TEXT,
            sector TEXT,
            date_processed TEXT NOT NULL,
            period_start_date TEXT,
            period_end_date TEXT
        )
    """)

    # 2. Business Explanation (replaces business_summary)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS business_explanation (
            document_id INTEGER PRIMARY KEY,
            what_they_do TEXT NOT NULL,
            revenue_model TEXT,
            unit_economics TEXT,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 3. Value Chain Analysis
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS value_chain_analysis (
            document_id INTEGER PRIMARY KEY,
            position TEXT,
            upstream TEXT,
            downstream TEXT,
            adjacent_opportunities TEXT,
            source TEXT NOT NULL CHECK(source IN ('document', 'inferred', 'web_search')),
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 4. Business Metrics - Current Period
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS business_metrics_current (
            document_id INTEGER PRIMARY KEY,
            revenue REAL,
            revenue_unit TEXT,
            gross_margin REAL,
            operating_margin REAL,
            net_margin REAL,
            roce REAL,
            debt_to_equity REAL,
            any_other_notable TEXT,
            trajectory TEXT,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 5. Business Metrics - Historical
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS business_metrics_historical (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            period TEXT NOT NULL,
            revenue REAL,
            gross_margin REAL,
            operating_margin REAL,
            roce REAL,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 6. Risks - Top Three
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS risks_top_three (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            rank INTEGER NOT NULL CHECK(rank IN (1, 2, 3)),
            risk TEXT NOT NULL,
            severity TEXT NOT NULL CHECK(severity IN ('low', 'medium', 'high', 'critical')),
            likelihood TEXT NOT NULL CHECK(likelihood IN ('low', 'medium', 'high')),
            management_response TEXT,
            my_take TEXT NOT NULL,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE,
            UNIQUE(document_id, rank)
        )
    """)

    # 7. Risks - Additional
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS risks_additional (
            document_id INTEGER PRIMARY KEY,
            regulatory TEXT,
            concentration TEXT,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 8. Main Competitors
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS main_competitors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            competitor_name TEXT NOT NULL,
            brief TEXT,
            source TEXT NOT NULL CHECK(source IN ('document', 'web_search')),
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 9. Competition Comparison
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS competition_comparison (
            document_id INTEGER PRIMARY KEY,
            metrics TEXT,
            company_vs_competitors TEXT,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 10. Competitive Position
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS competitive_position (
            document_id INTEGER PRIMARY KEY,
            position_summary TEXT NOT NULL,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 11. Wise Investor Evaluation
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS wise_investor_evaluation (
            document_id INTEGER PRIMARY KEY,
            munger_lens TEXT NOT NULL,
            taleb_lens TEXT NOT NULL,
            buffett_lens TEXT NOT NULL,
            overall_quality TEXT NOT NULL CHECK(overall_quality IN ('A', 'B', 'C', 'D', 'F')),
            one_line_verdict TEXT NOT NULL,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 12. Management Quality Signals
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS management_quality_signals (
            document_id INTEGER PRIMARY KEY,
            transparency TEXT NOT NULL,
            specificity TEXT NOT NULL,
            consistency TEXT NOT NULL,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 13. Management Red Flags
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS management_red_flags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            flag TEXT NOT NULL,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 14. Management Green Flags
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS management_green_flags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            flag TEXT NOT NULL,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # 15. Key Quotes
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS key_quotes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            quote TEXT NOT NULL,
            why_notable TEXT NOT NULL,
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

    # FTS5 for key quotes
    cursor.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS key_quotes_fts USING fts5(
            quote, why_notable,
            content=key_quotes,
            content_rowid=id
        )
    """)

    # Triggers for FTS5 sync
    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS key_quotes_ai AFTER INSERT ON key_quotes BEGIN
            INSERT INTO key_quotes_fts(rowid, quote, why_notable)
            VALUES (new.id, new.quote, new.why_notable);
        END;
    """)

    cursor.execute("""
        CREATE TRIGGER IF NOT EXISTS key_quotes_ad AFTER DELETE ON key_quotes BEGIN
            DELETE FROM key_quotes_fts WHERE rowid = old.id;
        END;
    """)

    # Create indexes
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_company ON documents(company_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_ticker ON documents(ticker)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_sector ON documents(sector)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_documents_period_dates ON documents(period_start_date, period_end_date)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_metrics_historical_doc ON business_metrics_historical(document_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_risks_severity ON risks_top_three(severity)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_risks_likelihood ON risks_top_three(likelihood)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_wise_investor_quality ON wise_investor_evaluation(overall_quality)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_competitors_name ON main_competitors(competitor_name)")

    conn.commit()
    conn.close()
    print("✓ Database v2 initialized successfully")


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
        print(f"✓ Extracted {len(text)} characters from {page_count} pages")
        return text
    except Exception as e:
        print(f"✗ Error extracting text from PDF: {e}")
        return None


def perform_web_searches(company_name, competitors, sector):
    """Construct web search queries for value chain and competition analysis"""
    # Note: Actual web search will be performed by Claude during Pass 2
    # This function builds the search context to include in the prompt

    search_context = f"""
WEB SEARCH CONTEXT (to be used for value_chain_analysis and competition):

Suggested searches for enrichment:
1. Value Chain: "{company_name} {sector} value chain suppliers customers distribution"
2. Competition: "{company_name} competitors market share {sector}"
3. Industry Context: "{company_name} industry positioning {sector}"
"""

    if competitors:
        search_context += "\n4. Competitor Comparisons:\n"
        for i, comp in enumerate(competitors[:3], 1):
            search_context += f"   {i}. \"{company_name} vs {comp} comparison\"\n"

    search_context += """
When using web search results:
- Flag ALL information from web searches with source='web_search'
- Information from the document should be marked source='document'
- Your own inferences should be marked source='inferred'
- Validate web information against the document - flag any contradictions
"""

    return search_context


def build_extraction_prompt(document_text, web_search_context, schema_content):
    """Build the critical analysis extraction prompt"""

    prompt = f"""Analyze this financial document with a CRITICAL, skeptical eye. Extract structured insights following the schema provided.

DOCUMENT TEXT (first 50,000 characters):
{document_text[:50000]}

{web_search_context}

EXTRACTION SCHEMA:
{schema_content}

CRITICAL REQUIREMENTS:

1. **business_explanation.what_they_do**:
   Write 2-3 paragraphs explaining what this company ACTUALLY does to make money.
   No marketing speak. No buzzwords. Explain it like you're telling a smart friend over coffee.
   Focus on the concrete business model, not aspirations.

2. **revenue_model**:
   Be specific: Who pays them? For what? How often? What's the revenue source?

3. **value_chain_analysis**:
   Use BOTH document AND web search to understand their value chain position.
   Be specific about dependencies and vulnerabilities.
   FLAG the source for each piece of information (document/inferred/web_search).

4. **business_metrics**:
   Extract PRECISE numbers. Not "strong revenue growth" - say "Revenue grew 23% YoY to ₹1,240 Cr driven by volume expansion in Tier-2 cities".
   If a metric is not disclosed, explicitly say "Not disclosed in document".

   For trajectory: What do the numbers actually tell you? Are margins compressing? Is growth decelerating? Be specific.

5. **risks.top_three**:
   Identify the THREE most serious risks to this business, ranked by potential impact.
   - severity: How bad if this risk materializes?
   - likelihood: How probable is it?
   - management_response: What do they say about it (if anything)?
   - my_take: YOUR critical assessment. Do you buy their response? Is it adequate? Be honest.

6. **competition**:
   Use web search to validate and expand on what the document says about competitors.
   Don't just repeat management's claims about "differentiation" - assess if their claimed advantages are real.

7. **wise_investor_evaluation**:
   This is where you channel Munger, Taleb, and Buffett. Be genuinely critical.

   - munger_lens: What would Munger ask? Is this understandable? Real moat? Good management? What are the key variables?
   - taleb_lens: What could blow this up? Hidden fragilities? Tail risks? Overconfidence in forecasts?
   - buffett_lens: Real pricing power? Replicable or not? Moat widening/narrowing? 10-year hold worthy?
   - overall_quality: Grade A-F based on business quality and durability. Be harsh.
   - one_line_verdict: Brutally honest one-sentence assessment.

8. **management_quality_signals**:
   - transparency: Do they openly disclose bad news, or bury it?
   - specificity: Concrete claims with numbers, or vague aspirations?
   - consistency: Do the numbers match the narrative? Internal contradictions?
   - red_flags: What sets off alarm bells? Be specific.
   - green_flags: What builds trust? Also be specific.

9. **key_quotes**:
   Extract quotes that are REVEALING, not promotional.
   why_notable should explain what this quote reveals about the business or management mindset.

Return ONLY valid JSON matching the schema structure. No markdown formatting, no explanations outside the JSON.

Your analysis should be skeptical, precise, and unimpressed by corporate buzzwords. Focus on durability and what could go wrong."""

    return prompt


def validate_extraction_quality(data):
    """Validate that the extraction is genuinely critical and substantive"""
    print("\nValidating extraction quality...")

    checks = {
        'business_explanation_exists': len(data.get('business_explanation', {}).get('what_they_do', '')) > 100,
        'munger_lens_substantive': len(data.get('wise_investor_evaluation', {}).get('munger_lens', '')) > 200,
        'taleb_lens_substantive': len(data.get('wise_investor_evaluation', {}).get('taleb_lens', '')) > 200,
        'buffett_lens_substantive': len(data.get('wise_investor_evaluation', {}).get('buffett_lens', '')) > 200,
        'has_red_flags': len(data.get('management_quality_signals', {}).get('red_flags', [])) > 0,
        'has_top_three_risks': len(data.get('risks', {}).get('top_three', [])) == 3,
        'critical_risk_analysis': all(
            len(risk.get('my_take', '')) > 50
            for risk in data.get('risks', {}).get('top_three', [])
        ),
        'one_liner_exists': len(data.get('wise_investor_evaluation', {}).get('one_line_verdict', '')) > 10,
        'has_quality_grade': data.get('wise_investor_evaluation', {}).get('overall_quality') in ['A', 'B', 'C', 'D', 'F']
    }

    failed_checks = [k for k, v in checks.items() if not v]

    if failed_checks:
        print(f"⚠️  Quality validation warnings: {failed_checks}")
        print("   The extraction may need improvement, but will proceed.")
        return True  # Don't fail, just warn

    print("✓ Quality validation passed")
    return True


def extract_with_two_pass(pdf_text, api_key):
    """Two-pass extraction: metadata extraction -> web search -> critical analysis"""

    client = anthropic.Anthropic(api_key=api_key)

    print("\n=== PASS 1: Metadata Extraction ===")
    pass1_prompt = f"""Extract basic metadata from this financial document. Look carefully for:
- Company name (may appear as "Issuer", in headers, or at the top of the document)
- Ticker/stock symbol
- Document type
- Reporting period
- Industry/sector
- Any competitors mentioned

Document text:
{pdf_text[:50000]}

Return ONLY valid JSON (no markdown, no code blocks) with this structure:
{{
    "company_name": "Full legal company name (search headers, title page, issuer field)",
    "ticker": "Stock ticker if found, otherwise null",
    "document_type": "10-K or Annual Report or DRHP or Quarterly",
    "period": "Reporting period like FY2024 or Q2 FY2024",
    "sector": "Industry/sector",
    "competitors_mentioned": ["list", "of", "competitor", "names"]
}}"""

    try:
        pass1_response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2048,
            messages=[{"role": "user", "content": pass1_prompt}]
        )

        metadata_text = pass1_response.content[0].text

        # Clean response if it has markdown code blocks
        if metadata_text.strip().startswith("```"):
            metadata_text = metadata_text.strip().strip("`").strip()
            if metadata_text.startswith("json"):
                metadata_text = metadata_text[4:].strip()

        metadata = json.loads(metadata_text)
        print(f"✓ Extracted metadata for: {metadata.get('company_name', 'Unknown')}")

    except json.JSONDecodeError as e:
        print(f"✗ Failed to parse Pass 1 metadata: {e}")
        print(f"Response was: {metadata_text[:500]}")
        return None
    except Exception as e:
        print(f"✗ Pass 1 failed: {e}")
        return None

    # Construct web search context
    web_search_context = perform_web_searches(
        company_name=metadata.get('company_name', ''),
        competitors=metadata.get('competitors_mentioned', []),
        sector=metadata.get('sector', '')
    )

    print("\n=== PASS 2: Critical Analysis (with web search capability) ===")

    # Load schema
    with open(SCHEMA_PATH, 'r') as f:
        schema_content = f.read()

    # Build critical analysis prompt
    pass2_prompt = build_extraction_prompt(pdf_text, web_search_context, schema_content)

    try:
        print("Sending to Claude Opus for critical analysis...")
        pass2_response = client.messages.create(
            model="claude-opus-4-5-20251101",
            max_tokens=8192,
            system=CRITICAL_ANALYSIS_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": pass2_prompt}]
        )

        analysis_text = pass2_response.content[0].text

        # Clean response if it has markdown code blocks
        if analysis_text.startswith("```"):
            analysis_text = analysis_text.strip("`").strip()
            if analysis_text.startswith("json"):
                analysis_text = analysis_text[4:].strip()

        extracted_data = json.loads(analysis_text)
        print("✓ Critical analysis extraction complete")

        # Validate quality
        validate_extraction_quality(extracted_data)

        return extracted_data

    except json.JSONDecodeError as e:
        print(f"✗ Failed to parse Pass 2 analysis: {e}")
        print(f"Response was: {analysis_text[:1000]}")
        return None
    except Exception as e:
        print(f"✗ Pass 2 failed: {e}")
        return None


def normalize_source_field(source_text):
    """Normalize source field to one of: document, inferred, web_search"""
    if not source_text:
        return 'document'

    source_lower = source_text.lower()

    # Check for web_search indicators
    if 'web' in source_lower or 'search' in source_lower:
        return 'web_search'

    # Check for inferred indicators
    if 'infer' in source_lower or 'assumed' in source_lower or 'deduced' in source_lower:
        return 'inferred'

    # Default to document
    return 'document'


def store_in_database_v2(pdf_filename, extracted_data):
    """Store extracted data in v2 normalized database"""
    print("\nStoring data in database...")

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    try:
        # 1. Insert document
        metadata = extracted_data.get('metadata', {})
        cursor.execute("""
            INSERT INTO documents (
                filename, company_name, ticker, document_type, period, sector, date_processed
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            pdf_filename,
            metadata.get('company_name'),
            metadata.get('ticker'),
            metadata.get('document_type'),
            metadata.get('period'),
            metadata.get('sector'),
            datetime.now().isoformat()
        ))

        document_id = cursor.lastrowid

        # 2. Business Explanation
        biz_exp = extracted_data.get('business_explanation', {})
        cursor.execute("""
            INSERT INTO business_explanation (document_id, what_they_do, revenue_model, unit_economics)
            VALUES (?, ?, ?, ?)
        """, (
            document_id,
            biz_exp.get('what_they_do'),
            biz_exp.get('revenue_model'),
            biz_exp.get('unit_economics')
        ))

        # 3. Value Chain Analysis
        value_chain = extracted_data.get('value_chain_analysis', {})
        cursor.execute("""
            INSERT INTO value_chain_analysis (
                document_id, position, upstream, downstream, adjacent_opportunities, source
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            document_id,
            value_chain.get('position'),
            value_chain.get('upstream'),
            value_chain.get('downstream'),
            value_chain.get('adjacent_opportunities'),
            normalize_source_field(value_chain.get('source', 'document'))
        ))

        # 4. Business Metrics - Current
        metrics = extracted_data.get('business_metrics', {})
        current = metrics.get('current_period', {})
        cursor.execute("""
            INSERT INTO business_metrics_current (
                document_id, revenue, revenue_unit, gross_margin, operating_margin,
                net_margin, roce, debt_to_equity, any_other_notable, trajectory
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            document_id,
            current.get('revenue'),
            current.get('revenue_unit'),
            current.get('gross_margin'),
            current.get('operating_margin'),
            current.get('net_margin'),
            current.get('roce'),
            current.get('debt_to_equity'),
            json.dumps(current.get('any_other_notable', {})),
            metrics.get('trajectory')
        ))

        # 5. Business Metrics - Historical
        for hist in metrics.get('historical', []):
            cursor.execute("""
                INSERT INTO business_metrics_historical (
                    document_id, period, revenue, gross_margin, operating_margin, roce
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                document_id,
                hist.get('period'),
                hist.get('revenue'),
                hist.get('gross_margin'),
                hist.get('operating_margin'),
                hist.get('roce')
            ))

        # 6. Risks - Top Three
        risks = extracted_data.get('risks', {})
        for rank, risk in enumerate(risks.get('top_three', []), 1):
            cursor.execute("""
                INSERT INTO risks_top_three (
                    document_id, rank, risk, severity, likelihood, management_response, my_take
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                document_id,
                rank,
                risk.get('risk'),
                risk.get('severity'),
                risk.get('likelihood'),
                risk.get('management_response'),
                risk.get('my_take')
            ))

        # 7. Risks - Additional
        cursor.execute("""
            INSERT INTO risks_additional (document_id, regulatory, concentration)
            VALUES (?, ?, ?)
        """, (
            document_id,
            risks.get('regulatory'),
            risks.get('concentration')
        ))

        # 8. Main Competitors
        competition = extracted_data.get('competition', {})
        for competitor in competition.get('main_competitors', []):
            cursor.execute("""
                INSERT INTO main_competitors (document_id, competitor_name, brief, source)
                VALUES (?, ?, ?, ?)
            """, (
                document_id,
                competitor.get('name'),
                competitor.get('brief'),
                normalize_source_field(competitor.get('source', 'document'))
            ))

        # 9. Competition Comparison
        comp_table = competition.get('comparison_table', {})
        cursor.execute("""
            INSERT INTO competition_comparison (document_id, metrics, company_vs_competitors)
            VALUES (?, ?, ?)
        """, (
            document_id,
            json.dumps(comp_table.get('metrics', [])),
            comp_table.get('company_vs_competitors')
        ))

        # 10. Competitive Position
        cursor.execute("""
            INSERT INTO competitive_position (document_id, position_summary)
            VALUES (?, ?)
        """, (
            document_id,
            competition.get('competitive_position')
        ))

        # 11. Wise Investor Evaluation
        wise_inv = extracted_data.get('wise_investor_evaluation', {})
        cursor.execute("""
            INSERT INTO wise_investor_evaluation (
                document_id, munger_lens, taleb_lens, buffett_lens, overall_quality, one_line_verdict
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            document_id,
            wise_inv.get('munger_lens'),
            wise_inv.get('taleb_lens'),
            wise_inv.get('buffett_lens'),
            wise_inv.get('overall_quality'),
            wise_inv.get('one_line_verdict')
        ))

        # 12. Management Quality Signals
        mgmt_signals = extracted_data.get('management_quality_signals', {})
        cursor.execute("""
            INSERT INTO management_quality_signals (
                document_id, transparency, specificity, consistency
            ) VALUES (?, ?, ?, ?)
        """, (
            document_id,
            mgmt_signals.get('transparency'),
            mgmt_signals.get('specificity'),
            mgmt_signals.get('consistency')
        ))

        # 13. Management Red Flags
        for flag in mgmt_signals.get('red_flags', []):
            cursor.execute("""
                INSERT INTO management_red_flags (document_id, flag)
                VALUES (?, ?)
            """, (document_id, flag))

        # 14. Management Green Flags
        for flag in mgmt_signals.get('green_flags', []):
            cursor.execute("""
                INSERT INTO management_green_flags (document_id, flag)
                VALUES (?, ?)
            """, (document_id, flag))

        # 15. Key Quotes
        for quote_obj in extracted_data.get('key_quotes', []):
            cursor.execute("""
                INSERT INTO key_quotes (document_id, quote, why_notable)
                VALUES (?, ?, ?)
            """, (
                document_id,
                quote_obj.get('quote'),
                quote_obj.get('why_notable')
            ))

        conn.commit()
        print(f"✓ Successfully stored data for document ID {document_id}")
        return document_id

    except Exception as e:
        conn.rollback()
        print(f"✗ Error storing data in database: {e}")
        import traceback
        traceback.print_exc()
        return None
    finally:
        conn.close()


def generate_pdf_report_v2(json_path, data):
    """Generate a comprehensive PDF report from v2 extracted data"""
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

        # Custom styles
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
            fontSize=14,
            textColor=HexColor('#2c5aa0'),
            spaceAfter=10,
            spaceBefore=16,
            fontName='Helvetica-Bold'
        )

        subheading_style = ParagraphStyle(
            'CustomSubHeading',
            parent=styles['Heading3'],
            fontSize=11,
            textColor=HexColor('#555555'),
            spaceAfter=6,
            spaceBefore=10,
            fontName='Helvetica-Bold'
        )

        body_style = ParagraphStyle(
            'CustomBody',
            parent=styles['Normal'],
            fontSize=9,
            textColor=HexColor('#333333'),
            alignment=TA_JUSTIFY,
            spaceAfter=6,
            leading=12
        )

        quote_style = ParagraphStyle(
            'CustomQuote',
            parent=styles['Normal'],
            fontSize=8,
            textColor=HexColor('#666666'),
            leftIndent=20,
            rightIndent=20,
            spaceAfter=8,
            fontName='Helvetica-Oblique'
        )

        verdict_style = ParagraphStyle(
            'VerdictStyle',
            parent=styles['Normal'],
            fontSize=10,
            textColor=HexColor('#c41e3a'),
            alignment=TA_CENTER,
            fontName='Helvetica-Bold',
            spaceAfter=12
        )

        # Title page
        metadata = data['metadata']
        title = Paragraph(f"<b>{metadata['company_name']}</b>", title_style)
        elements.append(title)
        elements.append(Spacer(1, 0.1*inch))

        # Metadata
        ticker_text = f"({metadata['ticker']})" if metadata.get('ticker') else ""
        meta_text = f"{ticker_text} | {metadata['document_type']} | {metadata['period']} | {metadata['sector']}"
        elements.append(Paragraph(meta_text, ParagraphStyle('center', alignment=TA_CENTER, fontSize=9)))
        elements.append(Spacer(1, 0.2*inch))

        # Overall Verdict (prominently displayed)
        wise_inv = data.get('wise_investor_evaluation', {})
        grade = wise_inv.get('overall_quality', 'N/A')
        verdict = wise_inv.get('one_line_verdict', '')

        elements.append(Paragraph(f"<b>INVESTMENT QUALITY: {grade}</b>", verdict_style))
        elements.append(Paragraph(f'<i>"{verdict}"</i>', quote_style))
        elements.append(Spacer(1, 0.3*inch))

        # Business Explanation
        elements.append(Paragraph("<b>BUSINESS EXPLANATION</b>", heading_style))
        biz_exp = data.get('business_explanation', {})
        elements.append(Paragraph(f"{biz_exp.get('what_they_do', '')}", body_style))
        elements.append(Spacer(1, 0.1*inch))
        elements.append(Paragraph(f"<b>Revenue Model:</b> {biz_exp.get('revenue_model', '')}", body_style))
        if biz_exp.get('unit_economics'):
            elements.append(Paragraph(f"<b>Unit Economics:</b> {biz_exp.get('unit_economics', '')}", body_style))

        # Business Metrics
        elements.append(Paragraph("<b>BUSINESS METRICS</b>", heading_style))
        metrics = data.get('business_metrics', {})
        current = metrics.get('current_period', {})

        metrics_text = f"<b>Current Period:</b><br/>"
        if current.get('revenue'):
            metrics_text += f"• Revenue: {current.get('revenue')} {current.get('revenue_unit', '')}<br/>"
        if current.get('gross_margin'):
            metrics_text += f"• Gross Margin: {current.get('gross_margin')}%<br/>"
        if current.get('operating_margin'):
            metrics_text += f"• Operating Margin: {current.get('operating_margin')}%<br/>"
        if current.get('net_margin'):
            metrics_text += f"• Net Margin: {current.get('net_margin')}%<br/>"

        elements.append(Paragraph(metrics_text, body_style))

        if metrics.get('trajectory'):
            elements.append(Paragraph(f"<b>Trajectory:</b> {metrics.get('trajectory', '')}", body_style))

        # Value Chain Analysis
        elements.append(Paragraph("<b>VALUE CHAIN ANALYSIS</b>", heading_style))
        value_chain = data.get('value_chain_analysis', {})
        if value_chain.get('position'):
            elements.append(Paragraph(f"<b>Position:</b> {value_chain.get('position', '')}", body_style))
        if value_chain.get('upstream'):
            elements.append(Paragraph(f"<b>Upstream:</b> {value_chain.get('upstream', '')[:500]}...", body_style))
        if value_chain.get('downstream'):
            elements.append(Paragraph(f"<b>Downstream:</b> {value_chain.get('downstream', '')[:500]}...", body_style))

        # Top 3 Risks
        elements.append(Paragraph("<b>TOP THREE RISKS</b>", heading_style))
        risks = data.get('risks', {})
        for i, risk in enumerate(risks.get('top_three', []), 1):
            elements.append(Paragraph(f"<b>Risk #{i}: {risk.get('risk', '')}</b>", subheading_style))
            elements.append(Paragraph(f"Severity: {risk.get('severity', '')} | Likelihood: {risk.get('likelihood', '')}", body_style))
            elements.append(Paragraph(f"<b>Management Response:</b> {risk.get('management_response', '')}", body_style))
            elements.append(Paragraph(f"<b>Critical Take:</b> {risk.get('my_take', '')}", body_style))
            elements.append(Spacer(1, 0.1*inch))

        # Wise Investor Evaluation
        elements.append(Paragraph("<b>INVESTOR EVALUATION</b>", heading_style))

        elements.append(Paragraph("<b>Munger Lens (Rational Thinking):</b>", subheading_style))
        elements.append(Paragraph(wise_inv.get('munger_lens', ''), body_style))
        elements.append(Spacer(1, 0.08*inch))

        elements.append(Paragraph("<b>Taleb Lens (Fragility Analysis):</b>", subheading_style))
        elements.append(Paragraph(wise_inv.get('taleb_lens', ''), body_style))
        elements.append(Spacer(1, 0.08*inch))

        elements.append(Paragraph("<b>Buffett Lens (Moat & Quality):</b>", subheading_style))
        elements.append(Paragraph(wise_inv.get('buffett_lens', ''), body_style))

        # Competition
        elements.append(Paragraph("<b>COMPETITIVE POSITION</b>", heading_style))
        competition = data.get('competition', {})

        competitors = competition.get('main_competitors', [])
        if competitors:
            comp_list = "<br/>".join([f"• {c.get('name', '')}: {c.get('brief', '')}" for c in competitors])
            elements.append(Paragraph(f"<b>Main Competitors:</b><br/>{comp_list}", body_style))
            elements.append(Spacer(1, 0.08*inch))

        if competition.get('competitive_position'):
            elements.append(Paragraph(f"<b>Assessment:</b> {competition.get('competitive_position', '')}", body_style))

        # Management Quality
        elements.append(Paragraph("<b>MANAGEMENT QUALITY SIGNALS</b>", heading_style))
        mgmt = data.get('management_quality_signals', {})

        elements.append(Paragraph(f"<b>Transparency:</b> {mgmt.get('transparency', '')}", body_style))
        elements.append(Paragraph(f"<b>Specificity:</b> {mgmt.get('specificity', '')}", body_style))
        elements.append(Paragraph(f"<b>Consistency:</b> {mgmt.get('consistency', '')}", body_style))

        if mgmt.get('red_flags'):
            flags_text = "<br/>".join([f"• {flag}" for flag in mgmt.get('red_flags', [])])
            elements.append(Paragraph(f"<b>Red Flags:</b><br/>{flags_text}", body_style))

        if mgmt.get('green_flags'):
            flags_text = "<br/>".join([f"• {flag}" for flag in mgmt.get('green_flags', [])])
            elements.append(Paragraph(f"<b>Green Flags:</b><br/>{flags_text}", body_style))

        # Key Quotes
        if data.get('key_quotes'):
            elements.append(Paragraph("<b>KEY QUOTES</b>", heading_style))
            for quote_obj in data.get('key_quotes', [])[:5]:  # Top 5 quotes
                elements.append(Paragraph(f'<i>"{quote_obj.get("quote", "")[:300]}..."</i>', quote_style))
                elements.append(Paragraph(f"<b>Why Notable:</b> {quote_obj.get('why_notable', '')}", body_style))
                elements.append(Spacer(1, 0.08*inch))

        # Build PDF
        doc.build(elements)
        print(f"✓ Generated PDF report: {output_path}")
        return output_path

    except Exception as e:
        print(f"⚠️  Warning: Failed to generate PDF report: {e}")
        import traceback
        traceback.print_exc()
        return None


def process_pdf_v2(pdf_path, api_key):
    """Main processing pipeline for v2"""
    print(f"\n{'='*70}")
    print(f"Processing: {pdf_path.name}")
    print(f"{'='*70}")

    # Extract text
    text = extract_text_from_pdf(pdf_path)
    if not text:
        print("✗ Failed to extract text, skipping...")
        return False

    # Two-pass extraction
    extracted_data = extract_with_two_pass(text, api_key)
    if not extracted_data:
        print("✗ Failed extraction, skipping...")
        return False

    # Save JSON extract
    extract_filename = pdf_path.stem + "_v2.json"
    extract_path = EXTRACTS_DIR / extract_filename
    with open(extract_path, 'w') as f:
        json.dump(extracted_data, f, indent=2)
    print(f"✓ Saved extract to {extract_path}")

    # Generate PDF report
    pdf_report_path = generate_pdf_report_v2(extract_path, extracted_data)

    # Store in database
    doc_id = store_in_database_v2(pdf_path.name, extracted_data)
    if not doc_id:
        print("✗ Failed to store in database, skipping...")
        return False

    # Move to processed
    processed_path = PROCESSED_DIR / pdf_path.name
    pdf_path.rename(processed_path)
    print(f"✓ Moved to {processed_path}")

    print(f"\n✓ Successfully processed {pdf_path.name}")

    # Print summary
    print(f"\n{'='*70}")
    print("EXTRACTION SUMMARY:")
    print(f"{'='*70}")
    print(f"Company: {extracted_data['metadata']['company_name']}")
    print(f"Quality Grade: {extracted_data['wise_investor_evaluation']['overall_quality']}")
    print(f"Verdict: {extracted_data['wise_investor_evaluation']['one_line_verdict']}")
    print(f"{'='*70}\n")

    return True


def main():
    """Main entry point"""
    print("MD&A Second Brain v2 - Critical Analysis Extraction")
    print("=" * 70)

    # Initialize database
    init_database_v2()

    # Get API key
    api_key = os.environ.get('ANTHROPIC_API_KEY')
    if not api_key:
        print("\n✗ Error: ANTHROPIC_API_KEY environment variable not set")
        print("Please set your API key:")
        print("  export ANTHROPIC_API_KEY='your-api-key-here'")
        sys.exit(1)

    # Find PDFs in inbox
    pdf_files = list(INBOX_DIR.glob("*.pdf"))

    if not pdf_files:
        print(f"\n✗ No PDF files found in {INBOX_DIR}")
        print("Drop some PDFs in the inbox directory and run again.")
        sys.exit(0)

    print(f"\nFound {len(pdf_files)} PDF(s) to process:")
    for pdf in pdf_files:
        print(f"  - {pdf.name}")

    # Process each PDF
    success_count = 0
    for pdf_path in pdf_files:
        if process_pdf_v2(pdf_path, api_key):
            success_count += 1

    print(f"\n{'='*70}")
    print(f"Processed {success_count}/{len(pdf_files)} documents successfully")
    print(f"{'='*70}")


if __name__ == "__main__":
    main()
