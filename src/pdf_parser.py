import os
import pymupdf as fitz
from google import genai
from google.genai import types
from src.schemas import BookStructure


def inspect_pdf(pdf_path: str) -> str:
    """Inspects a PDF novel's total page count, embedded Table of Contents, and opening pages.

    Args:
        pdf_path: Relative or absolute file path to the PDF book.
    """
    if not os.path.exists(pdf_path):
        return f"Error: Could not find file at '{pdf_path}'."

    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        return f"Error opening PDF: {e}"

    total_pages = len(doc)
    toc = doc.get_toc()
    toc_summary = (
        "\n".join([f"  - {item[1]} (Page {item[2]})" for item in toc[:15]])
        if toc
        else "  No embedded Table of Contents metadata found."
    )

    previews = []
    for page_idx in range(min(3, total_pages)):
        snippet = doc[page_idx].get_text("text").strip()[:350]
        previews.append(f"--- Page {page_idx + 1} ---\n{snippet}")

    doc.close()

    return (
        f"File: {os.path.basename(pdf_path)}\n"
        f"Total Pages: {total_pages}\n"
        f"Table of Contents (first 15 entries):\n{toc_summary}\n\n"
        f"Opening Text Preview:\n" + "\n\n".join(previews)
    )


def extract_page_range(pdf_path: str, start_page: int, end_page: int) -> str:
    """Extracts raw text from a 1-based inclusive range of pages."""
    doc = fitz.open(pdf_path)
    total_pages = len(doc)

    safe_start = max(1, start_page)
    safe_end = min(total_pages, end_page)

    pages_text = []
    for page_num in range(safe_start - 1, safe_end):
        pages_text.append(doc[page_num].get_text("text"))

    doc.close()
    return "\n".join(pages_text)


def detect_chapters(pdf_path: str) -> BookStructure:
    """Scans every page header of a PDF and uses Gemini to map exact chapter boundaries."""
    doc = fitz.open(pdf_path)
    total_pages = len(doc)

    # Grab the top 400 characters of every page so Gemini can spot chapter starts cheaply
    page_headers = []
    for idx in range(total_pages):
        top_text = doc[idx].get_text("text").strip()[:400].replace("\n", " | ")
        page_headers.append(f"Page {idx + 1}: {top_text}")
    doc.close()

    headers_digest = "\n".join(page_headers)
    client = genai.Client()

    prompt = (
        f"Analyze the page openings of this {total_pages}-page book and map all chapters or "
        "major sections with exact 1-based start_page and end_page numbers.\n"
        "Rules:\n"
        "1. Skip front-matter (cover, copyright, dedication, blank pages) before Chapter 1.\n"
        "2. Ensure every chapter's end_page is immediately before the next chapter's start_page "
        "(or equal if a chapter is 1 page long), ending at or before page "
        f"{total_pages}.\n"
        "3. If a single chapter spans more than 12 pages, split it into logical parts "
        "(e.g., 'Chapter 3 (Part 1)', 'Chapter 3 (Part 2)') so each audio file stays under 12 pages.\n\n"
        f"PAGE OPENINGS:\n{headers_digest}"
    )

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=BookStructure,
        ),
    )

    structure = BookStructure.model_validate_json(response.text)

    # Hard 12-page cap: split any oversized chapter into manageable parts
    MAX_PAGES_PER_PART = 12
    split_chapters = []
    for ch in structure.chapters:
        span = ch.end_page - ch.start_page + 1
        if span <= MAX_PAGES_PER_PART:
            split_chapters.append(ch)
        else:
            part = 1
            for p_start in range(ch.start_page, ch.end_page + 1, MAX_PAGES_PER_PART):
                p_end = min(p_start + MAX_PAGES_PER_PART - 1, ch.end_page)
                split_chapters.append(
                    ch.model_copy(
                        update={
                            "title": f"{ch.title} (Part {part})",
                            "start_page": p_start,
                            "end_page": p_end,
                        }
                    )
                )
                part += 1

    # Re-number sequentially (1, 2, 3...)
    for idx, ch in enumerate(split_chapters, start=1):
        ch.chapter_number = idx

    structure.chapters = split_chapters
    return structure