"""Split Markdown sections into bounded, source-aligned child passages."""

import re
from hashlib import sha256


CHUNK_SIZE = 1400
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+)$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def _sections(lines, markdown):
    """Yield half-open line ranges and the active heading hierarchy."""
    start = 0
    stack = []
    fence = None
    if markdown:
        for i, line in enumerate(lines):
            marker = FENCE.match(line)
            if fence:
                if marker and marker[1].startswith(fence) and not marker[2].strip():
                    fence = None
                continue
            if marker:
                fence = marker[1]
                continue
            heading = HEADING.match(line)
            if not heading:
                continue
            level = len(heading[1])
            # A title directly above a subsection belongs in its breadcrumb.
            if not (stack and level > stack[-1][0]
                    and not any(s.strip() for s in lines[start + 1:i])):
                yield start, i, [name for _, name in stack]
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, re.sub(r"[ \t]+#+[ \t]*$", "", heading[2]).strip()))
            start = i
    yield start, len(lines), [name for _, name in stack]


def _children(lines, start, end, size):
    buffer = ""
    first = last = None
    for i in range(start, end):
        line = lines[i]
        if not line.strip():
            continue
        gap = "\n" + "\n".join(lines[last:i + 1]) if buffer else ""
        if buffer and len(buffer) + len(gap) > size:
            yield first, last, buffer
            buffer = ""
        if buffer:
            buffer += gap
        else:
            first = i + 1
            offset = 0
            while len(line) - offset > size:
                part = line[offset:offset + size]
                offset += size
                if part.strip():
                    yield first, first, part
            line = line[offset:]
            buffer = line if line.strip() else ""
        last = i + 1
    if buffer:
        yield first, last, buffer


def chunk_document(text, file, *, page_starts=None, size=CHUNK_SIZE):
    if type(size) is not int or size < 1:
        raise ValueError("Invalid chunk size.")
    lines = text.split("\n")
    version = sha256(text.encode()).hexdigest()
    if page_starts:
        # Split on page boundaries while retaining global line numbers and IDs.
        starts = [line - 1 for line in page_starts]
        sections = ((start, end, []) for start, end in zip(starts, starts[1:] + [len(lines)]))
    else:
        sections = _sections(lines, file.lower().endswith(".md"))
    for page, (start, end, path) in enumerate(sections, 1):
        children = list(_children(lines, start, end, size))
        if not children:
            continue
        parent = sha256(f"{file}:{version}:{start}".encode()).hexdigest()
        for position, (first, last, body) in enumerate(children):
            yield dict(
                **({"page": page} if page_starts else {}),
                file=file, start=first, end=last, text=body,
                section=" > ".join(path), parent_id=parent,
                parent_start=children[0][0], parent_end=children[-1][1],
                chunk_id=f"{parent}:{position}", child_index=position,
                document_version=version, content_hash=sha256(body.encode()).hexdigest(),
            )
