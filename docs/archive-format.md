# Archive Import Format Specification

This document describes the folder layout and `library.json` schema that Archive 0.1.0 can import via **Settings → Import**.

## Folder Structure

An import folder must be a directory containing:

```
archive-import-YYYYMMDD-HHMM/
├── library.json
└── covers/
    └── (optional cover image files)
```

- **library.json**: The main catalog file (required)
- **covers/**: Directory for cover image files (may be empty)

## Document Structure

The `library.json` file is a JSON object with the following top-level fields:

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `format` | string | Yes | Must be `"archive-export"` |
| `version` | integer | Yes | Format version (1 or 2) |
| `exported_at` | string | Yes | RFC 3339 timestamp with milliseconds |
| `app_version` | string | Yes | Version of the app that created the export |
| `items` | array | Yes | List of media items |

## Item Schema

Each item in the `items` array is an object with these fields:

### Required Fields

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `id` | string | UUID v4 format | Unique identifier |
| `media_type` | string | `"book"` \| `"movie"` \| `"game"` \| `"music"` | Media type (lowercase) |
| `title` | string | 1-200 characters | Item title |
| `date_added` | string | RFC 3339 | When the item was added |
| `date_modified` | string | RFC 3339 | When the item was last modified |

### Optional Fields

| Field | Type | Constraints | Default | Description |
|-------|------|-------------|---------|-------------|
| `creator` | string | 1-200 characters | `""` | Author/Director/Developer/Artist |
| `year` | integer | 1000 to current_year+1 | omitted | Publication/release year |
| `genres` | array of strings | max 30 items, each 1-40 chars | `[]` | Tags for the item |
| `status` | string | `"owned"` \| `"wishlist"` \| `"in_progress"` \| `"completed"` \| `"dropped"` \| `"archived"` | `"owned"` | Ownership/progress status |
| `description` | string | max 5000 characters | omitted | Optional description/notes |
| `rating` | integer | 1-5 | omitted | Personal rating (whole stars) |
| `notes` | string | max 10000 characters | omitted | Free-form notes |
| `cover_file` | string | plain filename with extension | omitted | Cover image filename |
| `attachment_mode` | string | `"none"` \| `"linked"` \| `"stored"` | `"none"` | How the attachment is stored |
| `attachment_path` | string | valid per storage rules | omitted | Path to the media file |
| `type_details` | object | See below | omitted | Type-specific fields |

### Type-Specific Details

`type_details` contains type-specific fields. It is an object (no `type` tag in import files):

**Book Details:**
- `isbn` (string, optional): ISBN up to 17 chars (digits, hyphens, X)
- `publisher` (string, optional): Up to 200 characters
- `page_count` (integer, optional): 1-100,000
- `current_page` (integer, optional): 0-100,000, cannot exceed `page_count`

**Movie Details:**
- `runtime_minutes` (integer, optional): 1-100,000
- `watched_minutes` (integer, optional): 0-100,000, cannot exceed `runtime_minutes`

**Game Details:**
- `publisher` (string, optional): Up to 200 characters
- `platform` (string, optional): Up to 200 characters
- `playtime_hours` (integer, optional): 0-100,000

**Music Details:**
- `album` (string, optional): Up to 200 characters
- `label` (string, optional): Up to 200 characters
- `track_count` (integer, optional): 1-100,000
- `listened_count` (integer, optional): 0-100,000, cannot exceed `track_count`

## Cover Images

- File extensions: `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif` (case-insensitive)
- The `cover_file` field contains only the filename, not a path
- Covers are stored in the `covers/` subdirectory of the import folder

## Attachment Paths

For `attachment_mode: "stored"`:
- `attachment_path` must be a relative path starting with the item's UUID
- Format: `<uuid>/filename.ext` or `<uuid>/subdir/filename.ext`
- No `..`, no absolute paths, no backslashes, no drive letters

For `attachment_mode: "linked"`:
- `attachment_path` is an absolute or relative path to the existing file
- The file must exist on disk at import time

## Date Format

Dates are RFC 3339 with millisecond precision:
```
2024-01-02T03:04:05.678Z
```

- Always ends with `Z` (UTC)
- Milliseconds are required (3 digits)

## Version History

- **Version 1**: Initial format
- **Version 2**: Adds `attachment_mode: "stored"` support for items with included files

## Validation Rules

### Tags/Genres
- Cannot contain commas or line breaks
- Case-insensitive duplicates are treated as the same tag (first casing wins)
- Maximum 30 tags per item
- Each tag max 40 characters

### Rating
- Values 1-5 only (never 0, never >5)
- `null` or omitted means unrated

### Status Mapping from External Sources

When importing from external sources:

**Goodreads "Exclusive Shelf":**
- `read` → `Completed`
- `currently-reading` → `In Progress`
- `to-read` → `Wishlist`

**Letterboxd:**
- All imported items have status `Completed`