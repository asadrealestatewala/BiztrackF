import io
from datetime import datetime
from typing import Optional, Dict, Any, List
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch, mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, 
    Image, PageBreak, KeepTogether, Frame, PageTemplate, BaseDocTemplate
)
from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER, TA_JUSTIFY
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from sqlalchemy.orm import Session
import requests
from PIL import Image as PILImage
import base64
from ...core.currency import format_currency
from xml.sax.saxutils import escape

FRONTEND_COLORS = {
    'primary': '#1e40af',
    'primary_light': '#3b82f6',
    'secondary': '#6b7280',
    'accent': '#f3f4f6',
    'success': '#10b981',
    'warning': '#f59e0b',
    'danger': '#ef4444',
    'dark': '#1f2937',
    'light': '#f9fafb',
    'border': '#e5e7eb',
    'text_primary': '#111827',
    'text_secondary': '#6b7280',
    'white': '#ffffff',
    'black': '#000000'
}

def hex_to_rgb(hex_color: str) -> tuple:
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

def hex_to_color(hex_color: str):
    hex_color = hex_color.lstrip('#')
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return colors.Color(r/255.0, g/255.0, b/255.0)

PLACEHOLDER_PAYMENT_INSTRUCTIONS = "make all payments to your company name"


def _format_sort_code(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) == 6:
        return f"{digits[0:2]}-{digits[2:4]}-{digits[4:6]}"
    return value.strip()


def get_payment_footer_lines(footer_content: Optional[Dict[str, Any]]) -> List[str]:
    """Payment instructions and bank details for the invoice footer.

    Empty fields are left out. The old placeholder text "Make all payments to
    your company name" is replaced with the real company name.
    """
    fc = footer_content or {}
    lines: List[str] = []

    instructions = _clean(fc.get('payment_instructions'))
    if instructions.lower().rstrip('.') == PLACEHOLDER_PAYMENT_INSTRUCTIONS:
        payee = _clean(fc.get('bank_account_name')) or _clean(fc.get('company_name'))
        instructions = f"Make all payments to {payee}" if payee else ""
    if instructions:
        lines.append(f"Payment Instructions: {instructions}")

    first = []
    for label, key in (("Account Name", 'bank_account_name'), ("Bank", 'bank_name')):
        value = _clean(fc.get(key))
        if value:
            first.append(f"{label}: {value}")
    sort_code = _clean(fc.get('bank_sort_code'))
    if sort_code:
        first.append(f"Sort Code: {_format_sort_code(sort_code)}")
    account_no = _clean(fc.get('bank_account_number'))
    if account_no:
        first.append(f"Account No: {account_no}")

    second = []
    iban = _clean(fc.get('bank_iban'))
    if iban:
        second.append(f"IBAN: {iban.upper()}")
    swift = _clean(fc.get('bank_swift_bic'))
    if swift:
        second.append(f"SWIFT/BIC: {swift.upper()}")

    if first:
        lines.append("Bank Details: " + "   |   ".join(first))
    if second:
        lines.append(("" if first else "Bank Details: ") + "   |   ".join(second))
    return lines


def _draw_centered(canvas, text: str, y: float, font: str, size: float, max_width: float) -> None:
    while size > 6 and canvas.stringWidth(text, font, size) > max_width:
        size -= 0.5
    canvas.setFont(font, size)
    width = canvas.stringWidth(text, font, size)
    page_width = A4[0]
    canvas.drawString((page_width - width) / 2, y, text)


