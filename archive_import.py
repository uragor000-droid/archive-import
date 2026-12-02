#!/usr/bin/env python3
"""
Archive Import CLI - Convert CSV exports to Archive 0.1.0 import format (export format v2).

Supports:
- Goodreads export (books)
- Letterboxd export (movies)  
- Generic CSV export (any content type)

Usage:
    archive-import goodreads <file.csv> -o <out_dir>
    archive-import letterboxd <file.csv> -o <out_dir>
    archive-import csv <file.csv> --type book|movie|game|music -o <out_dir>
"""

import argparse
import csv
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


# Constants from Archive format
FORMAT_NAME = "archive-export"
FORMAT_VERSION = 2
COVER_EXTS = {"png", "jpg", "jpeg", "webp", "gif"}
MAX_TAGS = 30
TAG_MAX_CHARS = 40
TITLE_MAX_LEN = 200
CREATOR_MAX_LEN = 200
YEAR_MIN = 1000

# Status values
STATUS_OWNED = "owned"
STATUS_WISHLIST = "wishlist"
STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETED = "completed"
STATUS_DROPPED = "dropped"
STATUS_ARCHIVED = "archived"

# Media types (lowercase)
TYPE_BOOK = "book"
TYPE_MOVIE = "movie"
TYPE_GAME = "game"
TYPE_MUSIC = "music"


