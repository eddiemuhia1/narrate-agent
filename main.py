import os
from dotenv import load_dotenv
from google import genai
from google.genai import types
from src.audio_producer import (
    convert_full_book,
    create_audiobook_chapter,
    scan_book_chapters,
)
from src.pdf_parser import inspect_pdf

load_dotenv()

SYSTEM_PROMPT = """
You are Narrate-Agent, an intelligent AI Audiobook Producer.
Your job is to help the user inspect PDF novels, detect their chapters automatically, and convert
either individual chapters or entire books into clean, multi-voice MP3 audiobooks.

Workflow guidelines:
1. When the user introduces a new PDF file, call `inspect_pdf` or `scan_book_chapters` to map out its structure.
2. If the user wants to test a single chapter or page range, use `create_audiobook_chapter`.
3. If the user wants to convert the entire book automatically, use `convert_full_book` (which tracks progress in progress.json and resumes automatically if interrupted).
4. Never guess page contents—always rely on your tools.
"""


def run_agent() -> None:
    if not os.getenv("GEMINI_API_KEY"):
        print("Error: GEMINI_API_KEY not found. Please add it to your .env file.")
        return

    client = genai.Client()

    chat = client.chats.create(
        model="gemini-3.5-flash-lite",
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[
                inspect_pdf,
                scan_book_chapters,
                create_audiobook_chapter,
                convert_full_book,
            ],
            thinking_config=types.ThinkingConfig(thinking_level="medium"),
        ),
    )

    print("=" * 55)
    print("  Narrate-Agent AI Audiobook Producer — Ready")
    print("  Drop a PDF into this folder and tell me what to do.")
    print("  Type 'quit' or 'exit' to close.")
    print("=" * 55)

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nExiting Narrate-Agent. Goodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in {"quit", "exit"}:
            print("Goodbye!")
            break

        try:
            response = chat.send_message(user_input)
            print(f"\nNarrate-Agent: {response.text}")
        except Exception as e:
            print(f"\n[Agent Error]: {e}")


if __name__ == "__main__":
    run_agent()