def draw_footer(canvas, doc, footer_content):
    page_width, page_height = A4

    footer_content = footer_content or {}

    footer_bg_color = footer_content.get('footer_background_color') or '#1e3a8a'
    if not footer_bg_color.startswith('#'):
        footer_bg_color = '#' + footer_bg_color
    box_bottom = 0.5*inch
    box_height = 2*inch
    canvas.setFillColor(hex_to_color(footer_bg_color))
    canvas.rect(0.5*inch, box_bottom, page_width - 1*inch, box_height, fill=1, stroke=0)

    canvas.setFillColor(colors.white)
    max_width = page_width - 1.4*inch

    thank_you = footer_content.get('thank_you_message') or 'Thank you for your business!'
    enquiry_msg = footer_content.get('enquiry_message') or 'Should you have any enquiries concerning this invoice,'
    contact_msg = footer_content.get('contact_message') or 'please contact us at your convenience.'

    lines = [(thank_you, 'Helvetica', 9), (enquiry_msg, 'Helvetica', 9), (contact_msg, 'Helvetica', 9)]
    payment_lines = get_payment_footer_lines(footer_content)
    for i, text in enumerate(payment_lines):
        font = 'Helvetica-Bold' if text.startswith('Bank Details') else 'Helvetica'
        lines.append((text, font, 8))

    # Lay the lines out from the top of the box, leaving room for "Powered by".
    top = box_bottom + box_height - 0.3*inch
    bottom = box_bottom + 0.35*inch
    step = min(0.3*inch, (top - bottom) / max(len(lines) - 1, 1))
    for i, (text, font, size) in enumerate(lines):
        _draw_centered(canvas, text, top - i*step, font, size, max_width)

    _draw_centered(canvas, "Powered by Biztrack.uk", box_bottom + 0.15*inch, 'Helvetica', 8, max_width)

def get_customization_colors(customization: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not customization:
        return {
            'primary': hex_to_color(FRONTEND_COLORS['primary']),
            'secondary': hex_to_color(FRONTEND_COLORS['secondary']),
            'accent': hex_to_color(FRONTEND_COLORS['accent']),
            'footer_bg': hex_to_color(FRONTEND_COLORS['primary']),
            'grid': hex_to_color(FRONTEND_COLORS['border']),
            'white': hex_to_color(FRONTEND_COLORS['white'])
        }
    
    return {
        'primary': hex_to_color(customization.get('primary_color', FRONTEND_COLORS['primary'])),
        'secondary': hex_to_color(customization.get('secondary_color', FRONTEND_COLORS['secondary'])),
        'accent': hex_to_color(customization.get('accent_color', FRONTEND_COLORS['accent'])),
        'footer_bg': hex_to_color(customization.get('footer_background_color', FRONTEND_COLORS['primary'])),
        'grid': hex_to_color(customization.get('grid_color', FRONTEND_COLORS['border'])),
        'white': hex_to_color(FRONTEND_COLORS['white'])
    }

def create_styles(colors: Dict[str, Any]) -> Dict[str, ParagraphStyle]:
    styles = getSampleStyleSheet()
    
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=18,
        textColor=colors['primary'],
        spaceAfter=8,
        alignment=TA_LEFT,
        fontName='Helvetica-Bold'
    )
    
    subtitle_style = ParagraphStyle(
        'CustomSubtitle',
        parent=styles['Heading2'],
        fontSize=12,
        textColor=colors['secondary'],
        spaceAfter=6,
        alignment=TA_LEFT,
        fontName='Helvetica'
    )
    
    header_style = ParagraphStyle(
        'CustomHeader',
        parent=styles['Heading3'],
        fontSize=10,
        textColor=colors['primary'],
        spaceAfter=4,
        alignment=TA_LEFT,
        fontName='Helvetica-Bold'
    )
    
    body_style = ParagraphStyle(
        'CustomBody',
        parent=styles['Normal'],
        fontSize=8,
        textColor=hex_to_color(FRONTEND_COLORS['text_primary']),
        spaceAfter=4,
        alignment=TA_LEFT,
        fontName='Helvetica'
    )
    
    small_style = ParagraphStyle(
        'CustomSmall',
        parent=styles['Normal'],
        fontSize=7,
        textColor=hex_to_color(FRONTEND_COLORS['text_secondary']),
        spaceAfter=3,
        alignment=TA_LEFT,
        fontName='Helvetica'
    )
    
    footer_style = ParagraphStyle(
        'CustomFooter',
        parent=styles['Normal'],
        fontSize=9,
        textColor=colors['white'],
        spaceAfter=3,
        alignment=TA_CENTER,
        fontName='Helvetica'
    )
    
    return {
        'title': title_style,
        'subtitle': subtitle_style,
        'header': header_style,
        'body': body_style,
        'small': small_style,
        'footer': footer_style
    }

