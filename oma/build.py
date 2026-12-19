import argparse
import csv
import json
import mailbox
import re
import shutil
from datetime import timezone
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

ORDER = ["Inbox", "Sent", "Drafts", "Archive", "Trash", "Spam"]
ALIASES = {x.lower(): x for x in ORDER} | {
    "archived": "Archive",
    "deleted": "Trash",
    "junk": "Spam",
    "sent mail": "Sent",
    "draft": "Drafts",
}


def labels(message, fallback):
    raw = str(message.get("X-Gmail-Labels", ""))
    names = next(csv.reader([raw], skipinitialspace=True), []) if raw else [fallback]
    folders = {}
    for name in names:
        key = name.strip().lower()
        if not key or (
            raw and (key in ("opened", "unread", "read") or key.startswith("category "))
        ):
            continue
        folders[key] = ALIASES.get(key, name.strip())
    return list(dict.fromkeys(folders.values())) or ["Archive"]


def folder_key(name):
    return (ORDER.index(name) if name in ORDER else len(ORDER), name.casefold())


def sources(root):
    base = root if root.is_dir() else root.parent
    for path in sorted(root.rglob("*")) if root.is_dir() else [root]:
        if not path.is_file() or path.is_symlink():
            continue
        parts = path.relative_to(base).parts[:-1]
        name = path.name.lower()
        if path.parent.name == "tmp" and (path.parent.parent / "cur").is_dir():
            continue
        if path.parent.name in ("new", "cur") and (path.parent.parent / "cur").is_dir():
            box = "/".join(
                p.strip(".").replace(".", "/") if p.startswith(".") else p
                for p in parts[:-1]
            )
            yield box or "Inbox", path.read_bytes()
        elif name.endswith(".eml"):
            yield "/".join(parts) or "Inbox", path.read_bytes()
        elif name.endswith(".emlx"):
            with path.open("rb") as f:
                length = int(f.readline())
                if not 0 < length <= path.stat().st_size:
                    raise ValueError(path)
                data = f.read(length)
                if len(data) != length:
                    raise ValueError(path)
                yield (
                    next(
                        (p.stem for p in path.parents if p.suffix.lower() == ".mbox"),
                        "Inbox",
                    ),
                    data,
                )
        elif not name.endswith((".msf", ".wdseml", ".dat", ".sqlite")):
            with path.open("rb") as f:
                if f.read(5) != b"From ":
                    continue
            box = "/".join(
                [p.removesuffix(".sbd") for p in parts]
                + [path.stem if name.endswith(".mbox") else path.name]
            )
            if name == "mbox" and path.parent.suffix.lower() == ".mbox":
                box = path.parent.stem
            m = mailbox.mbox(str(path), create=False)
            try:
                for key in m.iterkeys():
                    yield box, m.get_bytes(key)
            finally:
                m.close()


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.words = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.words.append(data)


def safe(name):
    return (
        re.sub(r"[^\w. -]", "_", name or "attachment")[:80].strip(" .") or "attachment"
    )


def extract(msg, folder):
    files = []
    plain = []
    rich = []

    def visit(part):
        if (
            part.get_filename()
            or part.get_content_disposition() == "attachment"
            or (not part.is_multipart() and part.get_content_maintype() != "text")
        ):
            folder.mkdir(exist_ok=True)
            name = f"{len(files) + 1}-{safe(part.get_filename())}"
            payload = part.get_payload(decode=True)
            (folder / name).write_bytes(part.as_bytes() if payload is None else payload)
            files.append(name)
        elif part.is_multipart():
            for child in part.iter_parts():
                visit(child)
        elif part.get_content_type() in ("text/plain", "text/html"):
            try:
                value = part.get_content()
            except LookupError:
                value = part.get_payload(decode=True).decode("utf8", "replace")
            if part.get_content_type() == "text/html":
                parser = Plain()
                parser.feed(value)
                rich.append(" ".join(parser.words))
            else:
                plain.append(value)

    visit(msg)
    return "\n".join(plain or rich), files


def write(path, key, data):
    path.with_suffix(".js").write_text(
        f"window.__OMA({json.dumps(key)},{json.dumps(data)});", encoding="ascii"
    )


def build(args):
    tz = timezone.utc if args.tz == "UTC" else ZoneInfo(args.tz)
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Choose an empty output directory")
    data = out / "archive_data"
    for sub in ["attachments", "chunks"] + (
        ["originals"] if args.include_originals else []
    ):
        (data / sub).mkdir(parents=True)
    if args.semantic:
        from .semantic import Encoder

        model = Encoder()
        write(data / "semantic_vocab", "model", model.export())
    folders = set()
    dates = []
    rows = []
    bodies = []

    def flush(number):
        suffix = f"{number:03}"
        write(data / f"index_{suffix}", "index", rows)
        write(
            data / f"text_{suffix}",
            "text",
            [re.sub(r"\s+", " ", b.lower()) for b in bodies],
        )
        write(data / "chunks" / f"chunk_{suffix}", suffix, bodies)
        if args.semantic:
            write(
                data / f"semantic_vecs_{suffix}", "vectors", model.encode(rows, bodies)
            )
        rows.clear()
        bodies.clear()

    count = 0
    for box, raw in sources(args.input):
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        body, files = extract(msg, data / "attachments" / str(count))
        if args.include_originals:
            (data / "originals" / f"{count}.eml").write_bytes(raw)
        names = labels(msg, box)
        folders.update(names)
        try:
            dt = parsedate_to_datetime(str(msg.get("Date", "")))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt = dt.astimezone(tz)
            date = dt.isoformat(timespec="seconds")
            stamp = dt.timestamp()
            dates.append(date[:10])
        except (ValueError, OverflowError, TypeError):
            date = ""
            stamp = None
        rows.append(
            {
                "id": count,
                "subject": str(msg.get("Subject", "(no subject)")),
                "sender": str(msg.get("From", "")),
                "to": ", ".join(
                    str(v) for k in ("To", "Cc", "Bcc") for v in msg.get_all(k, [])
                ),
                "date": date,
                "stamp": stamp,
                "folders": names,
                "files": files,
                "snippet": " ".join(body.split())[:150],
            }
        )
        bodies.append(body)
        count += 1
        if count % 200 == 0:
            flush(count // 200 - 1)
    if not count:
        raise ValueError("No supported messages found")
    if rows:
        flush(count // 200)
    write(data / "folders", "folders", sorted(folders, key=folder_key))
    write(
        data / "meta",
        "meta",
        {
            "title": args.title,
            "count": count,
            "size": 200,
            "semantic": args.semantic,
            "originals": args.include_originals,
            "tz": args.tz,
        },
    )
    shutil.copyfile(Path(__file__).with_name("viewer.html"), out / "OPEN_EMAILS.html")
    span = f"{min(dates)} to {max(dates)}" if dates else "Dates unknown"
    (out / "README.md").write_text(
        f"""# {args.title}

Messages: {count}
Dates: {span} ({args.tz})

Double-click OPEN_EMAILS.html to read and search your mail offline.
Keep archive_data beside it. This folder contains private mail in plain text.
Only open attachments you trust.
""",
        encoding="utf8",
    )


def main():
    cli = argparse.ArgumentParser()
    p = cli.add_subparsers(required=True).add_parser("build")
    for opt in ("input", "output"):
        p.add_argument("--" + opt, type=Path, required=True)
    p.add_argument("--title", default="Email Archive")
    p.add_argument("--tz", default="UTC")
    for opt in ("semantic", "include-originals"):
        p.add_argument("--" + opt, action="store_true")
    build(cli.parse_args())
