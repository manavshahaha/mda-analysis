#!/usr/bin/env python3
"""
MD&A Second Brain - Search Tool
Query the knowledge base for insights, companies, themes, and more
"""

import sys
import sqlite3
import argparse
import json
from pathlib import Path
from datetime import datetime


# Configuration
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "brain.db"


def format_insight(row):
    """Format an insight row for display"""
    company, period, insight, category, quote = row
    output = []
    output.append(f"\n[{company} - {period}]")
    output.append(f"Category: {category}")
    output.append(f"Insight: {insight}")
    if quote:
        output.append(f"Quote: \"{quote[:200]}...\"" if len(quote) > 200 else f"Quote: \"{quote}\"")
    return "\n".join(output)


def format_document(row):
    """Format a document row for display"""
    company, ticker, doc_type, period, sector = row
    ticker_str = f"({ticker})" if ticker else ""
    return f"  • {company} {ticker_str} - {doc_type} - {period} - Sector: {sector}"


def search_by_company(company_name):
    """Search all insights for a specific company"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Find documents matching company name (case-insensitive partial match)
    cursor.execute("""
        SELECT d.id, d.company_name, d.period, i.insight, i.category, i.source_quote
        FROM documents d
        JOIN insights i ON d.id = i.document_id
        WHERE d.company_name LIKE ?
        ORDER BY d.period DESC, i.category
    """, (f"%{company_name}%",))

    results = cursor.fetchall()
    conn.close()

    if not results:
        print(f"No insights found for company matching '{company_name}'")
        return

    print(f"\nFound {len(results)} insights for '{company_name}':")
    print("=" * 80)

    for row in results:
        print(format_insight(row[1:]))

    print("\n" + "=" * 80)


def search_by_sector(sector):
    """Search all insights for companies in a specific sector"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT d.company_name, d.period, i.insight, i.category, i.source_quote
        FROM documents d
        JOIN insights i ON d.id = i.document_id
        WHERE d.sector LIKE ?
        ORDER BY d.company_name, d.period DESC
    """, (f"%{sector}%",))

    results = cursor.fetchall()
    conn.close()

    if not results:
        print(f"No insights found for sector matching '{sector}'")
        return

    print(f"\nFound {len(results)} insights for sector '{sector}':")
    print("=" * 80)

    for row in results:
        print(format_insight(row))

    print("\n" + "=" * 80)


def search_by_theme(theme):
    """Full-text search across insights using FTS"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Use FTS for searching
    cursor.execute("""
        SELECT d.company_name, d.period, i.insight, i.category, i.source_quote
        FROM insights_fts fts
        JOIN insights i ON fts.rowid = i.id
        JOIN documents d ON i.document_id = d.id
        WHERE insights_fts MATCH ?
        ORDER BY rank
    """, (theme,))

    results = cursor.fetchall()

    # Also search in themes table
    cursor.execute("""
        SELECT d.company_name, d.period, i.insight, i.category, i.source_quote
        FROM documents d
        JOIN document_themes dt ON d.id = dt.document_id
        JOIN themes t ON dt.theme_id = t.id
        JOIN insights i ON d.id = i.document_id
        WHERE t.theme LIKE ?
    """, (f"%{theme}%",))

    theme_results = cursor.fetchall()
    conn.close()

    # Combine and deduplicate
    all_results = list(results) + [r for r in theme_results if r not in results]

    if not all_results:
        print(f"No insights found matching theme '{theme}'")
        return

    print(f"\nFound {len(all_results)} insights matching theme '{theme}':")
    print("=" * 80)

    for row in all_results:
        print(format_insight(row))

    print("\n" + "=" * 80)


def search_by_category(category):
    """Search insights by category"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT d.company_name, d.period, i.insight, i.category, i.source_quote
        FROM documents d
        JOIN insights i ON d.id = i.document_id
        WHERE i.category = ?
        ORDER BY d.company_name, d.period DESC
    """, (category,))

    results = cursor.fetchall()
    conn.close()

    if not results:
        print(f"No insights found for category '{category}'")
        return

    print(f"\nFound {len(results)} insights in category '{category}':")
    print("=" * 80)

    for row in results:
        print(format_insight(row))

    print("\n" + "=" * 80)


def list_companies():
    """List all companies in the database"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT company_name, ticker, document_type, period, sector
        FROM documents
        ORDER BY company_name, period DESC
    """)

    results = cursor.fetchall()
    conn.close()

    if not results:
        print("No documents in database yet")
        return

    print(f"\nCompanies in database ({len(results)} documents):")
    print("=" * 80)

    for row in results:
        print(format_document(row))

    print("\n" + "=" * 80)