def load_company_logo(logo_url: Optional[str]) -> Optional[Image]:
    if not logo_url:
        return None
    
    try:
        if logo_url.startswith('/static/'):
            # Handle local static files (backward compatibility)
            file_path = logo_url.replace('/static/', '')
            with open(file_path, 'rb') as f:
                img_data = io.BytesIO(f.read())
        else:
            # Handle S3 URLs and other external URLs
            print(f"Loading logo from URL: {logo_url}")  # Debug log
            response = requests.get(logo_url, timeout=10)
            response.raise_for_status()
            img_data = io.BytesIO(response.content)
        
        pil_img = PILImage.open(img_data)
        max_width, max_height = 200, 100
        pil_img.thumbnail((max_width, max_height), PILImage.Resampling.LANCZOS)
        
        # Save to a temporary file and use that
        import tempfile
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tmp_file:
            pil_img.save(tmp_file.name, format='PNG')
            return Image(tmp_file.name, width=min(pil_img.width, max_width), height=min(pil_img.height, max_height))
            
    except Exception as e:
        print(f"Error loading logo from {logo_url}: {str(e)}")  # Debug log
        return None

def create_invoice_header(invoice, customization: Optional[Dict[str, Any]], styles: Dict[str, ParagraphStyle], colors: Dict[str, tuple]) -> List:
    elements = []
    
    company_name = customization.get('company_name', 'Your Company') if customization else 'Your Company'
    company_address = customization.get('company_address', '') if customization else ''
    company_phone = customization.get('company_phone', '') if customization else ''
    company_email = customization.get('company_email', '') if customization else ''
    company_website = customization.get('company_website', '') if customization else ''
    
    logo_url = customization.get('company_logo_url') if customization else None
    if not logo_url:
        # Fall back to the workspace logo set in Settings.
        try:
            logo_url = getattr(getattr(invoice, 'tenant', None), 'logo_url', None)
        except Exception:
            logo_url = None
    logo = load_company_logo(logo_url)
    
    # Create header table
    header_data = []
    
    # Left side - Company info
    company_info = []
    if logo:
        company_info.append(logo)
        company_info.append(Spacer(1, 5))
    
    company_info.append(Paragraph(company_name, styles['title']))
    
    if company_address:
        company_info.append(Paragraph(company_address.replace('\n', '<br/>'), styles['body']))
    
    contact_info = []
    if company_phone:
        contact_info.append(f"Phone: {company_phone}")
    if company_email:
        contact_info.append(f"Email: {company_email}")
    if company_website:
        contact_info.append(f"Website: {company_website}")
    
    if contact_info:
        company_info.append(Paragraph('<br/>'.join(contact_info), styles['small']))
    
    # Right side - Invoice details
    invoice_info = [
        Paragraph("INVOICE", styles['title']),
        Spacer(1, 5),
        Paragraph(f"<b>Invoice #:</b> {invoice.invoiceNumber}", styles['body']),
        Paragraph(f"<b>Issue Date:</b> {invoice.issueDate.strftime('%B %d, %Y')}", styles['body']),
        Paragraph(f"<b>Due Date:</b> {invoice.dueDate.strftime('%B %d, %Y')}", styles['body']),
    ]
    
    if hasattr(invoice, 'orderNumber') and invoice.orderNumber:
        invoice_info.append(Paragraph(f"<b>Order #:</b> {invoice.orderNumber}", styles['body']))
    
    if hasattr(invoice, 'orderTime') and invoice.orderTime:
        invoice_info.append(Paragraph(f"<b>Order Time:</b> {invoice.orderTime.strftime('%B %d, %Y %I:%M %p')}", styles['body']))
    
    # Create header table
    header_table = Table([
        [company_info, invoice_info]
    ], colWidths=[4*inch, 3*inch])
    
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ALIGN', (0, 0), (0, 0), 'LEFT'),
        ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
    ]))
    
    elements.append(header_table)
    elements.append(Spacer(1, 5))
    
    return elements

