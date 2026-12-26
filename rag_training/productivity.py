"""Bounded extractive tools. All prose findings carry verbatim source evidence."""
import calendar
from collections import Counter
from datetime import date
from decimal import Decimal
from itertools import combinations
from statistics import median
import re

from .comparison import FIELD, extract
from .runtime import check_time

TOOLS = {"brief", "detailed", "records", "timeline", "classify", "insights", "report"}
CATEGORIES = {
    "Finance": "invoice payment total subtotal balance revenue tax budget expenses profit",
    "Policy": "policy coverage exclusion deductible eligibility premium insured conditions",
    "Agreement": "contract agreement parties termination liability jurisdiction clause",
    "Research": "abstract methodology experiment findings references hypothesis results",
    "People": "employee leave salary recruitment benefits payroll onboarding",
    "Project": "milestone deadline deliverable project status release schedule",
}
STOP = set("this that from with have will were been into only their they your shall when where more than these those which above below under about there must each could should would".split())
ACTION = re.compile(r"\b(must|shall|due|deadline|submit|requires?|action|renew|deliver|complete by)\b", re.I)
RISK = re.compile(r"\b(except|exclusions?|unless|risk|prohibited|penalty|penalties|limits?|not covered|not eligible|denied)\b", re.I)
MONTHS = {s.lower(): i for names in (calendar.month_name, calendar.month_abbr) for i,s in enumerate(names) if i}
MONTH = "(?:"+"|".join(MONTHS)+")"
DATES = re.compile(rf"\b(?:\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}}|\d{{1,2}}\s+{MONTH},?\s+\d{{4}}|{MONTH}\s+\d{{1,2}},?\s+\d{{4}})\b", re.I)
NUMBER = re.compile(r"([$€£₹]?)\s*([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(%?)")


def dates(text):
    for match in DATES.finditer(text):
        a,b,c = re.split(r"[-/\s]+", match[0].lower().replace(",", ""))
        try:
            if a in MONTHS:
                yield date(int(c), MONTHS[a], int(b)).isoformat()
            elif b in MONTHS:
                yield date(int(c), MONTHS[b], int(a)).isoformat()
            else:
                yield date(int(a), int(b), int(c)).isoformat()
        except ValueError:
            continue


def words(text):
    return re.findall(r"[^\W\d_]+", text.casefold())


def labels(text):
    counts = Counter(words(text))
    scores = {k: sum(min(3, counts[w]) for w in terms.split()) for k,terms in CATEGORIES.items()}
    category = max(scores, key=scores.get)
    tags = [w for w in counts if 4 <= len(w) <= 32 and w not in STOP]
    tags.sort(key=lambda w: -counts[w])
    return category if scores[category] else "General", tags[:5]


def refs(parts):
    seen = set()
    for p in parts:
        check_time()
        for offset,line in enumerate(p["text"].splitlines()):
            for sentence in re.split(r"(?<=[.!?。！？।])\s+", line):
                text = sentence.strip()
                if not text or text in seen:
                    continue
                seen.add(text)
                n = min(p["start"]+offset, p["end"])
                yield dict(file=p["file"], quote=text[:600], start=n, end=n, page=p.get("page"),
                           source_hash=p["source_hash"], section=p.get("section", "")[:120], clipped=len(text)>600)


def finding(label, text, *evidence):
    return dict(label=label, text=text, citations=list(evidence))