def list_themes():
    """List all themes in the database"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        SELECT t.theme, COUNT(dt.document_id) as doc_count
        FROM themes t
        LEFT JOIN document_themes dt ON t.id = dt.theme_id
        GROUP BY t.theme
        ORDER BY doc_count DESC, t.theme
    """)

    results = cursor.fetchall()
    conn.close()

    if not results:
        print("No themes in database yet")
        return

    print(f"\nThemes in database:")
    print("=" * 80)

    for theme, count in results:
        print(f"  • {theme} ({count} documents)")

    print("\n" + "=" * 80)


def show_document_detail(company_name):
    """Show full details for a specific document"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    # Get document metadata
    cursor.execute("""
        SELECT id, company_name, ticker, document_type, period, sector, processed_date
        FROM documents
        WHERE company_name LIKE ?
        ORDER BY period DESC
        LIMIT 1
    """, (f"%{company_name}%",))

    doc = cursor.fetchone()

    if not doc:
        print(f"No document found for '{company_name}'")
        conn.close()
        return

    doc_id, company, ticker, doc_type, period, sector, processed = doc

    print("\n" + "=" * 80)
    print(f"DOCUMENT DETAILS: {company}")
    print("=" * 80)
    print(f"Ticker: {ticker}")
    print(f"Type: {doc_type}")
    print(f"Period: {period}")
    print(f"Sector: {sector}")
    print(f"Processed: {processed}")

    # Get business summary
    cursor.execute("""
        SELECT model, segments, moat
        FROM business_summary
        WHERE document_id = ?
    """, (doc_id,))

    summary = cursor.fetchone()
    if summary:
        model, segments, moat = summary
        print(f"\n--- Business Summary ---")
        print(f"Model: {model}")
        if segments:
            seg_list = json.loads(segments)
            print(f"Segments: {', '.join(seg_list)}")
        print(f"Moat: {moat}")

    # Get insights
    cursor.execute("""
        SELECT insight, category, source_quote
        FROM insights
        WHERE document_id = ?
        ORDER BY category
    """, (doc_id,))

    insights = cursor.fetchall()
    if insights:
        print(f"\n--- Insights ({len(insights)}) ---")
        for insight, category, quote in insights:
            print(f"\n[{category}] {insight}")
            if quote:
                print(f"  Quote: \"{quote[:150]}...\"" if len(quote) > 150 else f"  Quote: \"{quote}\"")

    # Get data points
    cursor.execute("""
        SELECT fact, context
        FROM data_points
        WHERE document_id = ?
    """, (doc_id,))

    data_points = cursor.fetchall()
    if data_points:
        print(f"\n--- Data Points ({len(data_points)}) ---")
        for fact, context in data_points:
            print(f"  • {fact}")
            if context:
                print(f"    Context: {context}")

    # Get management tone
    cursor.execute("""
        SELECT overall, notable_framing
        FROM management_tone
        WHERE document_id = ?
    """, (doc_id,))

    tone = cursor.fetchone()
    if tone:
        overall, framing = tone
        print(f"\n--- Management Tone ---")
        print(f"Overall: {overall}")
        if framing:
            print(f"Notable Framing: {framing}")

    # Get themes
    cursor.execute("""
        SELECT t.theme
        FROM themes t
        JOIN document_themes dt ON t.id = dt.theme_id
        WHERE dt.document_id = ?
    """, (doc_id,))

    themes = [row[0] for row in cursor.fetchall()]
    if themes:
        print(f"\n--- Themes ---")
        print(f"{', '.join(themes)}")

    print("\n" + "=" * 80)
    conn.close()


def main():
    """Main entry point"""
    parser = argparse.ArgumentParser(
        description="MD&A Second Brain - Search your knowledge base",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python search.py --company "Reliance"
  python search.py --sector "logistics"
  python search.py --theme "rural demand"
  python search.py --category "risk"
  python search.py --list
  python search.py --themes
  python search.py --detail "Reliance"
        """
    )

    parser.add_argument('--company', help='Search by company name')
    parser.add_argument('--sector', help='Search by sector')
    parser.add_argument('--theme', help='Full-text search across insights and themes')
    parser.add_argument('--category', help='Search by insight category (strategy|competitive|risk|opportunity|market_trend|operational)')
    parser.add_argument('--list', action='store_true', help='List all companies in database')
    parser.add_argument('--themes', action='store_true', help='List all themes in database')
    parser.add_argument('--detail', help='Show full details for a specific company')

    args = parser.parse_args()

    # Check if database exists
    if not DB_PATH.exists():
        print(f"Error: Database not found at {DB_PATH}")
        print("Run extract.py first to process some documents.")
        sys.exit(1)

    # Handle commands
    if args.list:
        list_companies()
    elif args.themes:
        list_themes()
    elif args.detail:
        show_document_detail(args.detail)
    elif args.company:
        search_by_company(args.company)
    elif args.sector:
        search_by_sector(args.sector)
    elif args.theme:
        search_by_theme(args.theme)
    elif args.category:
        search_by_category(args.category)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