def create_customer_section(invoice, styles: Dict[str, ParagraphStyle]) -> List:
    elements = []
    
    elements.append(Paragraph("Bill To:", styles['header']))
    
    customer_info = [
        invoice.customerName,
    ]
    
    if hasattr(invoice, 'customerEmail') and invoice.customerEmail:
        customer_info.append(f"Email: {invoice.customerEmail}")
    
    if hasattr(invoice, 'customerPhone') and invoice.customerPhone:
        customer_info.append(f"Phone: {invoice.customerPhone}")
    
    # Build complete billing address from customer data
    address_parts = []
    if hasattr(invoice, 'billingAddress') and invoice.billingAddress:
        address_parts.append(invoice.billingAddress)
    
    # Add city, state, postal code, country if available
    if hasattr(invoice, 'customerCity') and invoice.customerCity:
        address_parts.append(invoice.customerCity)
    if hasattr(invoice, 'customerState') and invoice.customerState:
        address_parts.append(invoice.customerState)
    if hasattr(invoice, 'customerPostalCode') and invoice.customerPostalCode:
        address_parts.append(invoice.customerPostalCode)
    if hasattr(invoice, 'customerCountry') and invoice.customerCountry:
        address_parts.append(invoice.customerCountry)
    
    if address_parts:
        customer_info.append(', '.join(address_parts))
    
    elements.append(Paragraph('<br/>'.join(customer_info), styles['body']))
    elements.append(Spacer(1, 5))
    
    return elements

VEHICLE_FIELDS = (
    # (label, keys to look for in job card vehicle_info / vehicle record)
    ("Registration", ("registration_number", "registration", "reg")),
    ("Make", ("make",)),
    ("Model", ("model",)),
    ("Year", ("year",)),
    ("Colour", ("color", "colour")),
    ("Mileage", ("mileage",)),
    ("VIN", ("vin",)),
    ("Engine No.", ("engine_number", "engine_no")),
)


def _clean(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.lower() in ("none", "null", "-") else text


def _format_mileage(value: str) -> str:
    """UK format: thousands separator and 'miles' when the value is a plain number."""
    raw = value.replace(",", "").strip()
    try:
        number = float(raw)
    except ValueError:
        return value
    if number.is_integer():
        return f"{int(number):,} miles"
    return f"{number:,.1f} miles"


def get_invoice_vehicle_details(invoice, db: Optional[Session]) -> Dict[str, str]:
    """Collect vehicle details for an invoice.

    Uses the linked job card's vehicle_info first (it reflects the vehicle at
    the time of the job, e.g. mileage), then fills any gaps from the
    workspace's vehicle record with the same registration. Empty fields are
    left out.
    """
    sources: List[Dict[str, Any]] = []
    reg = _clean(getattr(invoice, "vehicleReg", None))

    if db is not None:
        try:
            from ...config.job_card_models import JobCard
            job_card = None
            job_card_id = getattr(invoice, "jobCardId", None)
            if job_card_id:
                job_card = db.query(JobCard).filter(
                    JobCard.id == job_card_id,
                    JobCard.tenant_id == invoice.tenant_id,
                ).first()
            if job_card is None and getattr(invoice, "id", None):
                job_card = db.query(JobCard).filter(
                    JobCard.invoice_id == invoice.id,
                    JobCard.tenant_id == invoice.tenant_id,
                ).first()
            vi = getattr(job_card, "vehicle_info", None) if job_card else None
            if isinstance(vi, dict):
                sources.append(vi)
                if not reg:
                    reg = _clean(vi.get("registration_number"))
        except Exception:
            pass

        if reg:
            try:
                from sqlalchemy import func
                from ...config.vehicle_models import Vehicle
                norm = reg.replace(" ", "").upper()
                vehicle = db.query(Vehicle).filter(
                    Vehicle.tenant_id == invoice.tenant_id,
                    func.upper(func.replace(Vehicle.registration_number, " ", "")) == norm,
                ).order_by(Vehicle.is_active.desc(), Vehicle.updated_at.desc()).first()
                if vehicle is not None:
                    sources.append({
                        "registration_number": vehicle.registration_number,
                        "make": vehicle.make,
                        "model": vehicle.model,
                        "year": vehicle.year,
                        "color": vehicle.color,
                        "mileage": vehicle.mileage,
                        "vin": vehicle.vin,
                        "engine_number": vehicle.engine_number,
                    })
            except Exception:
                pass

    details: Dict[str, str] = {}
    for label, keys in VEHICLE_FIELDS:
        value = ""
        if label == "Registration" and reg:
            value = reg.upper()
        else:
            for src in sources:
                for key in keys:
                    value = _clean(src.get(key))
                    if value:
                        break
                if value:
                    break
        if not value:
            continue
        if label == "Mileage":
            value = _format_mileage(value)
        elif label in ("Registration", "VIN"):
            value = value.upper()
        details[label] = value
    return details


def create_vehicle_section(invoice, customization: Optional[Dict[str, Any]], styles: Dict[str, ParagraphStyle], db: Optional[Session] = None) -> List:
    elements = []

    if customization and not customization.get('show_vehicle_info', True):
        return elements

    details = get_invoice_vehicle_details(invoice, db)
    if not details:
        return elements

    elements.append(Paragraph("Vehicle Information", styles['header']))

    cells = [
        Paragraph(f"<b>{escape(label)}:</b> {escape(value)}", styles['body'])
        for label, value in details.items()
    ]
    rows = []
    for i in range(0, len(cells), 2):
        rows.append([cells[i], cells[i + 1] if i + 1 < len(cells) else ""])

    vehicle_table = Table(rows, colWidths=[3.5*inch, 3.5*inch])
    vehicle_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
    ]))
    elements.append(vehicle_table)
    elements.append(Spacer(1, 5))
    return elements

