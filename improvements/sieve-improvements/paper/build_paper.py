#!/usr/bin/env python3
"""Build the paper PDF from paper/main.md with tectonic (IEEEtran), and keep a .tex beside it.

There is one source of truth, `paper/main.md`, so the text cannot drift between an editable deck, a
reportlab PDF and a LaTeX submission. This script converts that Markdown to IEEEtran confinement layout,
copies the figures it references, and calls the tectonic binary. If tectonic is missing, it says so and
exits non-zero rather than writing a PDF that looks like a paper but is not the submitted one.

  python3 -B paper/build_paper.py            # -> paper/main.pdf  + paper/main.tex
  python3 -B paper/build_paper.py --check    # convert and report, do not compile

tectonic was installed with `cargo install tectonic` because this host has no system LaTeX and no sudo;
its path is recorded so a later session does not have to rediscover it.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / "paper"
MD = PAPER / "main.md"
TEX = PAPER / "main.tex"
PDF = PAPER / "main.pdf"
FIGS = ROOT / "local_results/improvement"
FIGS_V2 = ROOT / "local_results/improvement/figures_v2"
TECTONIC_CANDIDATES = [
    Path("/tmp/commandcode-1000/-home-karthur-CodingProjects-SIEVEREPRODUCTION/"
         "1a9301bf-d301-40ca-878e-d46c4dd039e1/scratchpad/tex/bin/tectonic"),
    Path.home() / ".local/bin/tectonic",
    Path("/usr/bin/tectonic"),
]

ESCAPES = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
    "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    # Non-ASCII characters the source uses. IEEEtran's T1 fonts misrender these, so map them explicitly.
    "×": r"$\times$", "·": r"$\cdot$", "≈": r"$\approx$", "≥": r"$\geq$",
    "≤": r"$\leq$", "±": r"$\pm$", "→": r"$\rightarrow$", "°": r"$^\circ$",
    "\u00a0": "~", "…": r"\ldots{}",
    # U+2212 has no glyph in the Times/Courier T1 fonts: without this every negative number loses its sign.
    "−": r"\textminus{}", "α": r"$\alpha$", "κ": r"$\kappa$",
}


def escape(text: str) -> str:
    """Escape only what LaTeX needs, leaving inline math and refs from the Markdown alone."""
    out = []
    in_math = False
    for char in text:
        if char == "$":
            in_math = not in_math
            out.append(char)
            continue
        out.append(char if in_math else ESCAPES.get(char, char))
    return "".join(out)


def inline(text: str) -> str:
    """Bold, italic, code, section marks and dashes.

    The input has ALREADY been through `escape()` by the caller, so the code-span branch must not escape
    again: it only fixes the underscore, which `escape` has already turned into `\\_`. Emphasis is done
    through placeholders so a bold run cannot be re-matched by the italic rule.
    """
    text = re.sub(r"`([^`]+?)`", lambda m: "\x00" + m.group(1) + "\x01", text)
    text = re.sub(r"\*\*([^*]+?)\*\*", lambda m: "\x02" + m.group(1) + "\x03", text)
    text = re.sub(r"\*([^*]+?)\*", lambda m: "\x04" + m.group(1) + "\x05", text)
    text = text.replace("—", "---").replace("–", "--")
    text = re.sub(r"§\s*(\d[\d.]*)", lambda m: r"\S" + m.group(1), text)
    text = text.replace("§", r"\S")
    text = re.sub("\x02(.+?)\x03", lambda m: r"\textbf{" + m.group(1) + "}", text)
    text = re.sub("\x04(.+?)\x05", lambda m: r"\emph{" + m.group(1) + "}", text)
    text = re.sub("\x00(.+?)\x01", lambda m: r"\texttt{" + m.group(1) + "}", text)
    # Cross-references: @fig:name and @tab:name become numbered references to the matching {#...} label.
    text = re.sub(r"@(fig|tab):([A-Za-z0-9-]+)",
                  lambda m: ("Fig.~" if m.group(1) == "fig" else "Table~") + r"\ref{" + m.group(1) + ":" + m.group(2) + "}",
                  text)
    return text


def convert(md: str) -> str:
    """A deliberately small Markdown-to-IEEEtran converter for the subset this paper uses."""
    body: list[str] = []
    in_table = False
    table_rows: list[list[str]] = []
    in_code = False
    abstract_done = False
    titles: list[str] = []
    caption: list[str] = []  # a "Table: ..." line just before a table becomes its numbered caption

    def flush_table() -> None:
        nonlocal in_table, table_rows
        if not table_rows:
            in_table = False
            return
        header, *rows = table_rows
        # Use the widest row, not the header: a table whose header has fewer cells than its body must not
        # lose columns. Four or more columns need the full text width to fit two-column IEEE layout.
        columns = max(len(r) for r in table_rows)
        widths = [max(len(r[c]) if c < len(r) else 0 for r in table_rows) for c in range(columns)]
        # A table that does not fit one IEEE column (about 55 characters of footnotesize text) becomes a
        # two-column float; a column with long prose is wrapped in a paragraph column.
        span = sum(widths) + 2 * columns > 62
        if span:
            long_cols = [c for c in range(columns) if widths[c] > 30]
            short = sum(widths[c] for c in range(columns) if c not in long_cols)
            spec = ""
            for c in range(columns):
                if c in long_cols:
                    share = widths[c] / sum(widths[k] for k in long_cols)
                    room = max(0.25, 0.95 - short * 0.0105 - 0.02 * columns)
                    spec += "p{" + f"{share * room:.2f}" + r"\textwidth}"
                else:
                    spec += "l" if c == 0 else "c"
            body.append(r"\begin{table*}[!t]\centering\footnotesize")
        else:
            spec = "l" + "r" * (columns - 1)
            body.append(r"\begin{table}[!htb]\centering\footnotesize")
        if not caption:
            raise SystemExit(f"table without a 'Table:' caption line: {' | '.join(header)}")
        text_, label = re.match(r"(.*?)\s*(?:\{#(tab:[A-Za-z0-9-]+)\})?$", caption.pop()).groups()
        body.append(r"\caption{" + inline(escape(text_)) + "}" + (r"\label{" + label + "}" if label else ""))
        body.append("\\begin{tabular}{" + spec + "}")
        body.append(r"\hline")
        header = header + [""] * (columns - len(header))
        body.append(" & ".join(inline(escape(cell)) for cell in header) + r" \\")
        body.append(r"\hline")
        for row in rows:
            row = row + [""] * (columns - len(row))
            line = " & ".join(inline(escape(cell)) for cell in row[:columns]) + r" \\"
            # A row that starts with "[" right after "\\" would be read as its optional spacing argument.
            body.append("{}" + line if line.startswith("[") else line)
        body.append(r"\hline")
        body.append(r"\end{tabular}")
        body.append(r"\end{table*}" if span else r"\end{table}")
        in_table = False
        table_rows = []

    lines = md.splitlines()
    index = 0

    def gather(first: str, at: int) -> tuple[str, int]:
        """Join indented continuation lines onto a list item, so an item wrapped in the source stays whole."""
        parts = [first]
        while at < len(lines) and lines[at].startswith((" ", "\t")) and lines[at].strip() \
                and not re.match(r"^\s*(?:[*-]|\d+\.)\s+", lines[at]):
            parts.append(lines[at].strip())
            at += 1
        return " ".join(parts), at

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        # HTML comments are source-only notes and never reach the PDF.
        if stripped.startswith("<!--"):
            while index < len(lines) and "-->" not in lines[index]:
                index += 1
            index += 1
            continue

        if stripped.startswith("```"):
            if in_code:
                body.append(r"\end{verbatim}")
                in_code = False
            else:
                body.append(r"\begin{verbatim}")
                in_code = True
            index += 1
            continue
        if in_code:
            body.append(line)
            index += 1
            continue

        if stripped.startswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                index += 1
                continue
            table_rows.append(cells)
            in_table = True
            index += 1
            continue
        if in_table:
            flush_table()

        if stripped.startswith("Table: "):
            caption.append(stripped[len("Table: "):])
            index += 1
            continue

        image = re.match(r"!\[(.*?)\]\((.+?)\)(\{wide\})?(?:\{#(fig:[A-Za-z0-9-]+)\})?", stripped)
        if image:
            name = Path(image.group(2)).name
            source = FIGS_V2 / name if (FIGS_V2 / name).is_file() else FIGS / name
            target = PAPER / "figures"
            target.mkdir(exist_ok=True)
            if not source.is_file():
                raise SystemExit(f"figure not found: {name}")
            shutil.copyfile(source, target / source.name)
            env, width = ("figure*", r"\textwidth") if image.group(3) else ("figure", r"\columnwidth")
            body.append(r"\begin{" + env + "}" + ("[!t]" if image.group(3) else "[!htb]") + r"\centering")
            body.append(r"\includegraphics[width=" + width + "]{" + f"figures/{source.name}" + "}")
            body.append(r"\caption{\footnotesize " + inline(escape(image.group(1))) + "}"
                        + (r"\label{" + image.group(4) + "}" if image.group(4) else ""))
            body.append(r"\end{" + env + "}")
            index += 1
            continue

        heading = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading:
            level, title = len(heading.group(1)), heading.group(2)
            if level == 1:
                titles.append(title)
                index += 1
                continue
            # Markdown headings carry their own numbers ("## 3. Methodology"); IEEEtran numbers sections
            # itself, so strip a leading number rather than printing it twice.
            title = re.sub(r"^\d+(\.\d+)*\.?\s+", "", title)
            if level == 2 and title.lower().startswith("abstract") and not abstract_done:
                # gather the paragraph under it
                index += 1
                paragraph = []
                while index < len(lines) and not lines[index].strip().startswith("#"):
                    if lines[index].strip():
                        paragraph.append(lines[index].strip())
                    index += 1
                body.append(r"\begin{abstract}")
                body.append(inline(escape(" ".join(paragraph))))
                body.append(r"\end{abstract}")
                abstract_done = True
                continue
            if title.lower().startswith("acknowledg"):  # IEEE: unnumbered
                body.append(r"\section*{Acknowledgment}")
                index += 1
                continue
            if title.lower().startswith("references"):
                body.append(r"\begin{thebibliography}{99}\footnotesize")
                index += 1
                while index < len(lines):
                    item = re.match(r"^\s*\d+\.\s+(.*)$", lines[index])
                    if item:
                        text, index = gather(item.group(1), index + 1)
                        body.append(r"\bibitem{ref" + str(len(body)) + "}" + inline(escape(text)))
                        continue
                    index += 1
                body.append(r"\end{thebibliography}")
                continue
            body.append("\\" + ("section" if level == 2 else "subsection") + "{" +
                        inline(escape(title)) + "}")
            index += 1
            continue

        if stripped in ("---", "***"):
            index += 1
            continue
        if not stripped:
            if body and body[-1] != "":
                body.append("")
            index += 1
            continue
        if re.match(r"^(?:[*-]|\d+\.)\s+", stripped):
            body.append(r"\begin{itemize}\itemsep2pt\parskip0pt\topsep2pt")
            while index < len(lines):
                # Numbered and bulleted items both become items: the numbers carry no meaning here and
                # IEEEtran's enumerate spacing fights the single-column layout.
                item = re.match(r"^\s*(?:[*-]|\d+\.)\s+(.*)$", lines[index])
                if not item:
                    break
                text, index = gather(item.group(1), index + 1)
                body.append(r"\item " + inline(escape(text)))
            body.append(r"\end{itemize}")
            body.append("")
            continue

        # A paragraph continues until a blank line or a structural line; the blank-line branch above
        # inserts the paragraph break, so no blank line is written here.
        if body and body[-1] not in ("",) and not body[-1].startswith(("\\section", "\\subsection",
                                                                    "\\begin", "\\end", "\\item",
                                                                    "\\bibitem")):
            body[-1] = body[-1] + " " + inline(escape(stripped))
        else:
            body.append(inline(escape(stripped)))
        index += 1

    if in_table:
        flush_table()
    if in_code:
        body.append(r"\end{verbatim}")

    return "\n".join([
        r"\documentclass[conference,10pt,letterpaper]{IEEEtran}",
        r"\usepackage{graphicx}",
        r"\usepackage{amsmath}",
        r"\usepackage{array}",
        r"\usepackage{textcomp}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[utf8]{inputenc}",
        r"\setlength{\parskip}{0pt}",
        # Let figures sit near their text instead of queueing up as float-only pages after the references.
        r"\renewcommand{\topfraction}{0.9}\renewcommand{\dbltopfraction}{0.9}",
        r"\renewcommand{\bottomfraction}{0.6}\renewcommand{\textfraction}{0.07}",
        r"\renewcommand{\floatpagefraction}{0.75}\renewcommand{\dblfloatpagefraction}{0.75}",
        r"\setcounter{topnumber}{3}\setcounter{bottomnumber}{2}\setcounter{totalnumber}{5}\setcounter{dbltopnumber}{3}",
        r"\begin{document}",
        r"\title{" + (re.sub(r"([:?]) ", r"\1\\\\", inline(escape(titles[0])), count=1) if titles else "Untitled") + "}",
        # Double-blind: no names, no institution, no acknowledgements.
        r"\author{\IEEEauthorblockN{Anonymous Submission}}",
        r"\maketitle",
        r"\thispagestyle{plain}\pagestyle{plain}",  # ISPASS: number the pages
    ] + body + [r"\end{document}"]) + "\n"


def find_tectonic() -> Path | None:
    for candidate in TECTONIC_CANDIDATES:
        if candidate.is_file() and candidate.stat().st_mode & 0o111:
            return candidate
    found = shutil.which("tectonic")
    return Path(found) if found else None


# ISPASS double-blind: [15] is the authors' own unpublished study. It stays in the reference list (ISPASS: do not
# omit references), but its author names are withheld, and the text refers to it in the third person without names.
SUBMISSION_EDITS = [
    ("Arthur and Umurangamirwa [15] proposed", "The authors of [15] proposed"),
    ("15. K. Arthur, U. Umurangamirwa. *SIEVE-G:", "15. Anonymous (author names withheld for double-blind review). *SIEVE-G:"),
]
# Strings that must not appear anywhere in the submission PDF (text, metadata or embedded figure files): the
# withheld author names, plus any further names, account names, repository names and local paths listed one per
# line in paper/.identity_strings, a local file that is not committed.
IDENTITY_FILE = PAPER / ".identity_strings"


def identity_strings() -> list[str]:
    names = ["Arthur", "Umurangamirwa"]
    if IDENTITY_FILE.is_file():
        names += [s.strip() for s in IDENTITY_FILE.read_text().splitlines() if s.strip()]
    else:
        print(f"note: no {IDENTITY_FILE.name}; scanning for the withheld author names only")
    return names


def anonymize(md: str) -> str:
    for old, new in SUBMISSION_EDITS:
        if md.count(old) != 1:
            raise SystemExit(f"submission edit expected exactly one {old!r} in main.md, found {md.count(old)}")
        md = md.replace(old, new)
    return md


def main() -> None:
    global TEX, PDF
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="convert only, do not compile")
    parser.add_argument("--submission", action="store_true",
                        help="ISPASS double-blind build: paper/ispass27_submission.pdf, [15] anonymized, fixed UTC date")
    args = parser.parse_args()

    if not MD.is_file():
        raise SystemExit(f"missing {MD}")
    md = MD.read_text()
    env = None
    if args.submission:
        TEX, PDF = PAPER / "ispass27_submission.tex", PAPER / "ispass27_submission.pdf"
        md = anonymize(md)
        # A fixed date in UTC, so the PDF's creation date carries neither the build time nor a time zone.
        env = {**__import__("os").environ, "SOURCE_DATE_EPOCH": "1797552000", "TZ": "UTC"}  # 2026-12-18 00:00 UTC
    TEX.write_text(convert(md))
    print(f"wrote {TEX.relative_to(ROOT)} ({len(TEX.read_text().splitlines())} lines)")
    if args.check:
        return

    tectonic = find_tectonic()
    if tectonic is None:
        raise SystemExit("no tectonic binary; install with `cargo install tectonic` or use a system LaTeX")
    result = subprocess.run([str(tectonic), TEX.name], cwd=PAPER, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        sys.stderr.write(result.stdout[-3000:])
        sys.stderr.write(result.stderr[-3000:])
        raise SystemExit("tectonic failed")
    # A character the font cannot draw is silently dropped from the PDF; for a minus sign that flips a
    # result. Treat it as a build failure.
    missing = sorted(set(re.findall(r'could not represent character "(.)"', result.stdout + result.stderr)))
    if missing:
        raise SystemExit(f"characters missing from the PDF fonts: {missing}; add them to ESCAPES")
    print(f"wrote {PDF.relative_to(ROOT)}")
    if shutil.which("pdfinfo"):
        info = subprocess.run(["pdfinfo", str(PDF)], capture_output=True, text=True).stdout
        for line in info.splitlines():
            if line.startswith(("Pages", "Page size")):
                print(line)
    if args.submission:
        scan_identity(PDF)


def scan_identity(pdf: Path) -> None:
    """Fail if any identity string is in the PDF's text, metadata or any (decompressed) stream."""
    import zlib
    raw = pdf.read_bytes()
    blobs = [raw]
    for m in re.finditer(rb"stream\r?\n", raw):
        end = raw.find(b"endstream", m.end())
        try:
            blobs.append(zlib.decompress(raw[m.end():end]))
        except zlib.error:
            pass
    text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    hay = text + info + b"".join(blobs).decode("latin-1")
    identity = identity_strings()
    hits = [s for s in identity if s in hay]
    if hits:
        raise SystemExit(f"identity strings in {pdf.name}: {hits}")
    print(f"identity scan: 0 of {len(identity)} strings found in {len(blobs) - 1} streams, text and metadata")


if __name__ == "__main__":
    main()
