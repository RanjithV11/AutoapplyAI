import json
import os
import re
import socket
import time
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
import pandas as pd

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "documents"
REPORTS = ROOT / "reports"
DB_DIR = ROOT / "database"
CHECKPOINT = DB_DIR / "shortlist_checkpoint.json"
OUT_XLSX = REPORTS / "shortlisted_jobs.xlsx"

REPORTS.mkdir(exist_ok=True)
DB_DIR.mkdir(exist_ok=True)

load_dotenv(ROOT / ".env")
BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:31415/v1")
MODEL = os.getenv("MODEL", "auto")

# Set to None to scan ALL 284 pages (safe to Ctrl+C and resume anytime)
MAX_PAGES_PER_FILE = 15

def check_gateway():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(2)
        if s.connect_ex(("127.0.0.1", 31415)) != 0:
            raise SystemExit("FreeLLM gateway is not running on 127.0.0.1:31415. Start it first and re-run.")

client = OpenAI(base_url=BASE_URL, api_key=os.getenv("API_KEY"))

def split_pages(text: str):
    parts = re.split(r"(?=\n?--- PAGE \d+ ---\n)", text)
    return [p.strip() for p in parts if p.strip()]

def clean_json(raw: str):
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    return json.loads(raw)

def load_checkpoint():
    if CHECKPOINT.exists():
        return json.loads(CHECKPOINT.read_text(encoding="utf-8"))
    return {"done": [], "jobs": []}

def save_checkpoint(state):
    CHECKPOINT.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

def export_excel(jobs):
    if not jobs:
        print("No jobs to export yet.")
        return
    df = pd.DataFrame(jobs)
    for col in ["company", "role", "location", "experience", "priority", "track", "match_score", "reason", "apply_url", "hr_email", "source"]:
        if col not in df.columns:
            df[col] = ""
    df["apply_url"] = df["apply_url"].astype(str).apply(lambda u: u if u.startswith("http") else "")
    df["dedup_key"] = (
        df["company"].astype(str).str.lower().str.replace(r"[^a-z0-9]+", "", regex=True)
        + "|"
        + df["role"].astype(str).str.lower().str.replace(r"[^a-z0-9]+", "", regex=True)
    )
    df["has_url"] = df["apply_url"].str.startswith("http").astype(int)
    df = df.sort_values(by=["has_url", "match_score"], ascending=[False, False])
    df = df.drop_duplicates(subset=["dedup_key"], keep="first").drop(columns=["dedup_key", "has_url"])

    priority_order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "NOT_ELIGIBLE": 3}
    df["_rank"] = df["priority"].astype(str).str.upper().map(priority_order).fillna(4)
    df = df.sort_values(by=["_rank", "match_score"], ascending=[True, False]).drop(columns=["_rank"])
    df.to_excel(OUT_XLSX, index=False)
    print(f"\nExported {len(df)} unique jobs -> {OUT_XLSX}")
    print(df["priority"].value_counts().to_string())

def analyze_page(resume: str, source_name: str, page_text: str, page_num: int):
    prompt = f"""
Extract job openings from this single PDF page and match them honestly against the candidate resume.

CANDIDATE RESUME:
{resume}

RULES:
- Candidate: Hyderabad, India | Immediate joiner | B.Tech CSE (AI & ML) 2025 | ~1 yr Infosys Systems Engineer (ServiceNow, Linux/RHEL, Bash, Java/HSQL ops, SQL, RCA) + Python/Docker/ETL/AI projects.
- Prioritize Hyderabad and Remote India.
- priority: "HIGH" (strong Hyderabad/Remote fit), "MEDIUM" (good skill fit outside Hyd, stretch dev role, or Hyd BPO bridge), "LOW" (weak match), "NOT_ELIGIBLE" (strict 3+ yrs mandatory or strictly 2026+ only batch).
- track: "support_ops" (Linux/ServiceNow/SQL/Helpdesk/Tech Support/NOC/Functional Consultant), "dev_ai" (Python/Java/JS/AI/ML/Backend), "bridge_bpo" (Voice/Non-Voice/Customer Care), or "other".
- apply_url: ONLY exact http:// or https:// URLs from [HYPERLINKS ON PAGE ...] at the bottom of the page, otherwise "".

SOURCE: {source_name} (page {page_num})
CONTENT:
{page_text}

Return ONLY a valid JSON array (no extra text). Fields:
company, role, location, experience, priority, track, match_score (0-100), reason, apply_url, hr_email, source ("{source_name}").
If no real jobs appear, return [].
"""
    for attempt in range(2):
        try:
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
            )
            data = clean_json(resp.choices[0].message.content or "[]")
            return data if isinstance(data, list) else []
        except Exception as e:
            if attempt == 0:
                time.sleep(2)
            else:
                print(f"    [WARN] Skipped {source_name} p{page_num}: {e}")
    return []

def main():
    check_gateway()
    resume = (DOCS / "resume_extracted.txt").read_text(encoding="utf-8")
    state = load_checkpoint()
    done = set(state["done"])
    print(f"Resuming checkpoint: {len(done)} pages already done, {len(state['jobs'])} raw jobs saved.")

    try:
        for fname in ["jobs_all_india_extracted.txt", "walkins_extracted.txt"]:
            pages = split_pages((DOCS / fname).read_text(encoding="utf-8"))
            limit = pages[:MAX_PAGES_PER_FILE] if MAX_PAGES_PER_FILE else pages
            print(f"\nScanning {fname}: {len(limit)} of {len(pages)} pages")
            for idx, page_text in enumerate(limit, start=1):
                key = f"{fname}:{idx}"
                if key in done:
                    continue
                if len(page_text) < 200 or "http" not in page_text:
                    state["done"].append(key)
                    done.add(key)
                    save_checkpoint(state)
                    continue
                print(f"  Page {idx}/{len(limit)}...")
                jobs = analyze_page(resume, fname, page_text, idx)
                print(f"    -> {len(jobs)} jobs")
                state["jobs"].extend(jobs)
                state["done"].append(key)
                done.add(key)
                save_checkpoint(state)
                time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nPaused! Progress saved in checkpoint.")
    finally:
        export_excel(state["jobs"])

if __name__ == "__main__":
    main()