def create_items_table(invoice, styles: Dict[str, ParagraphStyle], colors: Dict[str, tuple], currency: str = "USD") -> List:
    elements = []
    
    has_items = hasattr(invoice, 'items') and invoice.items
    
    if not has_items:
        return elements
    
    elements.append(Paragraph("Items & Services", styles['header']))
    
    headers = ['Description', 'SKU', 'Qty', 'Sale Price', 'Discount', 'Total']
    table_data = [headers]
    for item in invoice.items:
        item_unit_price = item.get('salePrice') or item.get('unitPrice', 0)
        item_total = item['quantity'] * item_unit_price * (1 - item.get('discount', 0) / 100)

        # Include SKU if available from product selection
        sku = item.get('productSku', '') if item.get('productSku') else ''

        row = [
            item['description'],
            sku,
            f"{item['quantity']:.2f}",
            format_currency(item_unit_price, currency),
            f"{item.get('discount', 0):.1f}%",
            format_currency(item_total, currency)
        ]
        table_data.append(row)
    
    items_table = Table(table_data, colWidths=[2.5*inch, 1*inch, 0.7*inch, 0.9*inch, 0.7*inch, 1*inch])
    table_style = [
        ('BACKGROUND', (0, 0), (-1, 0), colors['primary']),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors['white']),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 8),
        ('ALIGN', (0, 0), (-1, 0), 'CENTER'),
        ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 7),
        ('ALIGN', (0, 1), (0, -1), 'LEFT'),
        ('ALIGN', (1, 1), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 1), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors['grid']),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors['white'], colors['accent']]),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]
    
    items_table.setStyle(TableStyle(table_style))
    elements.append(items_table)
    elements.append(Spacer(1, 5))
    
    return elements

def create_totals_section(invoice, styles: Dict[str, ParagraphStyle], colors: Dict[str, tuple], currency: str = "USD") -> List:
    elements = []
    
    subtotal = getattr(invoice, 'subtotal', 0) or 0
    labour_cost = getattr(invoice, 'labourCost', 0) or 0
    vat_rate = getattr(invoice, 'vatRate', 0) or 0
    tax_amount = getattr(invoice, 'taxAmount', 0) or 0
    total = getattr(invoice, 'total', 0) or 0
    
    totals_data = [
        ['Subtotal:', format_currency(subtotal, currency)],
    ]
    
    if labour_cost > 0:
        totals_data.append([f'Labour Cost:', format_currency(labour_cost, currency)])
    
    if vat_rate > 0 or tax_amount > 0:
        vat_label = f'VAT ({vat_rate * 100:.0f}%):' if vat_rate > 0 else 'VAT:'
        totals_data.append([vat_label, format_currency(tax_amount, currency)])
    
    totals_data.append(['TOTAL:', format_currency(total, currency)])
    
    totals_table = Table(totals_data, colWidths=[2*inch, 1.5*inch])
    
    totals_style = [
        ('FONTNAME', (0, 0), (-1, -2), 'Helvetica'),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEABOVE', (0, -1), (-1, -1), 1, colors['primary']),
        ('TOPPADDING', (0, -1), (-1, -1), 8),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 8),
    ]
    
    totals_table.setStyle(TableStyle(totals_style))
    
    totals_wrapper = Table([[totals_table]], colWidths=[7*inch])
    totals_wrapper.setStyle(TableStyle([
        ('ALIGN', (0, 0), (0, 0), 'RIGHT'),
    ]))
    
    elements.append(totals_wrapper)
    elements.append(Spacer(1, 5))
    
    return elements

