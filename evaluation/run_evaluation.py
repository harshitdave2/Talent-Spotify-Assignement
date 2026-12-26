import csv, json, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.store import Store
from core.rag import answer, FALLBACK
import os
os.environ.pop("RAG_DATABASE_URL", None)  # evaluate in an isolated local index

# question, expected keywords (comma separated), expected sources, earlier questions
CASES = [
("How many days per week can employees work from home?", "3", "company_policy.txt", []),
("What is the daily meal reimbursement limit?", "40", "company_policy.txt", []),
("How many days of annual leave do full-time employees get?", "24", "employee_handbook.txt", []),
("How often are databases backed up?", "6 hours", "technical_operations.txt", []),
("Within how long must a severity 1 incident be acknowledged?", "15 minutes", "technical_operations.txt", []),
("What are the standard working hours and the deployment days?", "9:30, Tuesday", "employee_handbook.txt, technical_operations.txt", []),
("How many of them can be carried forward?", "8", "employee_handbook.txt", ["How many days of annual leave do full-time employees get?"]),
("What is the parental leave duration?", FALLBACK, "", []),
("Who is the CEO of Northwind Labs?", FALLBACK, "", []),
("What is the capital of Japan?", FALLBACK, "", [])]

try:
    store = Store(tempfile.mkdtemp())
    for f in sorted((ROOT / "sample_documents").glob("*.txt")):
        store.add(f.name, f.read_bytes())
    blocked = ""
except Exception as e:
    store, blocked = None, f"embedding model unavailable ({type(e).__name__})"
rows = []
for question, expected, source, history in CASES:
    r = {"sources": []}
    try:
        if blocked:
            raise RuntimeError(blocked)
        r = answer(store, question, history)
        got = r["answer"]
        cited = {s["filename"] for s in r["sources"]}
        if expected == FALLBACK:
            ok = got == FALLBACK and not cited
        else:
            ok = all(p.lower() in got.lower() for p in expected.split(", ")) and set(source.split(", ")) <= cited
        status = "PASS" if ok else "FAIL (review)"
    except Exception as e:
        got, status = f"not run: {e}", "BLOCKED"
    rows.append([question, expected, got, "; ".join(s["filename"] for s in r["sources"]),
                 "; ".join(s["location"] for s in r["sources"]), status])
    print(status, "|", question, "|", got[:90])
with open(ROOT / "evaluation/evaluation_results.csv", "w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows([["question", "expected", "actual", "source", "location", "result"], *rows])
