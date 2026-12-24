import sys
from fpdf import FPDF
from pathlib import Path

class PDF(FPDF):
    def header(self):
        self.set_font('Helvetica', 'B', 10)
        self.cell(0, 8, 'EXECUTE SOFTWARE - CONFIDENTIAL', align='C')
        self.ln(12)

    def footer(self):
        self.set_y(-15)
        self.set_font('Helvetica', 'I', 8)
        self.cell(0, 10, f'Page {self.page_no()}/{{nb}}', align='C')

    def write_line(self, text, style='', size=11, indent=0):
        self.set_font('Helvetica', style, size)
        w = self.w - self.l_margin - self.r_margin - indent
        if indent:
            self.set_x(self.l_margin + indent)
        self.multi_cell(w, size * 0.55, text)
        self.set_x(self.l_margin)

def md_to_pdf(md_path, pdf_path):
    text = Path(md_path).read_text(encoding='utf-8')
    pdf = PDF()
    pdf.alias_nb_pages()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.set_font('Helvetica', '', 11)

    lines = text.split('\n')
    for line in lines:
        stripped = line.strip()

        if not stripped:
            pdf.ln(4)
            continue

        if stripped.startswith('# ') and not stripped.startswith('## '):
            pdf.write_line(stripped[2:], 'B', 18)
            pdf.ln(3)

        elif stripped.startswith('## '):
            pdf.write_line(stripped[3:], 'B', 14)
            pdf.ln(2)

        elif stripped.startswith('### '):
            pdf.write_line(stripped[4:], 'B', 12)
            pdf.ln(1)

        elif stripped in ('---', '___', '***'):
            pdf.ln(2)
            y = pdf.get_y()
            pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
            pdf.ln(4)

        elif stripped.startswith('**') and stripped.endswith('**') and len(stripped) > 4:
            pdf.write_line(stripped.strip('*'), 'B', 11)
            pdf.ln(2)

        elif re.match(r'^\([a-e]\)', stripped):
            pdf.write_line(stripped, indent=10)

        elif stripped.startswith('- ') or stripped.startswith('* '):
            pdf.write_line(stripped, indent=10)

        elif re.match(r'^\[\w+\]:', stripped):
            continue

        else:
            pdf.write_line(stripped)

    pdf.output(pdf_path)
    print(f'PDF generated: {pdf_path}')

if __name__ == '__main__':
    import re
    md_to_pdf(sys.argv[1], sys.argv[2])