def highlights(rows, limit):
    if not rows:
        return []
    tokens = [set(w for w in words(r["quote"]) if len(w)>3 and w not in STOP) for r in rows]
    freq = Counter(w for group in tokens for w in group)
    def score(i):
        text = rows[i]["quote"]
        return (sum(freq[w] for w in tokens[i]) / max(1,len(tokens[i]))**.5
                + min(1,len(text)/80) + 2*bool(ACTION.search(text) or RISK.search(text)))
    # Choose a representative sentence from each consecutive section.
    count = min(limit,len(rows))
    return [rows[max(range(i*len(rows)//count, (i+1)*len(rows)//count),key=score)] for i in range(count)]


def analyze_text(groups, query):
    result, events, signatures = [], [], {}
    used = total = 0
    partial = False
    topic = query.topic.strip().casefold()
    task = query.task
    for name,parts in groups.items():
        total += sum(len(p["text"]) for p in parts)
        rows = []
        size = 0
        for r in refs(parts):
            size += len(r["quote"])
            if size > 180000 or len(rows)>=3000:
                partial = True
                break
            partial |= r.pop("clipped")
            if not topic or topic in r["quote"].casefold():
                rows.append(r)
        used += min(180000,size)
        if not rows:
            continue
        if task == "classify":
            text = " ".join(r["quote"] for r in rows)
            category,tags = labels(text)
            evidence = max(rows, key=lambda r: len(set(words(r["quote"])) & set(CATEGORIES.get(category,"").split())))
            result.append(dict(finding(name+" · "+category, ", ".join(tags) or "No keywords", evidence),
                               category=category, tags=tags, file=name))
            tokens = re.findall(r"\w+", text.casefold())
            signatures[name] = ({tuple(tokens[i:i+3]) for i in range(len(tokens)-2)}, rows[0], text.casefold())
            continue
        if task in ("report","brief","detailed"):
            limit = {"report":3, "brief":2, "detailed":8}[task]
            selected = highlights(rows,limit)
            for i,r in enumerate(selected):
                section = r["section"] or f"Key point {i+1}"
                if task != "brief":
                    if RISK.search(r["quote"]):
                        section = "Constraint"
                    elif ACTION.search(r["quote"]):
                        section = "Action"
                result.append(finding(name+" · "+section,r["quote"],r))
            if task != "brief":
                for label,pattern in (("Actions",ACTION),("Constraints",RISK)):
                    matches = [r for r in rows if r not in selected and pattern.search(r["quote"])]
                    for r in matches[:3]:
                        result.append(finding(name+" · "+label,r["quote"],r))
        if task in ("records","report"):
            count = 0
            for r in rows:
                quote = r["quote"]
                pair = extract(quote) if FIELD.fullmatch(quote.strip(" \t*|#•")) else None
                if not pair:
                    continue
                if count >= (5 if task=="report" else 40):
                    partial = True
                    break
                key,value = pair
                result.append(dict(finding(name+" · "+key,value,r),field=key,value=value,file=name))
                count += 1
        if task in ("timeline","report"):
            for r in rows:
                for stamp in sorted(set(dates(r["quote"]))):
                    events.append(dict(finding(stamp+" · "+name,r["quote"],r),date=stamp,file=name))
    for left,right in combinations(signatures,2):
        a,ref_a,ta = signatures[left]
        b,ref_b,tb = signatures[right]
        score = 1 if ta==tb else len(a&b)/max(1,len(a|b))
        if score >= .65:
            result.append(dict(finding("Possible duplicate", f"{left} and {right} · {score:.1%} text overlap",
                                       ref_a,ref_b),similarity=score))
    limit = 25 if task=="report" else 150
    result.extend(sorted(events,key=lambda item:item["date"])[:limit])
    return dict(items=result,partial=partial or len(events)>limit,characters_used=used,characters_total=total,
                extractive=True)


def insights(data):
    series = []
    partial = data["partial"]
    for table in data["tables"]:
        rows = table["rows"]
        if len(rows)<2:
            continue
        for col,heading in enumerate(rows[0]):
            check_time()
            if len(series)>=24:
                partial = True
                break
            groups = {}
            for index,row in enumerate(rows[1:],2):
                if col>=len(row) or len(row[col])>32:
                    continue
                match = NUMBER.fullmatch(row[col])
                if not match:
                    continue
                unit = match[1]+match[3]
                value = Decimal(match[2].replace(",",""))
                groups.setdefault(unit,[]).append((index, row[0][:80] if col else str(index),value))
            for unit, points in groups.items():
                if len(points)<2:
                    continue
                values = [p[2] for p in points]
                differences = [b-a for a,b in zip(values, values[1:])]
                largest = max(range(len(differences)),key=lambda i:abs(differences[i]))
                pct = None if values[0] <= 0 or unit.endswith("%") else str((values[-1]-values[0])*100/values[0])
                series.append(dict(median=str(median(values)), percent_change=pct,
                    largest_step=str(differences[largest]), from_row=points[largest][0], to_row=points[largest+1][0],
                    file=table["file"],label=table["label"],column=heading or f"Column {col+1}",
                    unit=unit, count=len(values),skipped=len(rows)-1-len(values),minimum=str(min(values)),
                    maximum=str(max(values)),mean=str(sum(values)/len(values)),total=str(sum(values)),
                    change=str(values[-1]-values[0]),points=[[i,s,str(v)] for i,s,v in points]))
    return dict(series=series[:24],partial=partial or len(series)>24)
