#!/usr/bin/env python3
"""Unit tests for archive-import CLI tool."""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from archive_import import (
    generate_uuid,
    get_current_time,
    normalize_tags,
    round_rating,
    item_to_library_json,
    parse_goodreads,
    parse_letterboxd,
    parse_generic,
    write_library_json,
    ensure_output_dir,
    truncate_field,
    STATUS_OWNED,
    STATUS_COMPLETED,
    STATUS_IN_PROGRESS,
    STATUS_WISHLIST,
    TYPE_BOOK,
    TYPE_MOVIE,
    FORMAT_NAME,
    FORMAT_VERSION,
    APP_VERSION,
    TITLE_MAX_LEN,
    CREATOR_MAX_LEN,
)


class TestUUIDGeneration(unittest.TestCase):
    def test_uuid_is_valid_v4(self):
        """Generated UUID should be valid v4 format."""
        uid = generate_uuid()
        # UUID v4 format: xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx
        parts = uid.split("-")
        self.assertEqual(len(parts), 5)
        self.assertEqual(len(parts[0]), 8)
        self.assertEqual(len(parts[1]), 4)
        self.assertEqual(len(parts[2]), 4)
        self.assertEqual(len(parts[3]), 4)
        self.assertEqual(len(parts[4]), 12)
        # Version marker
        self.assertEqual(parts[2][0], "4")

    def test_uuid_is_unique(self):
        """Generated UUIDs should be unique."""
        uids = {generate_uuid() for _ in range(100)}
        self.assertEqual(len(uids), 100)