def create_workshop_sections(invoice, customization: Optional[Dict[str, Any]], styles: Dict[str, ParagraphStyle]) -> List:
    return []

def create_notes_section(invoice, customization: Optional[Dict[str, Any]], styles: Dict[str, ParagraphStyle]) -> List:
    elements = []
    
    if not customization.get('show_comments_section', True):
        return elements
    
    if hasattr(invoice, 'notes') and invoice.notes:
        elements.append(Paragraph("Notes", styles['header']))
        elements.append(Paragraph(invoice.notes, styles['body']))
        elements.append(Spacer(1, 5))
    
    if hasattr(invoice, 'terms') and invoice.terms:
        elements.append(Paragraph("Terms & Conditions", styles['header']))
        elements.append(Paragraph(invoice.terms, styles['body']))
        elements.append(Spacer(1, 5))
    
    return elements

def create_footer(customization: Optional[Dict[str, Any]], styles: Dict[str, ParagraphStyle], colors: Dict[str, Any]) -> List:
    elements = []
    
    elements.append(Spacer(1, 5))
    
    footer_content = []
    
    thank_you = customization.get('thank_you_message', 'Thank you for your business!') if customization else 'Thank you for your business!'
    footer_content.append(Paragraph(thank_you, styles['footer']))
    
    enquiry_msg = customization.get('enquiry_message', 'Should you have any enquiries concerning this invoice,') if customization else 'Should you have any enquiries concerning this invoice,'
    contact_msg = customization.get('contact_message', 'please contact us at your convenience.') if customization else 'please contact us at your convenience.'
    
    footer_content.append(Paragraph(f"{enquiry_msg} {contact_msg}", styles['footer']))
    footer_content.append(Spacer(1, 4))
    
    for line in get_payment_footer_lines(customization):
        footer_content.append(Paragraph(escape(line), styles['footer']))

    if customization and customization.get('footer_text'):
        footer_content.append(Spacer(1, 4))
        footer_content.append(Paragraph(customization['footer_text'], styles['footer']))
    
    if customization and customization.get('show_contact_info_in_footer', True):
        contact_info = []
        if customization.get('company_phone'):
            contact_info.append(f"Phone: {customization['company_phone']}")
        if customization.get('company_email'):
            contact_info.append(f"Email: {customization['company_email']}")
        if customization.get('company_website'):
            contact_info.append(f"Website: {customization['company_website']}")
        
        if contact_info:
            footer_content.append(Spacer(1, 4))
            footer_content.append(Paragraph(" | ".join(contact_info), styles['footer']))
    
    footer_table = Table([[footer_content]], colWidths=[7*inch])
    footer_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors['footer_bg']),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 15),
        ('RIGHTPADDING', (0, 0), (-1, -1), 15),
        ('TOPPADDING', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
    ]))
    
    elements.append(footer_table)
    powered_style = ParagraphStyle(
        'PoweredBy', parent=styles['footer'], fontSize=8, alignment=TA_CENTER, spaceBefore=6
    )
    elements.append(Paragraph("Powered by Biztrack.uk", powered_style))
    
    return elements

