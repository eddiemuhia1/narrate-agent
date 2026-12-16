from typing import Literal
from pydantic import BaseModel, Field


class DialogueLine(BaseModel):
    """Represents a single spoken segment in the audiobook."""

    speaker_role: Literal["narrator", "male_character", "female_character"] = Field(
        description=(
            "Who speaks this line. Use 'narrator' for descriptive prose, "
            "or 'male_character' / 'female_character' for spoken dialogue when identifiable."
        )
    )
    text: str = Field(
        description=(
            "Clean, natural prose ready for Text-to-Speech. Must have zero page numbers, "
            "no running headers, and no broken line-break hyphens."
        )
    )


class ChapterScript(BaseModel):
    """Represents a complete, voice-casted chapter ready for audio rendering."""

    chapter_title: str = Field(
        description="The detected or inferred title of this section/chapter."
    )
    lines: list[DialogueLine] = Field(
        description="Ordered list of spoken lines making up the entire excerpt."
    )

#Automatic chapter detection
class ChapterInfo(BaseModel):
    """Metadata and page boundaries for a single detected chapter."""

    chapter_number: int = Field(description="Sequential number starting at 1.")
    title: str = Field(description="Clean chapter or section title.")
    start_page: int = Field(description="1-based starting page number.")
    end_page: int = Field(description="1-based inclusive ending page number.")


class BookStructure(BaseModel):
    """Complete chapter map for an entire PDF book."""

    book_title: str = Field(description="Detected title of the book.")
    chapters: list[ChapterInfo] = Field(
        description="Ordered, non-overlapping list of chapters covering the book's body."
    )    