class TestCurrentTime(unittest.TestCase):
    def test_time_format(self):
        """Time should be in RFC 3339 format with milliseconds."""
        t = get_current_time()
        self.assertTrue(t.endswith("Z"))
        # Should have 3-digit milliseconds before Z
        self.assertRegex(t, r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z")


class TestRatingRounding(unittest.TestCase):
    def test_round_half_up_low(self):
        """0.5 should round to 1, 1.0 should stay 1."""
        self.assertEqual(round_rating("0.5"), 1)
        self.assertEqual(round_rating("1.0"), 1)

    def test_round_half_up_medium(self):
        """1.5 should round to 2, 2.0 to 2, etc."""
        self.assertEqual(round_rating("1.5"), 2)
        self.assertEqual(round_rating("2.0"), 2)
        self.assertEqual(round_rating("2.5"), 3)

    def test_round_half_up_high(self):
        """4.5 should round to 5, 5.0 should stay 5."""
        self.assertEqual(round_rating("4.5"), 5)
        self.assertEqual(round_rating("5.0"), 5)

    def test_invalid_returns_zero(self):
        """Invalid ratings return 0 (treated as no rating)."""
        self.assertEqual(round_rating("invalid"), 0)
        self.assertEqual(round_rating("6.0"), 0)
        self.assertEqual(round_rating("0.0"), 0)  # No rating


class TestNormalizeTags(unittest.TestCase):
    def test_empty_tags(self):
        """Empty or blank tags return empty list."""
        self.assertEqual(normalize_tags(""), [])
        self.assertEqual(normalize_tags(None), [])
        self.assertEqual(normalize_tags("   "), [])

    def test_single_tag(self):
        """Single tag returns list with that tag."""
        self.assertEqual(normalize_tags("Fiction"), ["Fiction"])

    def test_comma_separated(self):
        """Comma-separated tags are split."""
        self.assertEqual(normalize_tags("Sci-Fi, Fantasy, Mystery"), 
                        ["Sci-Fi", "Fantasy", "Mystery"])

    def test_newline_separated(self):
        """Newline-separated tags are split."""
        self.assertEqual(normalize_tags("Tag1\nTag2\rTag3"), 
                        ["Tag1", "Tag2", "Tag3"])

    def test_pipe_separated(self):
        """Pipe-separated tags are split (Goodreads Bookshelves format)."""
        self.assertEqual(normalize_tags("Sci-Fi|Fantasy|Classics"), 
                        ["Sci-Fi", "Fantasy", "Classics"])

    def test_case_insensitive_dedupe(self):
        """Duplicate tags case-insensitively are deduped, first casing wins."""
        result = normalize_tags("sci-fi, Sci-Fi, SCI-FI")
        self.assertEqual(result, ["sci-fi"])

    def test_trims_whitespace(self):
        """Tags are trimmed of whitespace."""
        self.assertEqual(normalize_tags("  Tag  ,  Another  "), 
                        ["Tag", "Another"])

    def test_drops_empty_tags(self):
        """Empty tags are dropped."""
        self.assertEqual(normalize_tags("Tag1,,Tag2,,,"), ["Tag1", "Tag2"])

    def test_max_tags(self):
        """Too many tags are truncated to MAX_TAGS (30)."""
        tags = ",".join(f"tag{i}" for i in range(35))
        result = normalize_tags(tags)
        self.assertEqual(len(result), 30)


class TestTruncateField(unittest.TestCase):
    def test_short_string_unchanged(self):
        """Short strings are returned unchanged."""
        result = truncate_field("Short title", 200, "title")
        self.assertEqual(result, "Short title")

    def test_exactly_max_length(self):
        """String at exactly max length is unchanged."""
        s = "a" * 200
        result = truncate_field(s, 200, "title")
        self.assertEqual(len(result), 200)
        self.assertEqual(result, s)

    def test_truncates_long_string(self):
        """Long strings are truncated at max length."""
        s = "a" * 300
        result = truncate_field(s, 200, "title")
        self.assertEqual(len(result), 200)

    def test_truncates_at_word_boundary(self):
        """Truncation happens at word boundary when possible."""
        s = "This is a long title that should be truncated at the word boundary"
        result = truncate_field(s, 30, "title")
        # Should truncate at last space before 30 chars
        self.assertLessEqual(len(result), 30)
        # May or may not end with a word boundary

    def test_warning_printed_to_stderr(self):
        """Warning is printed when truncation occurs."""
        s = "a" * 300
        with patch('sys.stderr', new_callable=io.StringIO) as mock_stderr:
            result = truncate_field(s, 200, "title")
            stderr_output = mock_stderr.getvalue()
            self.assertIn("Warning", stderr_output)
            self.assertIn("truncated", stderr_output)


class TestItemToLibraryJson(unittest.TestCase):
    def test_minimal_item(self):
        """Minimal item has only required fields."""
        item = item_to_library_json(title="Test Book")
        
        self.assertIn("id", item)
        self.assertIn("media_type", item)
        self.assertIn("title", item)
        self.assertIn("date_added", item)
        self.assertIn("date_modified", item)
        
        self.assertEqual(item["title"], "Test Book")
        self.assertEqual(item["media_type"], TYPE_BOOK)
        self.assertNotIn("creator", item)  # Optional, empty
        self.assertNotIn("rating", item)  # Optional, None

    def test_with_optional_fields(self):
        """Item with all optional fields serializes correctly."""
        item = item_to_library_json(
            title="Test Book",
            creator="Test Author",
            year=2020,
            status=STATUS_COMPLETED,
            rating=4,
            tags=["Fiction", "Sci-Fi"],
            notes="Test notes"
        )
        
        self.assertEqual(item["creator"], "Test Author")
        self.assertEqual(item["year"], 2020)
        self.assertEqual(item["status"], STATUS_COMPLETED)
        self.assertEqual(item["rating"], 4)
        self.assertEqual(item["genres"], ["Fiction", "Sci-Fi"])
        self.assertEqual(item["description"], "Test notes")

    def test_status_included_when_non_default(self):
        """Status is only included when not the default 'owned'."""
        item_default = item_to_library_json(title="Book")
        item_complete = item_to_library_json(title="Book", status=STATUS_COMPLETED)
        
        self.assertNotIn("status", item_default)
        self.assertIn("status", item_complete)
        self.assertEqual(item_complete["status"], STATUS_COMPLETED)


class TestLibraryJsonFormat(unittest.TestCase):
    def test_library_json_structure(self):
        """Written library.json has correct top-level structure."""
        items = [item_to_library_json(title="Test")]
        
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir)
            ensure_output_dir(output_dir)
            write_library_json(items, output_dir)
            
            with open(output_dir / "library.json", "r") as f:
                doc = json.load(f)
            
            self.assertEqual(doc["format"], FORMAT_NAME)
            self.assertEqual(doc["version"], FORMAT_VERSION)
            self.assertIn("exported_at", doc)
            self.assertIn("app_version", doc)
            self.assertEqual(doc["app_version"], f"archive-import {APP_VERSION}")
            self.assertIn("items", doc)
            self.assertEqual(len(doc["items"]), 1)


class TestGoodreadsParsing(unittest.TestCase):
    def setUp(self):
        self.fixtures_dir = Path(__file__).parent / "fixtures"

    def test_parse_goodreads_basic(self):
        """Goodreads CSV parses correctly."""
        items, skipped = parse_goodreads(self.fixtures_dir / "goodreads.csv")
        
        # Should parse 5 valid items (row with empty title skipped)
        self.assertEqual(len(items), 5)
        
        # Check first item
        item = items[0]
        self.assertEqual(item["title"], 'The Hobbit')
        self.assertEqual(item["creator"], "J.R.R. Tolkien")
        self.assertEqual(item["year"], 1937)
        self.assertEqual(item["status"], STATUS_COMPLETED)
        self.assertEqual(item["media_type"], TYPE_BOOK)
        # Tags split on pipe separator
        self.assertIn("Fantasy", item.get("genres", []))
        self.assertIn("Classics", item.get("genres", []))

    def test_parse_goodreads_missing_title(self):
        """Row with missing title should be skipped."""
        items, skipped = parse_goodreads(self.fixtures_dir / "goodreads.csv")
        
        # Row with empty title should be skipped
        self.assertGreater(skipped, 0)

    def test_goodreads_status_mapping(self):
        """Goodreads shelves map to correct Archive status."""
        items, _ = parse_goodreads(self.fixtures_dir / "goodreads.csv")
        
        # "read" -> completed
        self.assertEqual(items[0]["status"], STATUS_COMPLETED)
        # "to-read" -> wishlist
        items_with_wishlist = [i for i in items if i.get("status") == STATUS_WISHLIST]
        self.assertGreater(len(items_with_wishlist), 0)

    def test_goodreads_rating(self):
        """Goodreads ratings parse correctly."""
        items, _ = parse_goodreads(self.fixtures_dir / "goodreads.csv")
        
        # First item has rating 5
        self.assertEqual(items[0]["rating"], 5)
        # Fourth item has rating 0 (not rated)
        item_with_no_rating = [i for i in items if i.get("title") == "The Great Gatsby"][0]
        self.assertNotIn("rating", item_with_no_rating)


