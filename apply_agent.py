import json
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
import pandas as pd
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "documents"
REPORTS = ROOT / "reports"
DB_PATH = ROOT / "database" / "applications.db"
PROFILE_DIR = ROOT / "browser_profile"
RESUME_PDF = DOCS / "Ranjith_Vemula (2).pdf"
SHORTLIST_XLSX = REPORTS / "shortlisted_jobs.xlsx"
TRACKER_XLSX = REPORTS / "application_tracker.xlsx"

DB_PATH.parent.mkdir(exist_ok=True)
PROFILE_DIR.mkdir(exist_ok=True)
REPORTS.mkdir(exist_ok=True)

load_dotenv(ROOT / ".env")
client = OpenAI(base_url=os.getenv("BASE_URL"), api_key=os.getenv("API_KEY"))
MODEL = os.getenv("MODEL", "auto")

MAX_JOBS_PER_RUN = 3

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS applications (
            apply_url TEXT PRIMARY KEY,
            company TEXT,
            role TEXT,
            location TEXT,
            priority TEXT,
            match_score INTEGER,
            status TEXT,
            notes TEXT,
            updated_at TEXT
        )
    """)
    conn.commit()
    return conn

def get_seen_urls(conn):
    return {r[0] for r in conn.execute("SELECT apply_url FROM applications").fetchall()}

def save_status(conn, job, status, notes=""):
    conn.execute("""
        INSERT OR REPLACE INTO applications
        (apply_url, company, role, location, priority, match_score, status, notes, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        job["apply_url"],
        job.get("company", ""),
        job.get("role", ""),
        job.get("location", ""),
        job.get("priority", ""),
        int(job.get("match_score", 0) or 0),
        status,
        notes,
        datetime.now().strftime("%Y-%m-%d %H:%M"),
    ))
    conn.commit()
    df = pd.read_sql_query("SELECT * FROM applications ORDER BY updated_at DESC", conn)
    df.to_excel(TRACKER_XLSX, index=False)

def inspect_inputs(page):
    return page.evaluate("""() => {
        const all = Array.from(document.querySelectorAll('input, textarea, select'));
        const out = [];
        all.forEach((el, domIndex) => {
            const type = (el.type || '').toLowerCase();
            if (el.offsetParent === null) return;
            if (['hidden', 'submit', 'button', 'reset', 'file'].includes(type)) return;

            let label = '';
            if (el.id) {
                const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                if (l) label = l.innerText.trim();
            }
            if (!label && el.getAttribute('aria-labelledby')) {
                const ids = el.getAttribute('aria-labelledby').split(/\\s+/);
                label = ids.map(i => document.getElementById(i)?.innerText?.trim() || '').join(' ').trim();
            }
            if (!label && el.closest('label')) {
                label = el.closest('label').innerText.trim();
            }
            if (!label) {
                let parent = el.parentElement;
                for (let depth = 0; depth < 3 && parent; depth++) {
                    const candidate = parent.querySelector('label, .form-label, [class*="label"], span, p, div');
                    if (candidate && candidate !== el) {
                        const txt = (candidate.innerText || '').trim().replace(/\\s+/g, ' ');
                        if (txt && txt.length > 1 && txt.length < 80) { label = txt; break; }
                    }
                    const ptxt = (parent.innerText || '').trim().replace(/\\s+/g, ' ');
                    if (ptxt && ptxt.length > 1 && ptxt.length < 80) { label = ptxt; break; }
                    parent = parent.parentElement;
                }
            }

            out.push({
                domIndex,
                tag: el.tagName.toLowerCase(),
                type,
                id: el.id || '',
                name: el.name || '',
                autocomplete: el.autocomplete || '',
                placeholder: el.placeholder || '',
                label: label.slice(0, 100),
                aria: (el.getAttribute('aria-label') || '').slice(0, 100),
                current_value: (el.value || '').slice(0, 60)
            });
        });
        return out;
    }""")

def ask_field_plan(resume_text, job, fields):
    prompt = f"""
Map ONLY factual candidate details from the resume to the form fields below.
- Split full name into First Name / Last Name when asked separately. Leave Middle Name empty unless present.
- For Experience (years), use "1" (Infosys Aug 2025 – Aug 2026).
- For Current City, use "Hyderabad".
- Never invent values. Omit anything uncertain.

CANDIDATE RESUME:
{resume_text}

TARGET JOB: {job.get('company')} - {job.get('role')} ({job.get('location')})

VISIBLE FORM FIELDS (JSON):
{json.dumps(fields, ensure_ascii=False)}

Return ONLY a valid JSON array: [{{"domIndex": 0, "value": "text"}}]
Only include text/email/tel/url/number/textarea fields. Do NOT include checkbox, radio, or select.
"""
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
    )
    raw = (resp.choices[0].message.content or "[]").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except Exception:
        return []

