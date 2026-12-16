import asyncio
import json
import os
import re
import time
import edge_tts
from google import genai
from google.genai import types
from src.pdf_parser import detect_chapters, extract_page_range
from src.schemas import ChapterScript

VOICE_CAST = {
    "narrator": "en-GB-SoniaNeural",
    "male_character": "en-US-AndrewNeural",
    "female_character": "en-US-AvaNeural",
}


def _slugify(text: str) -> str:
    """Converts a chapter or book title into a safe filename slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return cleaned[:45] or "untitled"


async def _synthesize_single_line(text: str, voice: str) -> bytes:
    """Fetches audio bytes for one line with a strict timeout."""
    communicator = edge_tts.Communicate(text=text, voice=voice)
    chunks = []
    async for chunk in communicator.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


async def _synthesize_lines_to_mp3(script: ChapterScript, output_path: str) -> None:
    """Streams audio chunks sequentially with live progress and per-line retries."""
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    total = len(script.lines)

    with open(output_path, "wb") as mp3_file:
        for index, line in enumerate(script.lines, start=1):
            clean_text = line.text.strip()
            if not clean_text:
                continue

            print(
                f"    -> Synthesizing segment {index}/{total} ({line.speaker_role})...   ",
                end="\r",
                flush=True,
            )
            voice = VOICE_CAST.get(line.speaker_role, VOICE_CAST["narrator"])

            for attempt in range(1, 4):
                try:
                    audio_bytes = await asyncio.wait_for(
                        _synthesize_single_line(clean_text, voice),
                        timeout=45.0,
                    )
                    mp3_file.write(audio_bytes)
                    break
                except Exception as e:
                    if attempt == 3:
                        raise RuntimeError(
                            f"Failed on segment {index}/{total} ({type(e).__name__}: {e})"
                        )
                    await asyncio.sleep(2 * attempt)
    print()

def _generate_script_with_retry(
    client: genai.Client, prompt: str, max_retries: int = 2
) -> ChapterScript:
    """Calls Gemini with minimal thinking overhead and fast retries on 503/429 spikes."""
    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=ChapterScript,
                    thinking_config=types.ThinkingConfig(thinking_level="minimal"),
                    http_options={"timeout": 60000},  # 60s max per API call
                ),
            )
            return ChapterScript.model_validate_json(response.text)
        except Exception as e:
            err_str = str(e)
            is_transient = any(code in err_str for code in ("503", "429", "UNAVAILABLE", "DEADLINE"))
            if is_transient and attempt < max_retries:
                print(f"    [Retry] Gemini busy (attempt {attempt}/{max_retries}). Waiting 4s...")
                time.sleep(4)
            else:
                raise

def create_audiobook_chapter(
    pdf_path: str, start_page: int, end_page: int, output_mp3: str
) -> str:
    """Converts a range of pages from a PDF novel into a multi-voice MP3 audiobook chapter.

    Args:
        pdf_path: Path to the source PDF novel.
        start_page: First page number to include (1-based).
        end_page: Last page number to include (1-based, inclusive).
        output_mp3: Destination path for the generated MP3 file.
    """
    if not os.path.exists(pdf_path):
        return f"Error: File '{pdf_path}' does not exist."
    if start_page > end_page:
        return "Error: start_page cannot be greater than end_page."

    print(f"\n  [Step 1/3] Extracting pages {start_page} to {end_page} from '{pdf_path}'...")
    raw_text = extract_page_range(pdf_path, start_page, end_page)

    if not raw_text.strip():
        return "Error: Extracted text was empty (possible scanned image PDF)."

    print("  [Step 2/3] AI Script Editor cleaning prose and assigning character voices...")
    client = genai.Client()

    editor_prompt = (
        "You are an expert audiobook script editor. Transform the raw PDF text below into "
        "a clean, spoken-word script.\n"
        "Rules:\n"
        "1. Preserve EVERY sentence of the narrative and dialogue—do NOT summarize or skip text.\n"
        "2. Strip out page numbers, book titles/author headers repeated at page tops, and footnotes.\n"
        "3. Rejoin words broken across lines with hyphens (e.g., 'sudden-\\nly' -> 'suddenly').\n"
        "4. Assign 'narrator' to narration, and 'male_character' or 'female_character' to spoken "
        "dialogue quotes whenever context makes the speaker's gender clear.\n\n"
        f"RAW PDF TEXT:\n{raw_text}"
    )

    try:
        script = _generate_script_with_retry(client, editor_prompt)
    except Exception as e:
        return f"Error during AI script preparation: {e}"
    
    print(
        f"  [Step 3/3] Rendering '{script.chapter_title}' "
        f"({len(script.lines)} voice segments) to '{output_mp3}'..."
    )
    try:
        asyncio.run(_synthesize_lines_to_mp3(script, output_mp3))
    except Exception as e:
        return f"Error during audio synthesis: {e}"

    return (
        f"Success! Generated '{output_mp3}' for '{script.chapter_title}' "
        f"covering pages {start_page}-{end_page} ({len(script.lines)} segments)."
    )


def scan_book_chapters(pdf_path: str) -> str:
    """Automatically detects all chapters and page ranges in a PDF book without generating audio yet.

    Args:
        pdf_path: Path to the source PDF novel.
    """
    if not os.path.exists(pdf_path):
        return f"Error: File '{pdf_path}' does not exist."

    print(f"\n  [Scanner] Mapping chapters across '{pdf_path}'...")
    structure = detect_chapters(pdf_path)
    lines = [f"Detected Book Title: {structure.book_title}", f"Total Chapters: {len(structure.chapters)}"]
    for ch in structure.chapters:
        lines.append(f"  Chapter {ch.chapter_number}: {ch.title} (Pages {ch.start_page}-{ch.end_page})")
    return "\n".join(lines)


def convert_full_book(pdf_path: str) -> str:
    """Automatically detects all chapters in a PDF book and batch-converts every chapter into
    numbered MP3 files inside an organized output folder, resuming any incomplete runs automatically.

    Args:
        pdf_path: Path to the source PDF novel.
    """
    if not os.path.exists(pdf_path):
        return f"Error: File '{pdf_path}' does not exist."

    book_slug = _slugify(os.path.splitext(os.path.basename(pdf_path))[0])
    book_out_dir = os.path.join("output", book_slug)
    os.makedirs(book_out_dir, exist_ok=True)
    state_file = os.path.join(book_out_dir, "progress.json")

    # Load existing progress if resuming an interrupted batch job, otherwise scan chapters
    if os.path.exists(state_file):
        print(f"\n  [Resume] Found existing chapter plan in '{state_file}'...")
        with open(state_file, "r", encoding="utf-8") as f:
            state = json.load(f)
    else:
        print(f"\n  [Scanner] Detecting chapters in '{pdf_path}'...")
        structure = detect_chapters(pdf_path)
        state = {
            "book_title": structure.book_title,
            "chapters": [
                {
                    "chapter_number": ch.chapter_number,
                    "title": ch.title,
                    "start_page": ch.start_page,
                    "end_page": ch.end_page,
                    "completed": False,
                    "output_mp3": os.path.join(
                        book_out_dir,
                        f"{ch.chapter_number:02d}_{_slugify(ch.title)}.mp3",
                    ),
                }
                for ch in structure.chapters
            ],
        }
        with open(state_file, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)

    total_chapters = len(state["chapters"])
    completed_count = 0

    for ch in state["chapters"]:
        if ch["completed"] and os.path.exists(ch["output_mp3"]):
            print(f"  [Skip] Chapter {ch['chapter_number']}/{total_chapters} already done.")
            completed_count += 1
            continue

        print(
            f"\n=== Batch Progress: Chapter {ch['chapter_number']}/{total_chapters} "
            f"('{ch['title']}', Pages {ch['start_page']}-{ch['end_page']}) ==="
        )
        result = create_audiobook_chapter(
            pdf_path=pdf_path,
            start_page=ch["start_page"],
            end_page=ch["end_page"],
            output_mp3=ch["output_mp3"],
        )

        if result.startswith("Success!"):
            ch["completed"] = True
            completed_count += 1
            with open(state_file, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2)
        else:
            return (
                f"Batch paused on Chapter {ch['chapter_number']} due to error: {result}\n"
                "Fix the issue and run convert_full_book again to resume from this exact chapter."
            )

    return (
        f"Completed full audiobook for '{state['book_title']}'! "
        f"All {completed_count}/{total_chapters} chapters saved in '{book_out_dir}/'."
    )