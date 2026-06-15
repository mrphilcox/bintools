Generate a Python 3 script named make_svg_text.py.

Use this contract:

[PASTE COMMON CONTRACT]

Format-specific requirements:
- Read UTF-8 text from stdin.
- Generate a standalone SVG file.
- Fixed width: 800.
- Fixed height: 600.
- Fixed font family: monospace.
- Fixed font size: 16.
- Render each input line as a separate <text> element.
- Use fixed x/y positions.
- Escape XML special characters correctly.
- Do not include timestamps, metadata, generator comments, or environment data.