def fill_page(page, resume_text, job):
    file_inputs = page.locator("input[type='file']")
    if file_inputs.count() > 0 and RESUME_PDF.exists():
        try:
            file_inputs.first.set_input_files(str(RESUME_PDF))
            print("  [+] Attached resume:", RESUME_PDF.name)
        except Exception as e:
            print("  [!] Could not auto-attach resume (attach manually):", e)

    fields = inspect_inputs(page)
    if not fields:
        print("  [i] No visible text fields yet (click Apply / log in, then press r).")
        return

    print(f"  [+] Detected {len(fields)} fields:")
    for f in fields:
        print(f"      - [{f['domIndex']}] {f['label'] or f['placeholder'] or f['name'] or '(unlabeled)'} ({f['type'] or f['tag']})")

    plan = ask_field_plan(resume_text, job, fields)
    print(f"  [+] AI prepared {len(plan)} fill(s).")
    by_idx = {f["domIndex"]: f for f in fields}
    all_inputs = page.locator("input, textarea, select")
    for item in plan:
        dom_idx = item.get("domIndex")
        val = str(item.get("value", "")).strip()
        if not isinstance(dom_idx, int) or not val or dom_idx not in by_idx:
            continue
        f = by_idx[dom_idx]
        if f["tag"] not in ("input", "textarea") or f["type"] in ("checkbox", "radio", "file"):
            continue
        try:
            all_inputs.nth(dom_idx).fill(val)
            print(f"    -> Filled [{f['label'] or f['placeholder'] or dom_idx}]: {val}")
        except Exception:
            pass

def ensure_browser(p, ctx):
    try:
        if ctx is not None:
            _ = ctx.pages
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            return ctx, page
    except Exception:
        pass
    print("  [i] Launching Chromium...")
    ctx = p.chromium.launch_persistent_context(user_data_dir=str(PROFILE_DIR), headless=False)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return ctx, page

def main():
    if not SHORTLIST_XLSX.exists():
        print("Missing shortlisted_jobs.xlsx. Run build_shortlist.py first.")
        return

    conn = init_db()
    seen = get_seen_urls(conn)
    df = pd.read_excel(SHORTLIST_XLSX)
    df = df[df["priority"].astype(str).str.upper() == "HIGH"]
    df = df[df["apply_url"].astype(str).str.startswith("http")]
    jobs = [row.to_dict() for _, row in df.iterrows() if row["apply_url"] not in seen]

    if not jobs:
        print("No new HIGH-priority jobs remaining.")
        return

    batch = jobs[:MAX_JOBS_PER_RUN]
    resume_text = (DOCS / "resume_extracted.txt").read_text(encoding="utf-8")
    print(f"\nQueued {len(batch)} job(s) (out of {len(jobs)} remaining HIGH matches):")
    for i, j in enumerate(batch, 1):
        print(f"  {i}. {j['company']} — {j['role']} ({j['location']})")

    ctx = None
    with sync_playwright() as p:
        for n, job in enumerate(batch, start=1):
            print("\n" + "=" * 65)
            print(f"[{n}/{len(batch)}] {job['company']} — {job['role']} ({job['location']})")
            print(f"URL: {job['apply_url']}")
            print("=" * 65)
            try:
                ctx, page = ensure_browser(p, ctx)
                page.goto(job["apply_url"], wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2500)
                fill_page(page, resume_text, job)
            except Exception as e:
                print(f"  [!] Navigation/fill warning: {e}")

            while True:
                choice = input("Action [r=re-fill, a=Applied, s=Skip, f=Failed, q=Quit]: ").strip().lower()
                if choice == "r":
                    try:
                        ctx, page = ensure_browser(p, ctx)
                        fill_page(page, resume_text, job)
                    except Exception as e:
                        print(f"  [!] Re-fill error: {e}")
                elif choice == "a":
                    save_status(conn, job, "Submitted")
                    print("  [SAVED] Marked as Submitted.")
                    break
                elif choice == "s":
                    save_status(conn, job, "Skipped")
                    print("  [SAVED] Marked as Skipped.")
                    break
                elif choice == "f":
                    save_status(conn, job, "Failed")
                    print("  [SAVED] Marked as Failed.")
                    break
                elif choice == "q":
                    try:
                        if ctx: ctx.close()
                    except Exception:
                        pass
                    print(f"\nStopped. Tracker saved -> {TRACKER_XLSX}")
                    return

        try:
            if ctx: ctx.close()
        except Exception:
            pass
    print(f"\nBatch complete! Tracker saved -> {TRACKER_XLSX}")

if __name__ == "__main__":
    main()
