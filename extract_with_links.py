import pymupdf
from pathlib import Path

DOCS = Path(__file__).resolve().parent / "documents"
JOB_PDFS = {
    "jobs_all_india_extracted.txt": "Fresher_Jobs_All_India_-_IT_and_Non-IT_-_Dec_2026.pdf",
    "walkins_extracted.txt": "Walk-ins and Job Openings from 18 Dec 2026 - IT and Non-IT.pdf",
}

for out_name, pdf_name in JOB_PDFS.items():
    pdf_path = DOCS / pdf_name
    out_lines = []
    link_count = 0
    with pymupdf.open(pdf_path) as doc:
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text").strip()
            out_lines.append(f"\n--- PAGE {i} ---\n{text}")
            page_links = []
            for link in page.get_links():
                uri = link.get("uri")
                if not uri:
                    continue
                rect = link.get("from")
                anchor = page.get_text("text", clip=rect).strip().replace("\n", " ") if rect else ""
                label = anchor if anchor else "Link"
                page_links.append(f"- {label}: {uri}")
                link_count += 1
            if page_links:
                out_lines.append(f"\n[HYPERLINKS ON PAGE {i}]\n" + "\n".join(page_links))
    (DOCS / out_name).write_text("\n".join(out_lines), encoding="utf-8")
    print(f"Updated {out_name}: {link_count} hyperlinks preserved")
