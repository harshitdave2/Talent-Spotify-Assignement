"""Conservative document-only answers when the provider cannot generate text."""
import re
from core.store import STOP

IGNORE = STOP | set("according document many much does did do from please tell me about give explain describe define was were s rate".split())
ROLE = re.compile(r"\b(ceo|cto|cfo|coo|cmo|chief executive officer|founder)\b", re.I)
NAME = r"[A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]*){0,4}"
SPLIT = re.compile(r"[•▪●◦‣\n]|(?<=[.!?])\s+")


def terms(text):
    words = set(re.findall(r"[^\W_]+", text.casefold())) - IGNORE
    return {w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith(("ss","us","is")) else w
            for w in words}


def compact(text):
    return "".join(re.findall(r"[^\W_]+", text.casefold()))


def extract(store, question):
    wanted = terms(question)
    features = bool(wanted & {"feature", "highlight", "overview"})
    if features and len(wanted) > 1:
        wanted -= {"feature", "highlight", "overview"}
    hits = store.search(question, k=12)
    unknown = {"answer": "I don't know.", "sources": [], "query": question}
    if not wanted:
        return unknown
    role = ROLE.search(question)
    identity = role and not re.search(r"\b(when|why|how|where|responsibilities|duties|salary|email|phone|does|vision)\b", question, re.I)
    candidates = []
    for hit in hits:
        filename = hit["filename"].rsplit(".", 1)[0]
        doc = compact(filename)
        parts = [s.strip() for s in SPLIT.split(hit["text"]) if s.strip()]
        for i, line in enumerate(parts):
            words = terms(line)
            shared = wanted & words
            if not shared:
                continue
            if identity:
                title = role[0]
                org = ROLE.sub("", question)
                org = "".join(w for w in re.findall(r"[^\W_]+", org.lower()) if w not in IGNORE)
                if org and org not in doc and org not in compact(hit["text"]):
                    continue
                titles = r"(?i:CEO|chief executive officer)" if title.lower() in ("ceo", "chief executive officer") else f"(?i:{title})"
                match = re.match(rf"^({NAME})\s*[,–—-]\s*((?:(?i:founder|co-founder)\s*(?:&|and)\s*)?{titles})\b", line)
                if match:
                    name, post = match.groups()
                    candidates.append((100, f"{name} is the {post.replace('&', 'and')}.", hit))
                else:
                    match = re.match(rf"^(?:The )?{titles}\s*(?::|is|–|—)\s*({NAME})(?=[.,;]|$)", line)
                    if match:
                        candidates.append((100, match[1] + ".", hit))
                    elif re.search(rf"\b{titles}\b", line) and len(line) < 180:
                        candidates.append((60, line, hit))
                continue

            context = terms(hit.get("section", ""))
            if i and re.search(r"\b(highlights|features|overview)$", parts[0], re.I):
                context.update(terms(parts[0]))
            missing = {w for w in wanted - words - context if len(w) < 3 or w not in doc}
            if missing and (len(missing) > len(wanted) * .4 or any(w.isdigit() for w in missing)
                            or any(w not in terms(hit["text"]) for w in missing)):
                continue
            score = len(shared) * 10
            if re.search(r"\b(how many|how much|percentage|percent|rate|number|how long)\b", question, re.I):
                if not re.search(r"\d", line):
                    continue
                score += 3
            if len(wanted) == 1:
                topic = re.escape(next(iter(wanted)))
                if re.search(rf"\b{topic}\s+(?:is|means|stands for|refers to)\b|\b(?:agent|assistant|platform|tool|system|product)\s+{topic}\b", line, re.I):
                    score += 12
                    line = re.sub(r"^Its\s+", "The ", line)
                elif re.fullmatch(rf"{topic}\s+(?:highlights|features|overview):?", line, re.I):
                    details = parts[i+1:i+4]
                    if not details:
                        continue
                    line += "\n" + "\n".join("• " + s for s in details if len(s) < 180)
                    score += 20 if features else 5
                elif re.search(rf"\b{topic}\s+(?:highlights|features)$", line, re.I):
                    continue
            if hit.get("section") and re.match(r"^(Flags|Creates|Supports) ", line):
                subject = hit["section"].rsplit(" ", 1)[0]
                line = subject + " " + line[0].lower() + line[1:]
            if len(line) <= 350:
                candidates.append((score, line, hit))
    if not candidates:
        return unknown
    score, text, hit = max(candidates, key=lambda c: (c[0], -len(c[1])))
    if identity and len({c[1] for c in candidates if c[0] == score}) > 1:
        return unknown
    return {"answer": text, "sources": [hit], "query": question}
