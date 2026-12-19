# Offline Mail Archive

Turn exported mail into a portable, searchable mailbox. Double-click
`OPEN_EMAILS.html` on Windows, macOS or Linux. Keep the README and
`archive_data/` alongside it when copying to a USB drive or optical disc.
Readers need only a browser.

## Build

Use Python 3.10 or newer. From this checkout, in a virtual environment, run

```sh
python -m pip install .
offline-mail-archive build --input mail --output output --title "Email Archive" --tz UTC --include-originals
```

The default builder uses only the standard library. Choose a new or empty
output directory. The title defaults to Email Archive and dates default to
UTC. Other IANA zones such as Europe/Paris require a system timezone database
or the optional tzdata package. Dates without an offset are treated as UTC.
Omit `--include-originals` to skip individual message downloads.

Point `--input` at a file or directory. The builder recognizes

- EML trees, using relative folders and Inbox for loose files
- Google Takeout mbox files with multiple Gmail labels
- Thunderbird mailboxes including extensionless files and nested .sbd trees
- Apple Mail .mbox packages with mbox, .emlx or .partial.emlx messages
- Maildir cur and new messages, including Maildir++ folders

Only locally exported content is available. Partial messages may lack parts.
Each input record is imported separately, including duplicates across exports.

## Search and privacy

Search across subjects, addresses and bodies with weighted BM25. Put phrases
in double quotes to require them. Narrow results by folder, inclusive dates
or attachments. Best match is selected when typing a query.

For optional hybrid search, install the extra and build a fresh archive.

```sh
python -m pip install '.[semantic]'
offline-mail-archive build --input mail --output enhanced --semantic
```

The first semantic build downloads the MIT-licensed MinishLab potion-base-2M
weights and vocabulary from Hugging Face into `~/.cache/offline-mail-archive`.
The builder verifies their checksums and processes mail locally. It averages
known whole-word vectors from the subject and first 4,000 body characters.
The viewer uses the bundled 64-dimensional int8 vectors, cosine similarity
at or above 0.34 and reciprocal rank fusion (k = 60). Lexical hits come first.
Similar emails lists meaning-only matches. Unknown terms may have no vector.

The viewer loads local JavaScript callback files over `file://` and opens
message chunks on demand. No server, extensions or internet connection are
needed. HTML messages are displayed as inert text without remote images or
formatting. Archives are unencrypted. Keep them private, open only archives
you trust and treat attachments and original messages as untrusted files.

## Tests

Install the semantic extra, pytest and Node.js. Run `npm install --no-save playwright`,
`npx playwright install --with-deps chromium firefox` and `pytest`. Tests
generate fictional mail and exercise both browsers in both search modes.

## License

MIT. See [LICENSE](LICENSE).
