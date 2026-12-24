"""Build the two PDF manuals from the HTML files (needs: pip install weasyprint).

    python docs/manual/tools/build_pdf.py
"""
import os
import sys

from weasyprint import HTML

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BOOKS = {"manual_operator.html": "HanLaser_Manual_Operator_TH.pdf",
         "manual_engineer.html": "HanLaser_Manual_Engineer_TH.pdf"}

for src, out in BOOKS.items():
    if os.path.exists(os.path.join(HERE, src)):
        HTML(os.path.join(HERE, src), base_url=HERE).write_pdf(os.path.join(HERE, out))
        print("built", out)
