# archive-import

A Python CLI tool to convert Goodreads, Letterboxd, and generic CSV exports into Archive 0.1.0 import format (export format v2).

## Requirements

- Python 3.10+
- Standard library only (no external dependencies)

## Installation

### From source

```bash
cd /path/to/archive-importer
python3 -m pip install --user .
```

This installs the `archive-import` command to your user's local bin directory.

### Using pipx (recommended)

```bash
pipx install git+https://github.com/uragor000-droid/archive-import
```

Or from a local checkout:

```bash
cd /path/to/archive-importer
pipx install .
```

### Direct execution (no installation)

```bash
python3 archive_import.py --help
```

## Usage

```
archive-import --dry-run <command> [options]

Commands:
  goodreads    Import from Goodreads CSV export
  letterboxd   Import from Letterboxd CSV export  
  csv          Import from generic CSV file
```

### Options

- `--dry-run` - Parse and validate CSV, print summary, write nothing
- `-o, --output` - Output directory (required for non-dry-run)

### Goodreads Export

```bash
archive-import goodreads books.csv
archive-import goodreads books.csv -o /path/to/output
```

### Letterboxd Export

```bash
archive-import letterboxd watched.csv
archive-import letterboxd watched.csv -o /path/to/output
```

### Generic CSV

```bash
archive-import csv collection.csv --type book -o /path/to/output
```

Supported types: `book`, `movie`, `game`, `music`

### Dry-run (validate without writing)

```bash
archive-import --dry-run goodreads books.csv
```

This parses the CSV, validates all rows, and prints a summary without writing any files.

## Output Format

Produces `<output_dir>/library.json` with:

```json
{
  "format": "archive-export",
  "version": 2,
  "exported_at": "2024-01-15T10:00:00.000Z",
  "app_version": "archive-import 0.1.1",
  "items": [
    {
      "id": "uuid-v4",
      "media_type": "book",
      "title": "The Hobbit",
      "creator": "J.R.R. Tolkien",
      "year": 1937,
      "rating": 5,
      "genres": ["Fantasy", "Classics"],
      "description": "Notes",
      "date_added": "...",
      "date_modified": "..."
    }
  ]
}
```

Also creates `<output_dir>/covers/` directory for manual cover images.

## Column Mapping

### Goodreads
- `Title` → title (required)
- `Author` → creator
- `Year Published` → year
- `Exclusive Shelf` → status (read→completed, to-read→wishlist, currently-reading→in_progress)
- `My Rating` → rating (1-5)
- `Bookshelves` → genres (pipe- or comma-separated)
- `Private Notes` → description

### Letterboxd
- `Name` → title (required)
- `Year` → year
- `Rating` → rating (0.5-5 scale, rounded half-up)
- All items get status `completed`

### Generic CSV (required columns)
- `title` → title (required)
- `creator` → creator (optional)
- `year` → year (optional)
- `status` → status (optional, one of: owned, wishlist, in_progress, completed, dropped, archived)
- `rating` → rating (optional, integer 1-5)
- `tags` → genres (comma, newline, or pipe-separated)
- `notes` → description (optional)

## Error Handling

- Rows with missing titles are skipped with a warning
- Invalid ratings (outside 1-5 for Goodreads/generic, outside 0.5-5 for Letterboxd) are treated as "no rating"
- Ratings outside valid range (e.g., 6.0 on Letterboxd) are not skipped, just treated as unrated
- Title length limit: 200 characters (truncated with warning if exceeded)
- Creator length limit: 200 characters (truncated with warning if exceeded)

## Testing

```bash
python3 -m unittest tests.test_archive_import -v
```

## License

MIT