def generate_modern_invoice_pdf(invoice, db: Session) -> bytes:
    try:
        from ...config.invoice_customization_models import InvoiceCustomization
        from ...config.database import get_subscription_by_tenant, get_plan_by_id
        
        customization_obj = db.query(InvoiceCustomization).filter(
            InvoiceCustomization.tenant_id == invoice.tenant_id,
            InvoiceCustomization.is_active == True
        ).first()
        
        subscription = get_subscription_by_tenant(str(invoice.tenant_id), db)
        plan_type = None
        if subscription:
            plan = get_plan_by_id(str(subscription.planId), db)
            if plan:
                plan_type = plan.planType
        
        customization = None
        if customization_obj:
            customization = {
                'company_name': customization_obj.company_name,
                'company_logo_url': customization_obj.company_logo_url,
                'company_address': customization_obj.company_address,
                'company_phone': customization_obj.company_phone,
                'company_email': customization_obj.company_email,
                'company_website': customization_obj.company_website,
                'bank_account_name': getattr(customization_obj, 'bank_account_name', None),
                'bank_name': getattr(customization_obj, 'bank_name', None),
                'bank_sort_code': customization_obj.bank_sort_code,
                'bank_account_number': customization_obj.bank_account_number,
                'bank_iban': getattr(customization_obj, 'bank_iban', None),
                'bank_swift_bic': getattr(customization_obj, 'bank_swift_bic', None),
                'payment_instructions': customization_obj.payment_instructions,
                'primary_color': customization_obj.primary_color,
                'secondary_color': customization_obj.secondary_color,
                'accent_color': customization_obj.accent_color,
                'show_vehicle_info': customization_obj.show_vehicle_info,
                'show_parts_section': customization_obj.show_parts_section,
                'show_labour_section': customization_obj.show_labour_section,
                'show_comments_section': customization_obj.show_comments_section,
                'footer_text': customization_obj.footer_text,
                'show_contact_info_in_footer': customization_obj.show_contact_info_in_footer,
                'footer_background_color': customization_obj.footer_background_color,
                'grid_color': customization_obj.grid_color,
                'default_currency': getattr(customization_obj, 'default_currency', 'USD'),
                'thank_you_message': customization_obj.thank_you_message,
                'enquiry_message': customization_obj.enquiry_message,
                'contact_message': customization_obj.contact_message,
                'default_payment_instructions': customization_obj.default_payment_instructions,
            }
        
        
        colors = get_customization_colors(customization)
        
        styles = create_styles(colors)
        
        # Get currency from customization or default to USD
        currency = customization.get('default_currency', 'USD') if customization else 'USD'
        
        buffer = io.BytesIO()
        
        def on_page(canvas, doc):
            draw_footer(canvas, doc, customization)
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=0.5*inch,
            leftMargin=0.5*inch,
            topMargin=0.5*inch,
            bottomMargin=2.5*inch
        )
        
        story = []
        
        story.extend(create_invoice_header(invoice, customization, styles, colors))
        
        story.extend(create_customer_section(invoice, styles))
        
        if plan_type == 'healthcare':
            story.extend([])
        else:
            story.extend(create_vehicle_section(invoice, customization, styles, db))
        
        story.extend(create_items_table(invoice, styles, colors, currency))
        
        story.extend(create_workshop_sections(invoice, customization, styles))
        
        story.extend(create_notes_section(invoice, customization, styles))
        
        story.extend(create_totals_section(invoice, styles, colors, currency))
        
        doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
        
        pdf_bytes = buffer.getvalue()
        buffer.close()
        
        return pdf_bytes
        
    except Exception as e:
        raise ValueError(f"Failed to generate invoice PDF: {str(e)}")


