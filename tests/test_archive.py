import json
import subprocess
from email.message import EmailMessage
from pathlib import Path

import pytest

from oma.build import folder_key, sources


def mail(subject, body="", labels=None, attachment=False, day=1):
    msg = EmailMessage()
    msg["From"] = "Alice <alice@example.com>"
    msg["To"] = "bob@example.org"
    msg["Subject"] = subject
    msg["Date"] = f"{day} Jan 2020 01:00:00 +0000"
    if labels:
        msg["X-Gmail-Labels"] = labels
    if attachment:
        msg.set_content(
            '<b>blue moon</b><img src="https://example.org/pixel"><script>throw 1</script>',
            subtype="html",
        )
        msg.add_attachment(
            b"hello",
            maintype="application",
            subtype="octet-stream",
            filename="../CON?.txt",
        )
    else:
        msg.set_content(body)
    return msg.as_bytes()


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "input"

    def add(path, data):
        p = root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    envelope = b"From alice@example.com Wed Jan  1 01:00:00 2020\n"
    add("eml/a.eml", mail("Receipt", attachment=True, day=2))
    add("eml/Projects/b.eml", mail("Notes", "receipt blue bright moon", day=3))
    add("eml/c.eml", mail("automobile", "automobile"))
    add(
        "take/Mail.mbox",
        envelope
        + mail("One", labels='Inbox,Unread,"Work, Team",Category Updates')
        + b"\n"
        + envelope
        + mail("Two", labels="Opened,Archived"),
    )
    for name in ["Sent", "Sent.msf", "Sent.sbd/Old", "a.wdseml", "msgFilterRules.dat"]:
        add("bird/" + name, envelope + mail("Test"))
    raw = mail("Apple", "café")
    for name in ["1.emlx", "2.partial.emlx"]:
        add(
            "apple/Work.mbox/Messages/" + name,
            str(len(raw)).encode() + b"\n" + raw + b"<plist/>",
        )
    add("apple/Home.mbox/mbox", envelope + raw)
    for name in ["cur", "new", "tmp", ".Sent/cur", ".Archive.2025/new"]:
        add("dir/" + name + "/x", raw)
    (root / "dir/.Archive.2025/cur").mkdir()
    return root


def run(source, out, *flags):
    subprocess.run(
        [
            "offline-mail-archive",
            "build",
            "--input",
            source,
            "--output",
            out,
            "--title",
            "Sample Mail",
            *flags,
        ],
        check=True,
    )
    return out / "archive_data"


def payload(path):
    return json.loads("[" + path.read_text().split("(", 1)[1][:-2] + "]")[1]


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("eml", ["Inbox", "Projects"]),
        ("take", ["Inbox", "Archive", "Work, Team"]),
        ("bird", ["Sent", "Sent/Old"]),
        ("apple", ["Home", "Work"]),
        ("dir", ["Inbox", "Sent", "Archive/2025"]),
    ],
)
def test_formats(tree, tmp_path, kind, expected):
    data = run(tree / kind, tmp_path / "out")
    assert payload(data / "folders.js") == expected
    assert (
        payload(data / "meta.js")["count"]
        == {"eml": 3, "take": 2, "bird": 2, "apple": 3, "dir": 4}[kind]
    )
    if kind == "apple":
        assert next(iter(sources(tree / kind / "Work.mbox")))[1] == mail(
            "Apple", "café"
        )


def test_order():
    order = ["Inbox", "Sent", "Drafts", "Archive", "Trash", "Spam", "abc", "Zoo"]
    unordered = order[3:] + order[:3]
    assert sorted(unordered, key=folder_key) == order


@pytest.mark.parametrize("originals", [False, True])
def test_layout(tree, tmp_path, originals):
    out = tmp_path / "out"
    data = run(
        tree / "eml",
        out,
        "--tz",
        "America/New_York",
        *(["--include-originals"] if originals else []),
    )
    assert sorted(p.name for p in out.iterdir()) == [
        "OPEN_EMAILS.html",
        "README.md",
        "archive_data",
    ]
    assert (data / "originals").exists() == originals
    if originals:
        assert (data / "originals/0.eml").read_bytes() == (
            tree / "eml/Projects/b.eml"
        ).read_bytes()
    assert all(
        s in (out / "README.md").read_text()
        for s in ("Sample Mail", "Messages: 3", "2019-12-31 to 2020-01-02")
    )
    assert next((data / "attachments/1").iterdir()).read_bytes() == b"hello"


@pytest.mark.parametrize("semantic", [False, True])
@pytest.mark.parametrize("browser", ["chromium", "firefox"])
def test_browser(tree, tmp_path, browser, semantic):
    data = run(tree / "eml", tmp_path / "out", *(["--semantic"] if semantic else []))
    assert payload(data / "meta.js")["semantic"] == semantic
    assert bool(list(data.glob("semantic*"))) == semantic
    subprocess.run(
        [
            "node",
            Path(__file__).with_name("verify.cjs"),
            browser,
            (data.parent / "OPEN_EMAILS.html").as_uri(),
            str(int(semantic)),
        ],
        check=True,
        timeout=60,
    )


def test_chunks_and_single_file(tmp_path):
    path = tmp_path / "mail.mbox"
    path.write_bytes(
        (
            b"From alice@example.com Wed Jan  1 01:00:00 2020\n"
            + mail("Hello", "world")
            + b"\n"
        )
        * 201
    )
    data = run(path, tmp_path / "out")
    assert payload(data / "index_001.js")[0]["id"] == 200
    assert payload(data / "chunks/chunk_001.js")[0].strip() == "world"