def round_rating(letterboxd_rating: str) -> int:
    """Convert Letterboxd rating (0.5-5 as half-steps like '3.0', '3.5', '4.0') to 1-5 integer.
    
    Half-up rounding:
    - 0.5, 1.0 -> 1
    - 1.5, 2.0 -> 2
    - 2.5, 3.0 -> 3
    - 3.5, 4.0 -> 4
    - 4.5, 5.0 -> 5
    """
    try:
        val = float(letterboxd_rating)
    except ValueError:
        return 0  # Invalid, caller will handle
    
    # Map 0.5-5.0 to 1-5 with half-up rounding
    if val < 0.5 or val > 5:
        return 0
    
    # Multiply by 2, add 1, divide by 2, floor, then clamp
    # This gives: 0.5 -> 1, 1.0 -> 1, 1.5 -> 2, 2.0 -> 2, etc.
    rounded = int((val * 2 + 1) // 2)
    return max(1, min(5, rounded))


def normalize_tags(tags: Optional[str]) -> list[str]:
    """Normalize tags string from various formats.
    
    Supports comma, newline, and pipe separators.
    Deduplicates case-insensitively, keeping first casing.
    """
    if not tags or not tags.strip():
        return []
    
    # Split on comma, newline, or pipe (Goodreads Bookshelves format)
    raw_tags = []
    separator_chars = ",\n\r|"
    working = tags
    for sep in separator_chars:
        working = working.replace(sep, ",")
    for part in working.split(","):
        part = part.strip()
        if part:
            raw_tags.append(part)
    
    # Deduplicate case-insensitively, keep first casing
    seen = {}
    result = []
    for t in raw_tags:
        key = t.lower()
        if key not in seen:
            seen[key] = t
            result.append(t)
    
    return result[:MAX_TAGS]


def validate_tag(tag: str) -> bool:
    """Check if a tag is valid (no commas, line breaks, within length)."""
    if len(tag) > TAG_MAX_CHARS:
        return False
    if "," in tag or "\n" in tag or "\r" in tag:
        return False
    return True


def truncate_field(value: str, max_len: int, field_name: str) -> str:
    """Truncate a field to max_len at a word boundary, printing a warning if truncated."""
    if len(value) <= max_len:
        return value
    
    # Find last space within limit
    truncated = value[:max_len]
    last_space = truncated.rfind(" ")
    if last_space > 0:
        truncated = truncated[:last_space]
    
    print(f"Warning: {field_name} truncated from {len(value)} to {len(truncated)} chars", file=sys.stderr)
    return truncated


def generate_uuid() -> str:
    """Generate a UUID v4."""
    return str(uuid.uuid4())


def get_current_time() -> str:
    """Get current UTC time in RFC 3339 format with milliseconds."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def item_to_library_json(
    title: str,
    creator: str = "",
    year: Optional[int] = None,
    status: str = STATUS_OWNED,
    rating: Optional[int] = None,
    tags: list[str] = None,
    notes: Optional[str] = None,
    media_type: str = TYPE_BOOK,
) -> dict:
    """Build an item dict for library.json."""
    now = get_current_time()
    
    item = {
        "id": generate_uuid(),
        "media_type": media_type,
        "title": title,
        "date_added": now,
        "date_modified": now,
    }
    
    if creator:
        item["creator"] = creator
    if year:
        item["year"] = year
    if status != STATUS_OWNED:  # Only include non-default status
        item["status"] = status
    if rating:
        item["rating"] = rating
    if tags:
        item["genres"] = tags
    if notes:
        item["description"] = notes  # Description field for notes
    
    return item


APP_VERSION = "0.1.1"


def write_library_json(items: list[dict], output_dir: Path) -> None:
    """Write the library.json file."""
    doc = {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "exported_at": get_current_time(),
        "app_version": f"archive-import {APP_VERSION}",
        "items": items,
    }
    
    json_path = output_dir / "library.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)


def ensure_output_dir(output_dir: Path) -> None:
    """Create output directory with covers subdirectory."""
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "covers").mkdir(exist_ok=True)


def parse_goodreads(csv_path: Path) -> list[dict]:
    """Parse a Goodreads export CSV file."""
    items = []
    skipped = 0
    
    # Status mapping from Goodreads Exclusive Shelf
    shelf_to_status = {
        "read": STATUS_COMPLETED,
        "currently-reading": STATUS_IN_PROGRESS,
        "to-read": STATUS_WISHLIST,
    }
    
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, start=2):  # Start at 2 (header is row 1)
            try:
                title = row.get("Title", "").strip()
                if not title:
                    print(f"Warning: Skipping row {i}: missing title", file=sys.stderr)
                    skipped += 1
                    continue
                
                creator = row.get("Author", "").strip()
                
                # Year Published
                year_str = row.get("Year Published", "").strip()
                year = None
                if year_str:
                    try:
                        year = int(year_str)
                    except ValueError:
                        pass
                
                # My Rating (0 = no rating)
                rating_str = row.get("My Rating", "").strip()
                rating = None
                if rating_str and rating_str != "0":
                    try:
                        r = int(rating_str)
                        if 1 <= r <= 5:
                            rating = r
                    except ValueError:
                        pass
                
                # Exclusive Shelf
                shelf = row.get("Exclusive Shelf", "").strip().lower()
                status = shelf_to_status.get(shelf, STATUS_OWNED)
                
                # Bookshelves (tags) and Private Notes
                tags_str = row.get("Bookshelves", "") or ""
                notes = row.get("Private Notes", "").strip() or None
                
                tags = normalize_tags(tags_str)
                
                # Truncate title and creator if too long
                if len(title) > TITLE_MAX_LEN:
                    title = truncate_field(title, TITLE_MAX_LEN, f"row {i} title")
                if creator and len(creator) > CREATOR_MAX_LEN:
                    creator = truncate_field(creator, CREATOR_MAX_LEN, f"row {i} creator")
                
                item = item_to_library_json(
                    title=title,
                    creator=creator,
                    year=year,
                    status=status,
                    rating=rating,
                    tags=tags,
                    notes=notes if notes else None,
                    media_type=TYPE_BOOK,
                )
                items.append(item)
                
            except Exception as e:
                print(f"Warning: Skipping row {i}: {e}", file=sys.stderr)
                skipped += 1
    
    return items, skipped


def parse_letterboxd(csv_path: Path) -> list[dict]:
    """Parse a Letterboxd export CSV file (watched.csv or ratings.csv)."""
    items = []
    skipped = 0
    
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, start=2):
            try:
                name = row.get("Name", "").strip()
                if not name:
                    print(f"Warning: Skipping row {i}: missing Name", file=sys.stderr)
                    skipped += 1
                    continue
                
                # Year
                year_str = row.get("Year", "").strip()
                year = None
                if year_str:
                    try:
                        year = int(year_str)
                    except ValueError:
                        pass
                
                # Rating (0.5-5 scale, round half-up)
                rating_str = row.get("Rating", "").strip()
                rating = None
                if rating_str:
                    rating = round_rating(rating_str)
                    if rating == 0:
                        rating = None
                
                item = item_to_library_json(
                    title=name,
                    year=year,
                    status=STATUS_COMPLETED,  # Letterboxd items are watched
                    rating=rating,
                    media_type=TYPE_MOVIE,
                )
                # Truncate title if too long
                if len(item["title"]) > TITLE_MAX_LEN:
                    item["title"] = truncate_field(item["title"], TITLE_MAX_LEN, f"row {i} title")
                items.append(item)
                
            except Exception as e:
                print(f"Warning: Skipping row {i}: {e}", file=sys.stderr)
                skipped += 1
    
    return items, skipped


def parse_generic(csv_path: Path, media_type: str) -> list[dict]:
    """Parse a generic CSV export file."""
    items = []
    skipped = 0
    
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, start=2):
            try:
                title = row.get("title", "").strip()
                if not title:
                    print(f"Warning: Skipping row {i}: missing title", file=sys.stderr)
                    skipped += 1
                    continue
                
                creator = row.get("creator", "").strip()
                
                year_str = row.get("year", "").strip()
                year = None
                if year_str:
                    try:
                        year = int(year_str)
                    except ValueError:
                        pass
                
                status_str = row.get("status", "").strip().lower()
                status = status_str if status_str in [
                    STATUS_OWNED, STATUS_WISHLIST, STATUS_IN_PROGRESS,
                    STATUS_COMPLETED, STATUS_DROPPED, STATUS_ARCHIVED
                ] else STATUS_OWNED
                
                rating_str = row.get("rating", "").strip()
                rating = None
                if rating_str:
                    try:
                        r = int(rating_str)
                        if 1 <= r <= 5:
                            rating = r
                    except ValueError:
                        pass
                
                tags_str = row.get("tags", "") or ""
                tags = normalize_tags(tags_str)
                
                notes = row.get("notes", "").strip() or None
                
                # Truncate title and creator if too long
                if len(title) > TITLE_MAX_LEN:
                    title = truncate_field(title, TITLE_MAX_LEN, f"row {i} title")
                if creator and len(creator) > CREATOR_MAX_LEN:
                    creator = truncate_field(creator, CREATOR_MAX_LEN, f"row {i} creator")
                
                item = item_to_library_json(
                    title=title,
                    creator=creator,
                    year=year,
                    status=status,
                    rating=rating,
                    tags=tags,
                    notes=notes,
                    media_type=media_type,
                )
                items.append(item)
                
            except Exception as e:
                print(f"Warning: Skipping row {i}: {e}", file=sys.stderr)
                skipped += 1
    
    return items, skipped


def main():
    global_parser = argparse.ArgumentParser(
        description="Convert CSV exports to Archive 0.1.0 import format (export format v2)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    global_parser.add_argument("--dry-run", action="store_true",
                               help="Parse and validate, print summary, write nothing")
    
    global_parser.set_defaults(output_dir=None, skip_write=False)
    
    subparsers = global_parser.add_subparsers(dest="command", help="Source format")
    
    # Goodreads subcommand
    goodreads_parser = subparsers.add_parser("goodreads", help="Import from Goodreads CSV export")
    goodreads_parser.add_argument("csv_file", type=Path, help="Path to Goodreads export CSV")
    goodreads_parser.add_argument("-o", "--output", type=Path, help="Output directory (required unless --dry-run)")
    
    # Letterboxd subcommand
    letterboxd_parser = subparsers.add_parser("letterboxd", help="Import from Letterboxd CSV export")
    letterboxd_parser.add_argument("csv_file", type=Path, help="Path to Letterboxd watched.csv or ratings.csv")
    letterboxd_parser.add_argument("-o", "--output", type=Path, help="Output directory (required unless --dry-run)")
    
    # Generic CSV subcommand
    csv_parser = subparsers.add_parser("csv", help="Import from generic CSV file")
    csv_parser.add_argument("csv_file", type=Path, help="Path to CSV file")
    csv_parser.add_argument("--type", choices=[TYPE_BOOK, TYPE_MOVIE, TYPE_GAME, TYPE_MUSIC],
                           required=True, help="Media type for the items")
    csv_parser.add_argument("-o", "--output", type=Path, help="Output directory (required unless --dry-run)")
    
    args = global_parser.parse_args()
    
    if not args.command:
        global_parser.print_help()
        sys.exit(1)
    
    dry_run = args.dry_run
    output_dir: Path = args.output
    
    if args.command == "goodreads":
        items, skipped = parse_goodreads(args.csv_file)
    elif args.command == "letterboxd":
        items, skipped = parse_letterboxd(args.csv_file)
    elif args.command == "csv":
        items, skipped = parse_generic(args.csv_file, args.type)
    else:
        global_parser.print_help()
        sys.exit(1)
    
    # Validate output directory is provided when not dry-run
    if not dry_run and not output_dir:
        print("Error: --output is required when not using --dry-run", file=sys.stderr)
        sys.exit(1)
    
    # Print summary
    print(f"Parsed {len(items)} items, skipped {skipped} rows")
    
    if dry_run:
        print(f"Dry run validation complete: {len(items)} valid items, {skipped} skipped")
        if items:
            sample = items[0]
            print(f"Sample item: {sample['title']} ({sample['media_type']})")
        return
    
    ensure_output_dir(output_dir)
    write_library_json(items, output_dir)
    
    print(f"Wrote {len(items)} items to {output_dir / 'library.json'}")
    if skipped > 0:
        print(f"Skipped {skipped} rows")


if __name__ == "__main__":
    main()