def generate_delivery_note_pdf(delivery_note, invoice, db: Session) -> bytes:
    try:
        from ...config.invoice_customization_models import InvoiceCustomization
        customization_obj = db.query(InvoiceCustomization).filter(
            InvoiceCustomization.tenant_id == invoice.tenant_id,
            InvoiceCustomization.is_active == True
        ).first()
        customization = None
        if customization_obj:
            customization = {
                'company_name': customization_obj.company_name,
                'company_address': customization_obj.company_address,
                'company_phone': customization_obj.company_phone,
                'company_email': customization_obj.company_email,
            }
        company_name = (customization or {}).get('company_name', 'Company')
        company_address = (customization or {}).get('company_address', '')
        company_phone = (customization or {}).get('company_phone', '')
        company_email = (customization or {}).get('company_email', '')
        customer_type = 'cash'
        try:
            from ...api.v1.crm.customers.logic import get_customer_by_id
            if invoice.customerId:
                customer = get_customer_by_id(db, invoice.customerId, str(invoice.tenant_id))
                if customer and getattr(customer, 'paymentTerms', None):
                    customer_type = (customer.paymentTerms or 'cash').lower()
                elif customer and getattr(customer, 'customerType', None):
                    customer_type = (customer.customerType or 'individual').lower()
        except Exception:
            pass
        delivery_date = delivery_note.created_at if hasattr(delivery_note, 'created_at') and delivery_note.created_at else datetime.now()
        if hasattr(delivery_date, 'strftime'):
            delivery_date_str = delivery_date.strftime('%d/%m/%Y')
        else:
            delivery_date_str = str(delivery_date)[:10]
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=0.5*inch,
            leftMargin=0.5*inch,
            topMargin=0.5*inch,
            bottomMargin=0.75*inch
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            'DeliveryTitle', parent=styles['Heading1'], fontSize=14, textColor=hex_to_color(FRONTEND_COLORS['primary']), alignment=TA_LEFT, fontName='Helvetica-Bold'
        )
        body_style = ParagraphStyle(
            'DeliveryBody', parent=styles['Normal'], fontSize=9, textColor=hex_to_color(FRONTEND_COLORS['text_primary']), fontName='Helvetica'
        )
        small_style = ParagraphStyle(
            'DeliverySmall', parent=styles['Normal'], fontSize=8, textColor=hex_to_color(FRONTEND_COLORS['text_secondary']), fontName='Helvetica'
        )
        story = []
        story.append(Paragraph(company_name, title_style))
        if company_address:
            story.append(Paragraph(company_address.replace('\n', '<br/>'), small_style))
        contact_parts = []
        if company_phone:
            contact_parts.append(f"T: {company_phone}")
        if company_email:
            contact_parts.append(f"E: {company_email}")
        if contact_parts:
            story.append(Paragraph(' | '.join(contact_parts), small_style))
        story.append(Spacer(1, 10))
        story.append(Paragraph("Customer :", body_style))
        customer_lines = [invoice.customerName or '']
        if getattr(invoice, 'billingAddress', None) and invoice.billingAddress:
            customer_lines.append(invoice.billingAddress)
        if getattr(invoice, 'customerCity', None) and invoice.customerCity:
            customer_lines.append(invoice.customerCity)
        story.append(Paragraph('<br/>'.join(customer_lines), body_style))
        story.append(Spacer(1, 8))
        story.append(Paragraph("DELIVERY NOTE", title_style))
        story.append(Spacer(1, 6))
        meta_data = [
            f"Date: {delivery_date_str}",
            f"Invoice No: {invoice.invoiceNumber}",
            f"Customer type: {customer_type}",
        ]
        story.append(Paragraph('<br/>'.join(meta_data), small_style))
        story.append(Spacer(1, 8))
        items = getattr(invoice, 'items', None) or []
        if isinstance(items, str):
            import json
            try:
                items = json.loads(items)
            except Exception:
                items = []
        table_data = [['Qty', 'Product']]
        total_qty = 0
        for item in items:
            if isinstance(item, dict):
                qty = float(item.get('quantity', 0))
                desc = item.get('description', '')
            else:
                qty = float(getattr(item, 'quantity', 0))
                desc = getattr(item, 'description', '')
            total_qty += qty
            table_data.append([str(int(qty) if qty == int(qty) else qty), desc])
        if table_data:
            items_table = Table(table_data, colWidths=[0.8*inch, 4.5*inch])
            items_table.setStyle(TableStyle([
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('GRID', (0, 0), (-1, -1), 0.5, hex_to_color(FRONTEND_COLORS['border'])),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(items_table)
        story.append(Spacer(1, 6))
        num_items = len(table_data) - 1
        story.append(Paragraph(f"{int(total_qty)} &nbsp;&nbsp;&nbsp; {num_items} Items", body_style))
        story.append(Spacer(1, 12))
        story.append(Paragraph("Powered by www.Biztrack.uk", small_style))
        doc.build(story)
        pdf_bytes = buffer.getvalue()
        buffer.close()
        return pdf_bytes
    except Exception as e:
        raise ValueError(f"Failed to generate delivery note PDF: {str(e)}")
