"""Convert collected Wikipedia wikitext into clean plain-text sections.

Input:  data/raw/wikipedia_pages.jsonl
Output: data/processed/wikipedia_clean.jsonl

Each article is split into its lead and level-2 sections. Section headings are
mapped to four canonical fields used later as indexable components:
gameplay, plot, development and reception. Remaining content sections are
kept in "other". Reference-only sections are discarded.
"""

import html
import re

import mwparserfromhell

from common import WIKIPEDIA_CLEAN, WIKIPEDIA_RAW, read_jsonl, write_jsonl


CANONICAL_SECTIONS = {
    "gameplay": ("gameplay", "game mechanics", "mechanics", "game modes", "multiplayer"),
    "plot": ("plot", "synopsis", "story", "premise", "setting", "characters", "narrative"),
    "development": ("development", "production", "design", "music", "soundtrack", "release"),
    "reception": ("reception", "critical reception", "reviews", "sales", "accolades", "legacy"),
}

DISCARDED_SECTIONS = (
    "references", "notes", "external links", "see also", "further reading",
    "bibliography", "sources", "citations", "footnotes",
)

REMOVED_TAGS = {"ref", "gallery", "table", "math", "score", "timeline"}
FILE_PREFIXES = ("file:", "image:", "category:")

# Templates whose first argument is visible running text; all others
# (infoboxes, citations, navboxes, ...) are dropped.
INLINE_TEXT_TEMPLATES = {
    "nowrap", "nobr", "small", "smaller", "em", "abbr", "sic", "vgy",
    "ill", "interlanguage link", "quote", "blockquote", "visible anchor",
    "noitalic", "not a typo", "as written",
}


def canonical_name(heading):
    heading = heading.strip().lower()
    if any(heading.startswith(name) for name in DISCARDED_SECTIONS):
        return None
    for field, names in CANONICAL_SECTIONS.items():
        if any(name in heading for name in names):
            return field
    return "other"


def clean_wikicode(code):
    for node in code.filter_tags():
        if str(node.tag).lower() in REMOVED_TAGS:
            _remove(code, node)
    for node in code.filter_wikilinks():
        if str(node.title).strip().lower().startswith(FILE_PREFIXES):
            _remove(code, node)
    for node in code.filter_templates():
        name = str(node.name).strip().lower()
        if name in INLINE_TEXT_TEMPLATES and node.has(1):
            # e.g. {{nowrap|precise timing}} -> "precise timing"
            try:
                code.replace(node, str(node.get(1).value))
            except ValueError:
                pass
        else:
            _remove(code, node)

    text = code.strip_code(normalize=True, collapse=True)
    text = html.unescape(text)
    text = re.sub(r"\[\d+\]", " ", text)           # leftover footnote markers
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    return text.strip()


def _remove(code, node):
    try:
        code.remove(node)
    except ValueError:
        pass  # already removed together with its parent


def split_sections(wikitext):
    code = mwparserfromhell.parse(wikitext)
    sections = {"lead": [], "gameplay": [], "plot": [], "development": [],
                "reception": [], "other": []}

    for section in code.get_sections(levels=[2], include_lead=True, flat=False):
        # Re-parse each section so edits do not touch the shared parent tree.
        body = mwparserfromhell.parse(str(section))
        headings = body.filter_headings(recursive=False)

        if headings and headings[0].level == 2:
            field = canonical_name(str(headings[0].title))
            if field is None:
                continue
            body.remove(headings[0])
        else:
            field = "lead"

        # Sub-headings become line breaks; their text stays in the parent section.
        for heading in body.filter_headings(recursive=False):
            body.replace(heading, "\n")

        text = clean_wikicode(body)
        if text:
            sections[field].append(text)

    return {field: "\n".join(parts) for field, parts in sections.items()}


def main():
    total = 0
    empty = 0

    def records():
        nonlocal total, empty
        for page in read_jsonl(WIKIPEDIA_RAW):
            total += 1
            sections = split_sections(page["wikitext"])
            full_text = "\n".join(text for text in sections.values() if text)
            if not full_text:
                empty += 1
                continue
            yield {
                "title": page["title"],
                "requested_title": page["requested_title"],
                "pageid": page["pageid"],
                "revid": page["revid"],
                "timestamp": page["timestamp"],
                **sections,
                "word_count": len(full_text.split()),
            }

    kept = write_jsonl(WIKIPEDIA_CLEAN, records())

    print("\n=== WIKIPEDIA PROCESSING COMPLETE ===")
    print(f"Articles read: {total:,}")
    print(f"Articles kept: {kept:,}")
    print(f"Removed - empty after cleaning: {empty:,}")
    print(f"Output: {WIKIPEDIA_CLEAN}")


if __name__ == "__main__":
    main()
