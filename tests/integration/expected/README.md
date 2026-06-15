# expected/

Optional golden references for the integration scripts.

Most integration assertions are computed inline (CSV headers, JSON fields,
classifications, exit codes), so this directory is intentionally minimal. If a
future script needs a checked-in golden file -- for example a frozen expected
manifest or a canonical range summary -- commit it here and have the script
diff against it. Keep such files small and text-based.

Do **not** commit generated binary corpora; those live only in per-run temp
directories.
