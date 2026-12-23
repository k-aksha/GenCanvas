"""Makes sample/fennel-rowe-report.pdf: an invented company, used for tests and demos."""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

S = getSampleStyleSheet()
STYLE = TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")])
p = lambda t, s="BodyText": Paragraph(t, S[s])


def table(title, rows):
    t = Table(rows)
    t.setStyle(STYLE)
    return [p(title, "Heading3"), t, Spacer(1, 16)]


def build(out: Path):
    body = [
        p("Fennel &amp; Rowe Ltd: Annual Report 2025", "Title"),
        p("Fennel &amp; Rowe is an invented company. Revenue in 2025 was $1,240,000, up 8% on 2024."),
        *table("Monthly revenue 2025", [["Month", "Revenue"], ["Jan", "$84,000"], ["Feb", "$88,500"], ["Mar", "$97,200"], ["Apr", "$94,100"],
               ["May", "$103,000"], ["Jun", "$108,300"], ["Jul", "$101,400"], ["Aug", "$99,800"], ["Sep", "$110,900"], ["Oct", "$114,600"],
               ["Nov", "$116,200"], ["Dec", "$122,000"], ["Total", "$1,240,000"]]),
        *table("Sales by region", [["Region", "2024", "2025"], ["North", "$310,000", "$352,000"], ["South", "$268,000", "$241,000"],
               ["East", "$355,000", "$402,000"], ["West", "$215,000", "$245,000"]]),
        PageBreak(),
        *table("Operating costs 2025", [["Category", "Amount"], ["Salaries", "$565,000"], ["Rent", "$148,000"], ["Software", "$96,000"], ["Travel", "$41,000"],
               ["Total", "$850,000"]]),
        *table("Revenue and margin by quarter", [["Measure", "Q1", "Q2", "Q3", "Q4"], ["Revenue", "$269,700", "$305,400", "$312,100", "$352,800"],
               ["Margin", "28%", "31%", "30%", "35%"]]),
        *table("Overdue invoices", [["Invoice", "Customer", "Amount", "Days late"], ["INV-104", "Acme", "$2,400", "12"], ["INV-109", "Bolt", "$860", "5"],
               ["INV-113", "Corex", "$5,150", "31"]]),
        PageBreak(),
        p("Leave policy", "Heading2"),
        p("Employees may carry over up to 5 unused days of annual leave. Carried days must be used by 31 March of the following year, or they are lost."),
        p("Supplier contract: Bolt", "Heading2"),
        p("The contract with Bolt renews automatically on 1 February each year unless either party gives 60 days written notice."),
    ]
    SimpleDocTemplate(str(out), pagesize=A4, title="Fennel & Rowe Annual Report 2025").build(body)


def build_operations(out: Path):
    body = [
        p("Fennel &amp; Rowe Ltd: Operations Review 2025", "Title"),
        *table("Support calls by day and hour", [["Day", "9am", "10am", "11am", "1pm", "2pm", "3pm", "4pm"], ["Monday", "42", "58", "61", "31", "28", "25", "19"], ["Tuesday", "35", "49", "52", "28", "24", "22", "15"],
               ["Wednesday", "38", "61", "57", "33", "30", "27", "21"], ["Thursday", "29", "44", "46", "26", "21", "18", "14"], ["Friday", "24", "31", "36", "17", "15", "11", "8"]]),
        *table("Supplier scores out of 5", [["Area", "Acme", "Bolt"], ["Quality", "4.5", "3.5"], ["Price", "3.0", "4.5"], ["Delivery", "4.0", "3.0"], ["Support", "3.5", "4.0"], ["Safety", "4.5", "3.5"]]),
        *table("Goals 2025", [["Goal", "Actual", "Target"], ["On-time delivery", "91%", "95%"], ["Customer satisfaction", "84%", "80%"], ["Orders shipped", "1,240", "1,500"]]),
    ]
    SimpleDocTemplate(str(out), pagesize=A4, title="Fennel & Rowe Operations Review 2025").build(body)


if __name__ == "__main__":
    build(Path(__file__).parent / "fennel-rowe-report.pdf")
    build_operations(Path(__file__).parent / "fennel-rowe-operations.pdf")
