#!/usr/bin/env python3
"""
Generate a readable PDF report from extracted JSON data
"""

import json
import sys
from pathlib import Path
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from reportlab.lib.colors import HexColor


BASE_DIR = Path(__file__).parent
EXTRACTS_DIR = BASE_DIR / "extracts"


def create_report(json_path, output_path):
    """Generate a PDF report from JSON extract"""

    # Load JSON data
    with open(json_path, 'r') as f:
        data = json.load(f)

    # Create PDF
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=letter,
        rightMargin=0.75*inch,
        leftMargin=0.75*inch,
        topMargin=0.75*inch,
        bottomMargin=0.75*inch
    )

    # Container for the 'Flowable' objects
    elements = []

    # Define styles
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
    if metadata.get('ticker'):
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
    print(f"Report generated: {output_path}")


def main():
    """Generate reports for all JSON files in extracts directory"""

    if len(sys.argv) > 1:
        # Generate for specific file
        json_file = sys.argv[1]
        json_path = Path(json_file)
        if not json_path.exists():
            json_path = EXTRACTS_DIR / json_file

        if not json_path.exists():
            print(f"Error: File not found: {json_file}")
            sys.exit(1)

        output_path = json_path.parent / (json_path.stem + "_report.pdf")
        create_report(json_path, output_path)
    else:
        # Generate for all JSON files
        json_files = list(EXTRACTS_DIR.glob("*.json"))

        if not json_files:
            print(f"No JSON files found in {EXTRACTS_DIR}")
            sys.exit(0)

        print(f"Found {len(json_files)} extract(s) to convert:")
        for json_path in json_files:
            output_path = json_path.parent / (json_path.stem + "_report.pdf")
            print(f"  {json_path.name} -> {output_path.name}")
            create_report(json_path, output_path)

        print(f"\nGenerated {len(json_files)} report(s)")


if __name__ == "__main__":
    main()
