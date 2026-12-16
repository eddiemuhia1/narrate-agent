import os
import shutil
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from src.audio_producer import _slugify, create_audiobook_chapter
from src.pdf_parser import detect_chapters

# Load GEMINI_API_KEY from .env so src/ modules can authenticate
load_dotenv()

app = FastAPI(title="Narrate-Agent API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("uploads", exist_ok=True)
os.makedirs("output", exist_ok=True)

# Serve the output/ directory over HTTP so the browser's <audio> tag can stream MP3s
app.mount("/output", StaticFiles(directory="output"), name="output")


class ConvertRequest(BaseModel):
    pdf_path: str
    chapter_number: int
    title: str
    start_page: int
    end_page: int


@app.post("/api/scan")
def scan_uploaded_pdf(file: UploadFile = File(...)):
    """Receives an uploaded PDF, saves it to uploads/, and returns AI-detected chapters."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a valid .pdf file.")

    safe_name = os.path.basename(file.filename)
    save_path = os.path.join("uploads", safe_name)

    with open(save_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    try:
        structure = detect_chapters(save_path)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Chapter scan failed: {e}")

    return {
        "pdf_path": save_path,
        "book_title": structure.book_title,
        "chapters": [ch.model_dump() for ch in structure.chapters],
    }


@app.post("/api/convert")
def convert_chapter(req: ConvertRequest):
    """Converts one selected chapter into an MP3 and returns its playable URL."""
    book_slug = _slugify(os.path.splitext(os.path.basename(req.pdf_path))[0])
    chapter_slug = _slugify(req.title)
    out_dir = os.path.join("output", book_slug)
    os.makedirs(out_dir, exist_ok=True)

    mp3_filename = f"{req.chapter_number:02d}_{chapter_slug}.mp3"
    output_path = os.path.join(out_dir, mp3_filename)

    result = create_audiobook_chapter(
        pdf_path=req.pdf_path,
        start_page=req.start_page,
        end_page=req.end_page,
        output_mp3=output_path,
    )

    if not result.startswith("Success!"):
        raise HTTPException(status_code=500, detail=result)

    return {
        "message": result,
        "audio_url": f"/output/{book_slug}/{mp3_filename}",
    }