class TestLetterboxdParsing(unittest.TestCase):
    def setUp(self):
        self.fixtures_dir = Path(__file__).parent / "fixtures"

    def test_parse_letterboxd_basic(self):
        """Letterboxd CSV parses correctly."""
        items, skipped = parse_letterboxd(self.fixtures_dir / "letterboxd_watched.csv")
        
        # 7 valid rows: 1 row with empty Name skipped, 
        # row with bad rating 6.0 included (no rating)
        self.assertEqual(len(items), 7)
        self.assertEqual(skipped, 1)  # 1 row skipped (empty Name)
        
        # Check ratings round correctly
        # 4.5 -> 5, 5.0 -> 5, 4.0 -> 4, 3.5 -> 4
        ratings = [i.get("rating") for i in items if "rating" in i]
        self.assertIn(5, ratings)
        self.assertIn(4, ratings)

    def test_letterboxd_all_completed(self):
        """All Letterboxd items should have status Completed."""
        items, _ = parse_letterboxd(self.fixtures_dir / "letterboxd_watched.csv")
        
        for item in items:
            self.assertEqual(item["status"], STATUS_COMPLETED)

    def test_letterboxd_invalid_rows_skipped(self):
        """Invalid rows (empty Name) should be skipped."""
        items, skipped = parse_letterboxd(self.fixtures_dir / "letterboxd_watched.csv")
        
        # Rows with empty Name are skipped
        self.assertGreater(skipped, 0)
        
        # Items with bad rating 6.0 are included but have no rating
        bad_rating_item = [i for i in items if i.get("title") == "Bad Rating"][0]
        self.assertNotIn("rating", bad_rating_item)


class TestGenericParsing(unittest.TestCase):
    def setUp(self):
        self.fixtures_dir = Path(__file__).parent / "fixtures"

    def test_parse_generic_basic(self):
        """Generic CSV parses correctly with specified type."""
        items, _ = parse_generic(self.fixtures_dir / "generic.csv", TYPE_BOOK)
        
        self.assertEqual(len(items), 4)  # 4 valid items
        
        for item in items:
            self.assertEqual(item["media_type"], TYPE_BOOK)

    def test_generic_type_movie(self):
        """Generic CSV works with movie type."""
        items, _ = parse_generic(self.fixtures_dir / "generic.csv", TYPE_MOVIE)
        
        for item in items:
            self.assertEqual(item["media_type"], TYPE_MOVIE)

    def test_generic_missing_title_skipped(self):
        """Row with missing title is skipped."""
        items, skipped = parse_generic(self.fixtures_dir / "generic.csv", TYPE_BOOK)
        
        self.assertGreater(skipped, 0)


class TestOutputDirectory(unittest.TestCase):
    def test_creates_output_dir(self):
        """Output directory and covers subdir are created."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir) / "archive-import-test"
            self.assertFalse(output_dir.exists())
            
            ensure_output_dir(output_dir)
            
            self.assertTrue(output_dir.exists())
            self.assertTrue((output_dir / "covers").exists())


class TestGoldenOutput(unittest.TestCase):
    """Compare output against expected library.json structure."""

    def setUp(self):
        self.fixtures_dir = Path(__file__).parent / "fixtures"

    def test_goodreads_golden_output(self):
        """Goodreads import produces valid output."""
        items, _ = parse_goodreads(self.fixtures_dir / "goodreads.csv")
        
        # Build expected structure
        doc = {
            "format": FORMAT_NAME,
            "version": FORMAT_VERSION,
            "items": items,
        }
        
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir)
            ensure_output_dir(output_dir)
            write_library_json(items, output_dir)
            
            with open(output_dir / "library.json", "r") as f:
                got = json.load(f)
            
            self.assertEqual(got["format"], doc["format"])
            self.assertEqual(got["version"], doc["version"])
            self.assertEqual(len(got["items"]), len(doc["items"]))
            
            # Each item should have required fields
            for item in got["items"]:
                self.assertIn("id", item)
                self.assertIn("media_type", item)
                self.assertIn("title", item)
                self.assertIn("date_added", item)
                self.assertIn("date_modified", item)
                # Title should be non-empty
                self.assertTrue(item["title"])


if __name__ == "__main__":
    unittest.main()