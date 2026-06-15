Generate a Python 3 script named make_wav_from_bytes.py.

Use this contract:

[PASTE COMMON CONTRACT]

Format-specific requirements:
- Read raw bytes from stdin.
- Generate a deterministic WAV file.
- Format:
  - PCM
  - mono
  - 8-bit unsigned samples
  - sample rate 8000 Hz
- Treat each input byte as one audio sample.
- Use a standard RIFF/WAVE header.
- Correctly populate all chunk sizes.
- Do not add metadata chunks.
- Do not normalize, compress, or transform the input bytes.
- All multi-byte integer fields in RIFF/WAVE headers must be little-endian.
- Use explicit little-endian struct.pack() format strings.