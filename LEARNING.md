# Learning Notes: Building archive-import

This is my personal journal of lessons learned while building a CSV-to-Archive converter.

## Day 1: Understanding the Archive Format

First, I needed to understand what Archive 0.1.0 expected in its import format. I read the Rust source files:

- `src/services/export_service.rs` - shows the export structure
- `src/domain/media_item.rs` - Media type and Status enums
- `src/domain/type_details.rs` - Type-specific details schema
- `src/domain/validation.rs` - Validation rules (title limits, tag limits, etc.)

Key findings:
- `format`: "archive-export" (string)
- `version`: 2 (integer)
- Each item needs: `id`, `media_type`, `title`, `date_added`, `date_modified`
- Optional: `creator`, `year`, `rating`, `genres`, `description`, `status`
- `status` only included when not "owned"
- Title max 200 chars
- Tags max 30 per item, 40 chars each

## Day 2: Python CLI Structure

Using Python's argparse for clean CLI:
- Subparsers for each source format (goodreads, letterboxd, csv)
- Required `-o`/`--output` argument for output directory
- Standard library only (no dependencies)

## Day 3: Data Parsing Challenges

### Goodreads CSV
- Column names have spaces: "Title", "Year Published", etc.
- `Bookshelves` uses pipe separator: `Sci-Fi|Future Classics`
- `Exclusive Shelf` maps to Archive status:
  - "read" → completed
  - "to-read" → wishlist
  - "currently-reading" → in_progress

### Letterboxd CSV
- Half-star ratings: 0.5, 1.0, 1.5, ... 5.0 as strings
- Need to round 0.5 increments to 1-5 integers
- Half-up rounding: 1.5 → 2, 2.5 → 3, etc.

### Rating Rounding Formula
My first attempt was wrong. The correct half-up rounding:
```python
# 0.5 -> 1, 1.0 -> 1, 1.5 -> 2, 2.0 -> 2, ...
rounded = int((val * 2 + 1) // 2)
```

## Day 4: Error Handling Philosophy

For a CLI importer, crashes are bad. Strategy:
- Skip bad rows with warning message to stderr
- Never crash on a single bad row
- Keep data that's mostly valid (e.g., bad rating = no rating)

## Day 5: Testing Approach

Unit tests using Python's `unittest`:
- Test each helper function independently
- Use fixture CSV files in `tests/fixtures/`
- Golden tests for full import output
- Count skipped rows, not exact line numbers

## Remaining Questions

1. Should I preserve original CSV row order? (Probably yes)
2. How to handle duplicate titles? (Let Archive deduplicate)
3. Rate limiting for GitHub? (Not needed - 4KB files)
4. Add `--dry-run` flag? (Could be useful)

## Next Steps

- [ ] Add validation that library.json matches Archive schema
- [ ] Consider adding a `--check` mode that validates CSV structure first
- [ ] Add support for other popular export formats (e.g., StoryGraph)