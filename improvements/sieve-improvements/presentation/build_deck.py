#!/usr/bin/env python3
"""Build the round-two improvement deck in the design of "SIEVE Presentation III.pptx".

The original deck is the template: its theme (Arial; navy 16325C, orange F7861C, card grey EEF1F6), its two
layouts (TITLE_DARK, CONTENT), its footer and slide-number placeholder are reused, and every slide is composed
from the same shape vocabulary (28 pt navy titles, 18 pt orange section heads, rounded grey cards, stat cards,
gate cards with status pills, step boxes, speaker tags, the A-F queue motif). Charts are native clustered
column or bar charts styled like the original's (13 pt navy in-chart title, D9DEE7 gridlines, 10 pt labels,
legend at the bottom).

Every number is read from a saved record of the study at build time, or is quoted from a document that the
study's verifier (scripts/verify_improvement_numbers.py) checks against saved records:

  local_results/improvement/figures_v2/figure_data.json      sealed, development, share-of-gap, headroom
  local_results/improvement/review_20261206/consistency_corrected.csv   21-trace panel at exact sizes
  local_results/improvement/review_20261206/cloudphysics_w01/summary.csv
  local_results/closing/runs/{s3_,s3cmp_,d5_}*.json                     test 3, its comparisons, hand position
  local_results/throughput/summary_round3.json                          cost (DRAFT=1 builds without it)

  STUDY_ROOT=/path/to/study TEMPLATE=/path/to/template.pptx  python3 build_deck.py
"""
from __future__ import annotations

import copy
import csv
import json
import re
import os
import statistics
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
# Inputs: the round-one deck as template, and the study folder. Both default to this folder's neighbours, which is
# where they sit in the published bundle (presentation/template/, and the bundle root one level up).
TEMPLATE = Path(os.environ.get("TEMPLATE", HERE / "template/SIEVE-Presentation-III.pptx"))
STUDY = Path(os.environ.get("STUDY_ROOT", HERE.parent))
OUT = HERE / "SIEVE-Improvements.pptx"
FOOTER = "CSCI 7645 System Programming  |  Improvement, round two  |  ghost list"

NAVY, ORANGE = RGBColor(0x16, 0x32, 0x5C), RGBColor(0xF7, 0x86, 0x1C)
INK, GRID, MUTED = RGBColor(0x1F, 0x29, 0x37), RGBColor(0xD9, 0xDE, 0xE7), RGBColor(0x8A, 0x94, 0xA6)
GREEN, RED, AMBER = RGBColor(0x2E, 0x8B, 0x57), RGBColor(0xC0, 0x39, 0x2B), RGBColor(0xD4, 0xA0, 0x17)
FP1, FP2, FP3 = RGBColor(0x7B, 0x4F, 0xB0), RGBColor(0xA9, 0x8A, 0xD0), RGBColor(0xD5, 0xC5, 0xE8)
SUB, WHITE = RGBColor(0xC9, 0xD6, 0xEA), RGBColor(0xFF, 0xFF, 0xFF)

# --------------------------------------------------------------------------------------------- data
FIG = json.loads((STUDY / "local_results/improvement/figures_v2/figure_data.json").read_text())
PANEL = list(csv.DictReader((STUDY / "local_results/improvement/review_20261206/consistency_corrected.csv").open()))
CLOUD = {r["fraction"]: r for r in csv.DictReader(
    (STUDY / "local_results/improvement/review_20261206/cloudphysics_w01/summary.csv").open())}


def panel_median(prefix: str, fraction: str, config: str = "ghost-fp=0.25") -> float:
    return statistics.median(float(r[config]) for r in PANEL
                             if r["trace"].startswith(prefix) and r["fraction"] == fraction)


FIU_MED = panel_median("fiu", "0.001")
MSR_MED = panel_median("msr", "0.001")
TEN_MED = statistics.median(float(r["ghost-fp=0.25"]) for r in PANEL if r["fraction"] == "0.1")
NEG = sum(float(r["ghost-fp=0.25"]) < 0 for r in PANEL)
CLOUD_SMALL = float(CLOUD["0.001"]["ghost-fp=0.25"])
assert (round(FIU_MED, 2), round(MSR_MED, 2), round(TEN_MED, 2), NEG, round(CLOUD_SMALL, 2)) == \
    (9.14, 1.33, 1.14, 0, 6.91), "saved records disagree with the numbers this deck was written for"

# --------------------------------------------------------------------------------------------- template
prs = Presentation(str(TEMPLATE))
for sld in list(prs.slides._sldIdLst):  # drop the original slides; keep theme, master and layouts
    prs.part.drop_rel(sld.rId)
    prs.slides._sldIdLst.remove(sld)
DARK = prs.slide_layouts.get_by_name("TITLE_DARK")
CONTENT = prs.slide_layouts.get_by_name("CONTENT")
for shape in CONTENT.shapes:  # the footer lives on the layout
    if shape.has_text_frame and "Presentation III" in shape.text_frame.text:
        runs = shape.text_frame.paragraphs[0].runs
        runs[0].text = FOOTER
        for extra in runs[1:]:
            extra.text = ""
SLDNUM = next(ph for ph in CONTENT.placeholders if ph.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER)


# --------------------------------------------------------------------------------------------- helpers
def text(slide, x, y, w, h, paras, size=14, bold=False, color=MSO_THEME_COLOR.TEXT_1, anchor="t",
         align=None, bullets=False, space_after=6, name=None, italic=False, hang=None):
    """A text box in the original's style: zero insets, wrap, scheme colours. `paras` is a str or a list of
    paragraphs; a paragraph may be a list of (text, options) runs."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        box.name = name
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "ctr": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    for i, para in enumerate([paras] if isinstance(paras, str) else paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if align is not None:
            p.alignment = align
        if bullets:
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", "177800")
            pPr.set("indent", "-177800")
            etree.SubElement(pPr, qn("a:buSzPct")).set("val", "100000")
            etree.SubElement(pPr, qn("a:buChar")).set("char", "•")
        elif hang:  # hanging indent, so a wrapped line aligns under the text rather than a leading label
            pPr = p._p.get_or_add_pPr()
            pPr.set("marL", str(int(hang * 914400)))
            pPr.set("indent", str(-int(hang * 914400)))
        if space_after:
            p.space_after = Pt(space_after)
        for chunk, opt in (para if isinstance(para, list) else [(para, {})]):
            r = p.add_run()
            r.text = chunk
            r.font.size = Pt(opt.get("size", size))
            r.font.bold = opt.get("bold", bold)
            r.font.italic = opt.get("italic", italic)
            c = opt.get("color", color)
            if isinstance(c, RGBColor):
                r.font.color.rgb = c
            else:
                r.font.color.theme_color = c
    return box


def rect(slide, x, y, w, h, fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE, adj=0.03077, name=None):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        s.name = name
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = adj
    s.fill.solid()
    if isinstance(fill, RGBColor):
        s.fill.fore_color.rgb = fill
    else:
        s.fill.fore_color.theme_color = fill
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def card(slide, x, y, w, h, name="card", adj=0.03077):
    return rect(slide, x, y, w, h, MSO_THEME_COLOR.BACKGROUND_2, adj=adj, name=name)


def head(slide, x, y, w, label):
    text(slide, x, y, w, 0.4, label, size=18, bold=True, color=MSO_THEME_COLOR.ACCENT_1, space_after=0)


def title_ph(slide):
    """The template's title placeholders use idx 100, so python-pptx's `shapes.title` (idx 0) misses them."""
    return next(ph for ph in slide.placeholders if ph.placeholder_format.type == PP_PLACEHOLDER.TITLE)


def set_title(slide, title, size):
    ph = title_ph(slide)
    ph.text_frame.text = title
    for r in ph.text_frame.paragraphs[0].runs:
        r.font.size, r.font.bold = Pt(size), True


def content_slide(title, speaker, notes):
    s = prs.slides.add_slide(CONTENT)
    set_title(s, title, 28)
    title_ph(s).text_frame.paragraphs[0].runs[0].font.color.theme_color = MSO_THEME_COLOR.TEXT_2
    s.shapes._spTree.append(copy.deepcopy(SLDNUM._element))
    rect(s, 10.90, 6.98, 1.25, 0.32, MSO_THEME_COLOR.BACKGROUND_2, adj=0.5, name="speaker tag")
    text(s, 10.90, 6.98, 1.25, 0.32, speaker, size=10, bold=True, color=MSO_THEME_COLOR.TEXT_2, anchor="ctr",
         align=PP_ALIGN.CENTER, space_after=0)
    s.notes_slide.notes_text_frame.text = notes
    return s


def stat(slide, x, y, w, value, label, h=1.15):
    card(slide, x, y, w, h, name="stat card", adj=0.06957)
    text(slide, x + 0.15, y + 0.1, w - 0.3, 0.55, value, size=28, bold=True, color=MSO_THEME_COLOR.TEXT_2,
         anchor="ctr", space_after=0)
    text(slide, x + 0.15, y + 0.68, w - 0.3, h - 0.72, label, size=12, space_after=0)


def pill(slide, x, y, label, fill, w=1.2, h=0.4):
    rect(slide, x, y, w, h, fill, adj=0.5)
    text(slide, x, y, w, h, label, size=11, bold=True, color=WHITE, anchor="ctr", align=PP_ALIGN.CENTER,
         space_after=0)


def gate(slide, x, y, w, tag, title, body, status, fill):
    card(slide, x, y, w, 0.96, name=f"gate {tag}", adj=0.06)
    text(slide, x + 0.12, y, 0.55, 0.96, tag, size=18, bold=True, color=MSO_THEME_COLOR.TEXT_2, anchor="ctr",
         space_after=0)
    text(slide, x + 0.7, y + 0.08, w - 2.2, 0.3, title, size=13, bold=True, color=MSO_THEME_COLOR.TEXT_2,
         space_after=0)
    text(slide, x + 0.7, y + 0.38, w - 2.15, 0.55, body, size=11, space_after=0)
    pill(slide, x + w - 1.33, y + 0.28, status, fill)


def queue(slide, x, y, size, letters, fills, hand_at, hand_label_color=MSO_THEME_COLOR.BACKGROUND_1,
          hand_fill=GREEN, gap=0.1):
    for i, (ch, f) in enumerate(zip(letters, fills)):
        bx = x + i * (size + gap)
        box = rect(slide, bx, y, size, size, f, adj=0.1)
        # the template outlines each square: orange in orange, navy in AFC0D9 (visible on the dark slide)
        box.line.color.rgb = {WHITE: INK, NAVY: RGBColor(0xAF, 0xC0, 0xD9)}.get(f, f)
        box.line.width = Pt(1.25)
        text(slide, bx, y, size, size, ch, size=18, bold=True, color=WHITE if f != WHITE else INK, anchor="ctr",
             align=PP_ALIGN.CENTER, space_after=0)
    hx = x + hand_at * (size + gap) + size / 2
    rect(slide, hx - 0.13, y + size + 0.08, 0.26, 0.36, hand_fill, shape=MSO_SHAPE.UP_ARROW)
    text(slide, hx - 0.5, y + size + 0.46, 1.0, 0.25, "hand", size=11, bold=True, color=hand_label_color,
         align=PP_ALIGN.CENTER, space_after=0)


def style_chart(chart, title, colors, number_format="0.0", labels=True, legend=True, label_size=10):
    chart.font.size = Pt(10)
    chart.font.name = "Arial"
    chart.font.color.rgb = INK
    chart.has_title = True
    tf = chart.chart_title.text_frame
    tf.text = title
    r = tf.paragraphs[0].runs[0]
    r.font.size, r.font.bold = Pt(13), False
    r.font.color.rgb = NAVY
    plot = chart.plots[0]
    plot.gap_width = 60
    plot.overlap = 0
    for ser, col in zip(plot.series, colors):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = col
        ser.invert_if_negative = False
    va = chart.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = GRID
    va.major_gridlines.format.line.width = Pt(0.75)
    va.format.line.fill.background()
    va.tick_labels.font.size = Pt(10)
    va.tick_labels.number_format = "General"
    va.tick_labels.number_format_is_linked = False
    ca = chart.category_axis
    ca.tick_labels.font.size = Pt(10)
    ca.format.line.color.rgb = GRID
    ca.has_major_gridlines = False
    ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW  # labels below the plot, clear of negative bars
    if labels:
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format = number_format
        dl.number_format_is_linked = False
        dl.font.size = Pt(label_size)
        dl.font.color.rgb = INK
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
    chart.has_legend = legend
    if legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(11)


def column_chart(slide, x, y, w, h, categories, series, title, colors, kind=XL_CHART_TYPE.COLUMN_CLUSTERED, **kw):
    data = CategoryChartData()
    data.categories = categories
    for name, values in series:
        data.add_series(name, values)
    frame = slide.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data)
    style_chart(frame.chart, title, colors, **kw)
    return frame.chart


def table(slide, x, y, widths, rows, row_h=0.36, size=11, fills=None):
    """Original table style: navy header with white bold text, D9DEE7 hairlines, white body. `fills` maps
    (row, col) to a status colour, which renders that cell as a coloured status cell with white bold text."""
    fills = fills or {}
    shape = slide.shapes.add_table(len(rows), len(widths), Inches(x), Inches(y), Inches(sum(widths)),
                                   Inches(row_h * len(rows)))
    tbl = shape.table
    tblPr = tbl._tbl.tblPr
    for attr in list(tblPr.attrib):
        del tblPr.attrib[attr]
    for child in list(tblPr):
        tblPr.remove(child)
    for c, w in enumerate(widths):
        tbl.columns[c].width = Inches(w)
    for r, row in enumerate(rows):
        tbl.rows[r].height = Inches(row_h)
        for c, value in enumerate(row):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Emu(91440)
            cell.margin_top = cell.margin_bottom = Emu(45720)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if (r == 0 or c > 0) else PP_ALIGN.LEFT
            run = p.add_run()
            run.text = value
            run.font.size = Pt(12 if r == 0 else size)
            run.font.bold = r == 0 or (r, c) in fills
            if r == 0:
                run.font.color.theme_color = MSO_THEME_COLOR.BACKGROUND_1
            elif (r, c) in fills:
                run.font.color.rgb = WHITE
            else:
                run.font.color.theme_color = MSO_THEME_COLOR.TEXT_1
            tcPr = cell._tc.get_or_add_tcPr()
            for side in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):  # schema order: borders, then fill
                ln = etree.SubElement(tcPr, qn(side), w="9525", cap="flat", cmpd="sng", algn="ctr")
                etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr")).set("val", "D9DEE7")
                etree.SubElement(ln, qn("a:prstDash")).set("val", "solid")
            fill = etree.SubElement(tcPr, qn("a:solidFill"))
            if r == 0:
                etree.SubElement(fill, qn("a:schemeClr")).set("val", "tx2")
            else:
                etree.SubElement(fill, qn("a:srgbClr")).set("val", str(fills.get((r, c), WHITE)))
    return tbl


def note(slide, x, y, w, h, body, size=11, italic=True):
    return text(slide, x, y, w, h, body, size=size, space_after=0, italic=italic)


# ============================================================================================ slide 1 (title)
s = prs.slides.add_slide(DARK)
text(s, 0.9, 1.0, 9.0, 0.4, "CSCI 7645   |   IMPROVEMENT, ROUND TWO", size=14, bold=True,
     color=MSO_THEME_COLOR.ACCENT_1, space_after=0)
set_title(s, "When do ghosts help SIEVE remember?\vRe\u2011admitting recently evicted objects in small caches", 36)
text(s, 0.9, 3.55, 11.0, 0.8, "Round two: a sized fingerprint ghost, tested on three held-out sets of traces "
     "against our replicated baseline", size=20, color=SUB, space_after=0)
text(s, 0.9, 4.75, 8.0, 0.45, "Kevin Arthur   and   Urcyle Umurangamirwa", size=22, bold=True,
     color=MSO_THEME_COLOR.BACKGROUND_1, space_after=0)
text(s, 0.9, 5.35, 7.4, 0.7, ["Paper: Zhang, Yang, Yue, Vigfusson and Rashmi, \"SIEVE is Simpler than LRU\", NSDI 2024",
                               "Round one: SIEVE-G (Presentation III)", "Code and results: github.com/Urcyle/SIEVEREPRODUCTION"],
     size=13, color=SUB, space_after=0)
queue(s, 8.55, 5.45, 0.6, "ABCDEF", [ORANGE, NAVY, ORANGE, NAVY, NAVY, ORANGE], 4)
s.notes_slide.notes_text_frame.text = (
    "Round two of our improvement work. Round one, SIEVE-G, added a ghost list of recently evicted ids and passed its "
    "pre-registered rule on 29 held-out Twitter clusters. Round two asked whether a cheaper, sized ghost holds up on "
    "sealed traces under a stricter protocol. Short answer: the finalist we froze failed, a smaller setting held up on "
    "21 later traces, and our own review found errors that we corrected and will show you.")

# ============================================================================================ slide 2 (paper and baseline)
P4 = list(csv.DictReader((STUDY / "config/paper_fig4_points.csv").open()))
RUNS = [r for f in ("local_results/online_baselines_public_extension/public_twelve_subset.csv",
                    "local_results/wiki_2016u_extension/wiki_2016u_extension.csv",
                    "local_results/wiki_2019u_extension/wiki_2019u_extension.csv")
        for r in csv.DictReader((STUDY / f).open())]
REP = json.loads((STUDY / "local_results/improvement/figures_v2/replication_summary.json").read_text())
FAM4 = {"Meta CDN": ("metaCDN", ("meta_reag", "meta_rprn", "meta_rnha")),
        "Wiki": ("wiki", ("wiki_2016u", "wiki_2019t", "wiki_2019u"))}


def rng(vals):
    return f"{min(vals):.3f}-{max(vals):.3f}"


paper_rows, our_rows = [["SIEVE vs FIFO", "10% cache", "0.1% cache"]], [["SIEVE vs FIFO", "10% cache", "0.1% cache"]]
for fam, (ds, trs) in FAM4.items():
    paper_rows.append([f"{fam} (3)"] + [rng([float(r["value"]) - REP["fig4_digitization_shift"][sz] for r in P4
                                              if r["algo"] == "SIEVE" and r["dataset"] == ds and r["size_label"] == sz])
                                         for sz in ("large", "small")])
    our_rows.append([f"{fam} (3)"] + [rng([float(r["reduction_from_fifo"]) for r in RUNS if r["policy"] == "sieve"
                                            and r["trace"] in trs and r["capacity_fraction"] == fr]) for fr in ("0.1", "0.001")])
# Paper values are read at the drawn tick marks (errata 2026-12-08 E1); the label-centred reading was 0.0019 off.
assert (REP["fig4_own_max_distance_to_nearest_paper_dot"]["SIEVE"],
        REP["fig4_own_max_distance_label_calibrated"]["SIEVE"]) == (0.0003, 0.0019)
s = content_slide(
    "The paper we replicated: SIEVE, and the baseline we reproduced in Presentation II", "Urcyle",
    "The paper is SIEVE, NSDI 2024. The problem: LRU moves an object to the head on every hit, which needs a lock. SIEVE "
    "keeps one FIFO queue, a hand and a visited bit; a hit only sets the bit, and on a miss the hand evicts the first "
    "unvisited object, leaving survivors in place. The paper reports the lowest miss ratio of ten algorithms on more than "
    "45% of 1,559 traces. Our baseline is the authors' own simulator at commit 0861f82. On the six public Meta CDN and "
    "Wiki traces of the paper's Figure 4, our SIEVE points are within 0.0003 of the paper's; the ordering of eleven policies "
    "on Twitter matches with rank correlation 0.99 and 0.98; and all 18 printed miss ratios in Figure 11 are reproduced. "
    "Every improvement result today is measured against this reproduced SIEVE.")
head(s, 0.5, 1.35, 4.0, "The paper: SIEVE (NSDI 2024)")
text(s, 0.5, 1.8, 4.0, 3.0, [
    [("Problem: ", {"bold": True}), ("LRU moves an object on every hit, so hits need a lock.", {})],
    [("Approach: ", {"bold": True}), ("one FIFO queue, a hand, a visited bit. A hit sets the bit; on a miss the hand evicts "
                                      "the first unvisited object and survivors stay in place.", {})],
    [("Claim: ", {"bold": True}), ("lowest miss ratio of ten algorithms on > 45% of 1,559 traces, and 2× an optimized "
                                   "LRU's throughput at 16 threads.", {})]], size=13)
queue(s, 0.6, 4.35, 0.5, "ABCDEF", [ORANGE, NAVY, ORANGE, NAVY, NAVY, ORANGE], 4, hand_label_color=MSO_THEME_COLOR.TEXT_2)
note(s, 0.5, 5.65, 4.0, 0.5, "Orange = visited. The hand moves toward the head; visited objects get their bit cleared "
     "and stay.", size=10)
head(s, 4.8, 1.35, 4.0, "Paper values ([1], Fig. 4)")
table(s, 4.8, 1.85, [1.5, 1.2, 1.2], paper_rows, row_h=0.42, size=11)
head(s, 4.8, 3.45, 4.0, "Our reproduction, same traces")
table(s, 4.8, 3.95, [1.5, 1.2, 1.2], our_rows, row_h=0.42, size=11)
note(s, 4.8, 5.3, 3.9, 1.4, "Reduction of the miss ratio from FIFO, range over the three traces of each family. "
     "Paper values and ours are kept in separate tables.", size=10)
head(s, 9.1, 1.35, 3.75, "How close the baseline is")
stat(s, 9.1, 1.85, 3.73, "0.0003", "largest distance of our SIEVE points from the paper's Fig. 4, read at its tick "
     "marks (0.0019 at the label centres we first used)")
stat(s, 9.1, 3.15, 3.73, "0.991 / 0.982", "rank correlation of 11 policy means with the paper's, Twitter, 10% / 0.1%")
stat(s, 9.1, 4.45, 3.73, "18 of 18", "printed miss ratios in the paper's Fig. 11 reproduced at two decimals")
note(s, 9.1, 5.8, 3.73, 0.9, "Simulator: the authors' libCacheSim at commit 0861f82, the same build for every number "
     "in this talk.", size=11, italic=False)

# ============================================================================================ slide 3 (round one)
s = content_slide(
    "SIEVE-G passed on held-out Twitter; round two asks whether a cheaper, sized ghost holds on held-out traces", "Urcyle",
    "Our replication found SIEVE's weak spot: in tiny caches a new object can be evicted before its second request. SIEVE-G remembers the last quarter-cache of evicted ids and re-inserts a returning id already "
    "visited. It passed on 29 held-out clusters: mean +1.90% at 0.1%, +0.45% at 10% (external/sieve-g/results/verdict.md). "
    "Its 16-bit fingerprint variant failed at 10%. Round two widens fingerprints to 32 bits, stores them in a "
    "direct-mapped table whose size g is a parameter, and costs 33 g bits per cache slot.")
head(s, 0.5, 1.35, 4.0, "Where round one ended")
text(s, 0.5, 1.8, 4.0, 2.4, [
    "Weak spot found in our replication: in tiny caches a new object is evicted before its second request; on six "
    "Twitter clusters SIEVE misses more than FIFO at 0.1%.",
    "SIEVE-G: remember the last 0.25 × C evicted ids; a returning id re-enters visited.",
    "Its 16-bit fingerprint variant failed at 10%: 65,536 values are too few for a large table."],
    size=14, bullets=True)
head(s, 0.5, 4.45, 4.0, "Round two's change")
text(s, 0.5, 4.9, 4.0, 1.9, [
    "32-bit fingerprints in a direct-mapped table of ⌊g·C⌋ slots; a new victim overwrites its bucket.",
    "Size g is a parameter; cost is 33·g bits per cache slot.",
    "Protocol frozen first, then three held-out tests on traces no variant had seen."],
    size=14, bullets=True)
head(s, 4.85, 1.35, 3.9, "How the ghost re-admits")
text(s, 4.85, 1.85, 2.0, 0.3, "head (newest)", size=11, space_after=0)
text(s, 6.8, 1.85, 1.95, 0.3, "tail (oldest)", size=11, align=PP_ALIGN.RIGHT, space_after=0)
queue(s, 4.85, 2.2, 0.47, "XABCDEF", [FP1, WHITE, ORANGE, WHITE, ORANGE, WHITE, ORANGE], 6,
      hand_label_color=MSO_THEME_COLOR.TEXT_2, hand_fill=NAVY)
rect(s, 4.85, 3.55, 0.22, 0.22, FP1, adj=0.1)
text(s, 5.12, 3.53, 3.6, 0.26, "X came back from the ghost: inserted visited", size=11, space_after=0)
card(s, 4.85, 4.1, 3.9, 2.6, name="mechanism card")
text(s, 5.05, 4.25, 3.5, 0.35, "Why it helps, and its risk", size=15, bold=True, color=MSO_THEME_COLOR.TEXT_2,
     space_after=0)
text(s, 5.05, 4.65, 3.5, 1.95, [
    "An object evicted just before its next request gets the extra trip through the queue that FIFO would have given it.",
    "The risk: where returning objects are not worth keeping, re-admitting them evicts better ones."], size=13)
head(s, 9.1, 1.35, 3.75, "Round one, held out")
stat(s, 9.1, 1.85, 3.73, "+1.90%", "SIEVE-G mean reduction vs SIEVE at 0.1%, 29 Twitter clusters")
stat(s, 9.1, 3.15, 3.73, "+0.45%", "at 10%, same clusters; its pre-registered rule passed at both sizes")
stat(s, 9.1, 4.45, 3.73, "33·g bits", "per slot for round two's table: 8.25 at g = 0.25, 16.5 at g = 0.5")
note(s, 9.1, 5.8, 3.73, 0.8, "Baseline: the authors' libCacheSim (commit 0861f82), the same build for every SIEVE "
     "number here.", size=12, italic=False)

# ============================================================================================ slide 4 (headroom)
H = FIG["headroom"]
assert len(H["0.001"]) == 42 and len(H["0.1"]) == 40
s = content_slide(
    "Before building: another online policy beats SIEVE on 40 of 42 small-cache cells; at 10% the median gap is 0.55%",
    "Urcyle",
    "Measured before any variant was written, against eleven other online policies on every reproduced trace. The gap is "
    "SIEVE's miss ratio above the best policy, as a share of the best policy's. At the 0.1% cache another policy wins on "
    "40 of 42 non-degenerate cells, with a median gap of 2.90% over all 42. At 10% SIEVE is best or tied on 14 of 40; where "
    "it is beaten, the median gap is 2.25% and the largest is 24.57%, on Twitter cluster 34, where LHD wins. Against "
    "Belady's offline optimum on the Meta CDN traces SIEVE is 13.7 to 15.2% above at 0.1%. That room is real but far "
    "larger than one extra bit can close. Sources: headroom.csv, belady_prefix.csv.")
column_chart(s, 0.5, 1.35, 7.4, 5.3, ["0.1% cache (42 cells)", "10% cache (40 cells)"],
             [("median gap, all cells", (round(statistics.median(H["0.001"]), 2), round(statistics.median(H["0.1"]), 2))),
              ("median gap where SIEVE is beaten",
               (round(statistics.median([v for v in H["0.001"] if v > 0]), 2),
                round(statistics.median([v for v in H["0.1"] if v > 0]), 2)))],
             "SIEVE's miss ratio above the best of 11 other online policies (% of best)", [NAVY, ORANGE],
             number_format="0.00")
head(s, 8.3, 1.35, 4.5, "What the headroom says")
stat(s, 8.3, 1.85, 4.53, "40 of 42", "small-cache cells where another online policy beats SIEVE (27 by more than 2%)")
stat(s, 8.3, 3.15, 4.53, "26 of 40", "large-cache cells where SIEVE is beaten; largest gap 24.57% (Twitter 34, LHD)")
stat(s, 8.3, 4.45, 4.53, "13.7-15.2%", "SIEVE above Belady at 0.1% on the 3 Meta CDN traces (20 M-request prefix)")
note(s, 8.3, 5.8, 4.53, 0.9, "Gap = (m_SIEVE − m_best) / m_best; one degenerate cell excluded. Reproduction data, "
     "not paper values.")

# ============================================================================================ slide 5 (candidates)
s = content_slide(
    "Five candidates, each with an off switch, checked against an independent model after every request", "Urcyle",
    "The fingerprint table is the main candidate. The exact FIFO ghost is round one's mechanism, kept as a comparison. The "
    "adaptive table, the victim rule and the probationary segment were the other candidates we named. Every candidate has an "
    "off setting that must reproduce plain SIEVE exactly. An independent Python model is compared with the C build after "
    "every request: hit, queue order, hand, table and segment. Six deliberately broken copies of the model must each be "
    "caught. The differential test caught two probation defects before any study cell used it. Our review found one gap "
    "the gates missed: when probation is on, the ghost-hit flag is never applied, so the combined configuration never ran "
    "the ghost.")
head(s, 0.5, 1.35, 6.0, "The candidates")
table(s, 0.5, 1.85, [1.75, 3.15, 1.05], [
    ["parameter", "mechanism", "bits/slot"],
    ["ghost-fp=g", "direct-mapped table of ⌊g·C⌋ 32-bit fingerprints; a hit re-admits visited", "33·g"],
    ["ghost-ratio=g", "exact FIFO of the last g·C evicted ids (SIEVE-G)", "~64·g + hash"],
    ["ghost-adapt=lo:hi", "fingerprint table whose usable size moves between lo and hi", "as ghost-fp"],
    ["victim-k=k", "skip a victim the table remembers; take the next unvisited", "0"],
    ["probation=a", "FIFO of ⌊a·C⌋ objects in front; a hit there promotes visited", "≈ 65·a"],
], row_h=0.66, size=11)
head(s, 6.5, 1.35, 6.3, "Correctness gates (run before any evaluation)")
gate(s, 6.5, 1.85, 6.33, "G1", "Off settings = SIEVE", "g = 0, a = 0, k = 1 reproduce plain SIEVE exactly", "PASS", GREEN)
gate(s, 6.5, 2.93, 6.33, "G2", "Per-request differential test",
     "C build vs independent model: hit, queue, hand, table, segment", "PASS", GREEN)
gate(s, 6.5, 4.01, 6.33, "G3", "Mutants are caught", "six deliberately broken model copies, each detected", "PASS", GREEN)
gate(s, 6.5, 5.09, 6.33, "G4", "Combined probation + ghost",
     "ghost flag ignored on the probation path: 18 cells identical to probation alone", "NOT MET", AMBER)
note(s, 6.5, 6.15, 6.33, 0.7, "G2 caught two probation defects before any study cell: an object linked into both lists, "
     "and a hand walk that followed a NULL tail. G4 was found in our 2026-12-06 review.")

# ============================================================================================ slide 6 (development)
D = FIG["dev"]
sizes = ["0.25", "0.5", "1.0", "2.0", "4.0"]
s = content_slide(
    "On development traces the gain grows with the table on Meta CDN, but Wiki turns negative past 1.0", "Urcyle",
    "Nine development traces. At the 10% cache the three Meta CDN traces gain more as the table grows, up to +2.38% at four "
    "times the cache, which costs 132 bits per slot. The development Wiki trace is positive up to a table of 1.0 (+1.61, "
    "+1.63, +0.88) and negative at 2 and 4. The adaptive table returned about half the gain of the static one; the victim "
    "rule moved 21 victims in 19.4 million evictions; probation lost on every CDN cell and helped only where SIEVE loses to "
    "FIFO. Amendment 8 froze ghost-fp=0.5. The protocol's validation split, which held a second Wiki trace, was never run, "
    "and that omission was not recorded at the time.")
column_chart(s, 0.5, 1.35, 7.6, 5.3, ["0.25", "0.5", "1", "2", "4"],
             [(lab, tuple(D[f"{lab}|0.1"]["points"][g] for g in sizes))
              for lab in ("CDN reag", "CDN rprn", "CDN rnha", "Wiki 2019t")],
             "Development, 10% cache: % fewer misses than SIEVE, by table size",
             [NAVY, RGBColor(0x4A, 0x6A, 0x96), MUTED, FP1], number_format="0.0", label_size=8)
head(s, 8.4, 1.35, 4.4, "What development showed")
text(s, 8.4, 1.8, 4.43, 2.85, [
    [("Meta CDN: ", {"bold": True}), ("up to +2.38% at 10% with a 4.0 table, but that costs 132 bits per slot.", {})],
    [("Wiki 2019t: ", {"bold": True}), ("+1.61 / +1.63 / +0.88% at 10% for 0.25 / 0.5 / 1.0; negative at 2 and 4.", {})],
    [("Others: ", {"bold": True}), ("adaptive table about half the gain; victim rule inert; probation −0.4 to −3.1% on "
                                     "CDN, +18.3% only on Twitter 50.", {})]], size=12)
card(s, 8.4, 4.75, 4.43, 0.9, name="frozen card")
text(s, 8.55, 4.82, 4.1, 0.3, "Frozen: ghost-fp=0.5 (amendment 8)", size=13, bold=True, color=MSO_THEME_COLOR.TEXT_2,
     space_after=0)
text(s, 8.55, 5.15, 4.1, 0.45, "16.5 bits per slot; the single finalist for the sealed test", size=11, space_after=0)
card(s, 8.4, 5.8, 4.43, 0.9, name="validation card")
text(s, 8.55, 5.87, 2.85, 0.3, "Validation split never run", size=13, bold=True, color=MSO_THEME_COLOR.TEXT_2,
     space_after=0)
text(s, 8.55, 6.2, 2.85, 0.45, "wiki_2016u + 7 clusters; the omission was not recorded", size=11, space_after=0)
pill(s, 11.5, 6.05, "NOT MET", AMBER)

# ============================================================================================ slide 7 (protocol)
s = content_slide(
    "Protocol: freeze on development data, then one sealed test under two rules written in advance", "Urcyle",
    "The protocol was committed before any candidate ran. Develop on nine traces, freeze one finalist, then run five sealed "
    "traces once. The sealed traces were verified by SHA-256 and by a decompressed-stream hash, which caught one corrupt "
    "download of the right length. Rule A is the claim 'improves SIEVE', with six conditions. Rule B is a narrow claim. The "
    "0.25 and 1.0 tables were added as a reported sensitivity that cannot change the verdict. Our review found that the "
    "rule script pooled the two sizes into one mean and skipped a Rule B condition, and that the pre-seal script read "
    "Rule B more narrowly than its text. We follow the text.")
head(s, 0.5, 1.35, 7.9, "Three steps, in this order")
for i, (num, label, body, dark) in enumerate([
        ("1", "Develop", "9 traces: 3 Meta CDN, Wiki 2019t and Twitter 10, 26, 45, 50, 53; tables 0.25 to 4.0 at "
                         "both cache sizes", False),
        ("2", "Freeze", "Amendment 8: ghost-fp=0.5 is the single finalist; the validation split was skipped "
                        "unrecorded", False),
        ("3", "Test once", "5 sealed traces: Twitter 29, 41, Wiki 2019u, Tencent Photo 1, 2; each verified by hash",
         True)]):
    bx = 0.5 + i * 2.75
    rect(s, bx, 1.85, 2.45, 1.55, NAVY if dark else MSO_THEME_COLOR.BACKGROUND_2, adj=0.05, name=f"step {num}")
    rect(s, bx + 0.18, 2.0, 0.46, 0.46, ORANGE, shape=MSO_SHAPE.OVAL)
    text(s, bx + 0.18, 2.0, 0.46, 0.46, num, size=16, bold=True, color=WHITE, anchor="ctr", align=PP_ALIGN.CENTER,
         space_after=0)
    text(s, bx + 0.78, 2.0, 1.55, 0.46, label, size=16, bold=True,
         color=WHITE if dark else MSO_THEME_COLOR.TEXT_2, anchor="ctr", space_after=0)
    text(s, bx + 0.18, 2.58, 2.12, 0.78, body, size=11, color=WHITE if dark else MSO_THEME_COLOR.TEXT_1,
         space_after=0)
    if i < 2:
        rect(s, bx + 2.5, 2.47, 0.2, 0.3, NAVY, shape=MSO_SHAPE.CHEVRON)
head(s, 0.5, 3.65, 7.9, "Decision rules, fixed before any sealed run")
for bx, w, name, sub, conds in (
        (0.5, 4.2, "Rule A", "\"improves SIEVE\"", [
            "median ≥ +2% at 0.1%", "median ≥ 0 at 10%", "mean > 0 at each size", "no cell below −2%",
            "at most ¼ of cells lose", "≤ 8 bits per slot, or the true cost reported"]),
        (4.9, 3.55, "Rule B", "narrow, 0.1% claim", [
            "median ≥ +1% at 0.1%", "mean > 0 at 0.1%", "no cell below −3%",
            "fewer losing cells than cells where SIEVE trails the best other policy"])):
    card(s, bx, 4.1, w, 2.65, name=f"{name} card")
    text(s, bx + 0.2, 4.22, w - 0.4, 0.35, [[(name + "  ", {"bold": True, "size": 15, "color": MSO_THEME_COLOR.TEXT_2}),
                                            (sub, {"size": 12, "italic": True})]], space_after=0)
    text(s, bx + 0.2, 4.68, w - 0.4, 2.0,
         [[(f"({k + 1})\t", {"bold": True, "color": MSO_THEME_COLOR.ACCENT_1}), (c, {})] for k, c in enumerate(conds)],
         size=12, space_after=5, hang=0.38)
head(s, 8.75, 1.35, 4.1, "Experimental setup")
rows = [("Simulator", "libCacheSim at the authors' commit 0861f82; cold start, one thread, object sizes ignored"),
        ("Cache sizes", "0.1% and 10% of each trace's distinct objects"),
        ("Metric", "(m_SIEVE − m_variant) / m_SIEVE; positive means fewer misses"),
        ("Sensitivity", "tables 0.25 and 1.0 added by amendment 10; reported, cannot change the verdict"),
        ("Cost", "33·g bits per slot: 8.25 at 0.25, 16.5 at 0.5, 33 at 1.0")]
for i, (k, v) in enumerate(rows):
    y = 1.85 + i * 0.98
    if i:
        line = rect(s, 8.75, y - 0.1, 4.08, 0.012, GRID, shape=MSO_SHAPE.RECTANGLE, name="divider")
    text(s, 8.75, y, 4.08, 0.28, k, size=12, bold=True, color=MSO_THEME_COLOR.TEXT_2, space_after=0)
    text(s, 8.75, y + 0.3, 4.08, 0.55, v, size=12, space_after=0)

# ============================================================================================ slide 8 (test 1)
SE = FIG["sealed"]
traces = ["Twitter 29", "Twitter 41", "Wiki 2019u", "Tencent 1", "Tencent 2"]
s = content_slide(
    "Test 1 against the replicated SIEVE baseline: the frozen finalist fails on one Wiki trace", "Kevin",
    "The table puts every sealed result next to the replicated SIEVE baseline from Presentation II, as miss ratios. Five sealed traces, three table sizes plus plain SIEVE, both cache sizes: 40 runs, none missing. Three traces gain at every setting. "
    "Twitter 41 gains 14.1% at 0.1%, which takes SIEVE from worse than FIFO to better. Wiki 2019u loses at 10% at every "
    "size, more as the table grows: −2.17, −4.51, −8.09%. The frozen finalist, 0.5, fails Rule A on condition 3, because its "
    "mean at 10% is −0.415%, and on condition 4, its worst cell. As worded, it fails Rule B on the same cell. The rule script "
    "committed before the seal applied Rule B's worst-cell bound to 0.1% cells only; under that reading it would pass at "
    "0.1%. We follow the protocol text and report the alternative. The 0.25 table misses Rule A only on its worst cell and "
    "meets Rule B, but it was a sensitivity, so that is exploratory. The development Wiki trace had gained 1.6% at the same "
    "setting, so this loss was not predicted.")
head(s, 0.5, 1.35, 7.4, "Miss ratio against the replicated SIEVE baseline")
rows = [["trace", "cache", "SIEVE (baseline)", "ghost 0.25", "ghost 0.5 (frozen)", "change, 0.5"]]
fills = {}
for t in traces:
    for frac, lab in (("0.001", "0.1%"), ("0.1", "10%")):
        cell = SE[f"{t}|{frac}"]
        mr = lambda g: cell["sieve_mr"] * (1 - cell[g] / 100)  # rel = (m_SIEVE - m_ghost) / m_SIEVE
        rows.append([t, lab, f"{cell['sieve_mr']:.4f}", f"{mr('0.25'):.4f}", f"{mr('0.5'):.4f}", f"{cell['0.5']:+.2f}%".replace("-", "−")])
        if cell["0.5"] < 0:
            fills[(len(rows) - 1, 5)] = RED if cell["0.5"] < -2 else AMBER
        elif cell["0.5"] >= 1:
            fills[(len(rows) - 1, 5)] = GREEN
table(s, 0.5, 1.85, [1.45, 0.8, 1.45, 1.15, 1.45, 1.1], rows, row_h=0.4, size=11, fills=fills)
note(s, 0.5, 6.48, 7.4, 0.3, "Miss ratio = misses / requests, both cold-start runs on the same trace and capacity; "
     "change = fewer misses than SIEVE.", size=10)
head(s, 8.2, 1.35, 4.6, "The verdict, applied as written")
table(s, 8.2, 1.85, [1.65, 0.85, 1.05, 1.08], [
    ["setting", "bits", "Rule A", "Rule B"],
    ["0.5 (frozen)", "16.5", "FAIL (3, 4)", "FAIL (3)"],
    ["0.25 (sens.)", "8.25", "FAIL (4)", "meets*"],
    ["1.0 (sens.)", "33.0", "FAIL (3, 4)", "FAIL (3)"],
], row_h=0.42, size=11, fills={(1, 2): RED, (1, 3): RED, (2, 2): RED, (2, 3): AMBER, (3, 2): RED, (3, 3): RED})
text(s, 8.2, 3.7, 4.63, 2.0, [
    [("Mean at 10%: ", {"bold": True}), ("+0.051% (0.25), −0.415% (0.5), −1.058% (1.0); condition 3 needs > 0 at "
                                          "each size.", {})],
    [("Worst cell: ", {"bold": True}), ("Wiki 2019u at 10%: −2.168 / −4.511 / −8.094%.", {})],
    [("*Exploratory: ", {"bold": True}), ("0.25 was a reported sensitivity (amendment 10), and 8.25 bits is over the "
                                           "budget.", {})]], size=12)
card(s, 8.2, 5.75, 4.63, 0.95, name="ambiguity card")
text(s, 8.35, 5.82, 4.35, 0.85, "The pre-seal script read Rule B's −3% bound as 0.1% cells only; under that reading 0.5 "
     "would meet it at 0.1%. We follow the protocol text and report both.", size=11, space_after=0)

# ============================================================================================ slide 9 (why Wiki loses)
DIAG = {(r["trace"], r["fraction"], r["params"]): r
        for r in json.loads((STUDY / "local_results/closing/summary.json").read_text())["diag"]}
assert all(r["reproduces_study_binary"] for r in DIAG.values()), "a diagnostic run did not reproduce the study binary"
D = [("Wiki 2019u 10%", DIAG[("wiki_2019u", "0.1", "ghost-fp=0.5")]),
     ("Wiki 2019t 10%", DIAG[("wiki_2019t", "0.1", "ghost-fp=0.5")]),
     ("Wiki 2019u 0.1%", DIAG[("wiki_2019u", "0.001", "ghost-fp=0.5")]),
     ("Wiki 2019t 0.1%", DIAG[("wiki_2019t", "0.001", "ghost-fp=0.5")])]
K19U, K19T = D[0][1]["kappa_other_hits_lost_per_wasted"], D[1][1]["kappa_other_hits_lost_per_wasted"]
assert (round(K19U, 2), round(K19T, 2)) == (1.06, 0.30), "diagnostic records disagree with the deck's text"
G = FIG["share_of_gap"]
s = content_slide(
    "Why Wiki 2019u loses: each wasted re-admission costs about one hit elsewhere", "Kevin",
    "diagnosis")
column_chart(s, 0.5, 1.35, 7.6, 5.3, [lab for lab, _ in D],
             [("rescued (gain)", tuple(100 * r["rescued_share"] for _, r in D)),
              ("wasted (cost)", tuple(100 * r["wasted_share"] for _, r in D)),
              ("redundant", tuple(100 * r["redundant_share"] for _, r in D))],
             "Ghost table 0.5 × C: fate of each re-admitted object (% of re-admissions)", [GREEN, RED, MUTED],
             number_format="0")
head(s, 8.4, 1.35, 4.4, "Same shares, different cost")
stat(s, 8.4, 1.85, 4.43, f"κ = {K19U:.2f}", f"other hits lost per wasted lap: Wiki 2019u at 10%, which loses "
     f"{-D[0][1]['rel_pct']:.1f}%. On Wiki 2019t, which gains {D[1][1]['rel_pct']:.1f}%, κ is {K19T:.2f}")
stat(s, 8.4, 3.15, 4.43, "Not supported", "our pre-stated hypothesis: the losing cell does not have the lowest "
     "rescued-to-wasted ratio (0.59 vs 0.65)")
HAND = {}
for f in (STUDY / "local_results/closing/runs").glob("d5_*.json"):
    r = json.loads(f.read_text())
    h = r["hand_rank"]
    HAND[(r["job"]["trace"], bool(r["job"].get("params")))] = 100 * h["young1"] / h["evictions"]
y50, y50g = HAND[("twitter_cluster50", False)], HAND[("twitter_cluster50", True)]
y19u, y19ug = HAND[("wiki_2019u", False)], HAND[("wiki_2019u", True)]
assert (round(y50, 1), round(y50g, 1), round(y19u, 1), round(y19ug, 1)) == (63.4, 1.2, 19.6, 5.9)
stat(s, 8.4, 4.45, 4.43, f"{y50:.0f}% → {y50g:.0f}%", f"of victims taken from the newest 1% of the queue, Twitter 50 "
     f"(SIEVE → ghost). Wiki 2019u: {y19u:.0f}% → {y19ug:.0f}%, and it still loses")
note(s, 8.4, 5.8, 4.43, 0.9, "Post hoc diagnostic builds; each reproduces the study binary's miss count exactly. "
     "κ = (rescued − net hits gained) / wasted. A pinned hand is common to gaining and losing traces.")


# ============================================================================================ slide 10 (test 2)
S2 = json.loads((STUDY / "local_results/closing/summary.json").read_text())["sealed2"]
assert S2["n_cells"] == 30, "sealed set 2 is incomplete"


def s2_short(t: str) -> str:
    return t.replace("cloudphysics_", "CP ").replace("twitter_cluster", "Tw ").replace("_sample10", "") \
            .replace("wiki_2016u", "Wiki 2016u")


s2_traces = sorted({c["trace"] for c in S2["cells"]}, key=lambda t: (not t.startswith("wiki"), not t.startswith("tw"), t))
s2_val = {(c["trace"], c["fraction"]): c["rel_pct"] for c in S2["cells"]}
verdict = "passes Rule A" if S2["rule_a_pass"] else ("meets only Rule B" if S2["rule_b_pass"] else "fails both rules")
s = content_slide(f"Test 2, 15 untouched traces: the 0.25 ghost {verdict}", "Kevin", "sealed set 2")
column_chart(s, 0.5, 1.35, 7.6, 5.45, [s2_short(t) for t in s2_traces][::-1],
             [("0.1% cache", tuple(s2_val[(t, "0.001")] for t in s2_traces[::-1])),
              ("10% cache", tuple(s2_val[(t, "0.1")] for t in s2_traces[::-1]))],
             "Test 2, ghost-fp=0.25: % fewer misses than SIEVE", [FP1, MUTED],
             kind=XL_CHART_TYPE.BAR_CLUSTERED, labels=False)
head(s, 8.4, 1.35, 4.4, "Declared before download")
stat(s, 8.4, 1.85, 4.43, f"{S2['median_small']:+.2f}%", f"median at 0.1% (Rule A needs +2%); mean "
     f"{S2['mean_small']:+.2f}%")
stat(s, 8.4, 3.15, 4.43, f"{S2['median_large']:+.2f}%", f"median at 10%; mean {S2['mean_large']:+.2f}%; worst cell "
     f"{S2['worst']:+.2f}%; {S2['losses']} of 30 cells lose")
failed_a = [k.split("_")[0] for k, v in S2["rule_a"].items() if v is not True]
stat(s, 8.4, 4.45, 4.43, "Rule A: " + ("PASS" if S2["rule_a_pass"] else "FAIL"),
     ("all six conditions hold" if S2["rule_a_pass"] else "fails condition " + ", ".join(failed_a)) +
     "; Rule B: " + ("incomplete" if S2["rule_b_incomplete"] else ("meets" if S2["rule_b_pass"] else "fails")))
note(s, 8.4, 5.8, 4.43, 0.9, "Wiki 2016u, the 6 smallest untouched Twitter clusters, 8 random CloudPhysics traces; "
     "no variant had run on any of them. One run per cell, rules as worded in §5.")

# ============================================================================================ slide 11 (test 3)
RUNDIR = STUDY / "local_results/closing/runs"
S3, S3CMP, S3FAM = {}, {}, {}
for f in RUNDIR.glob("s3*.json"):
    r = json.loads(f.read_text())
    j = r["job"]
    k = (j["trace"], j["fraction"])
    if j["study"] == "sealed3":
        S3.setdefault(k, {})[j["params"] or "base"] = r["counters"]["n_miss"]
        S3FAM[k] = j["extra"]["family"]
    elif j["study"] == "sealed3cmp":
        S3CMP.setdefault(k, {})[j["extra"]["label"]] = r["counters"]["n_miss"]
sgn = lambda x: f"{x:+.2f}".replace("-", "−")  # U+2212, as in the paper
S3REL = {k: 100 * (v["base"] - v["ghost-fp=0.25"]) / v["base"] for k, v in S3.items() if len(v) == 2}
assert len(S3REL) == 48, "test 3 is incomplete"


def s3_rel(k, lab):
    return 100 * (S3[k]["base"] - S3CMP[k][lab]) / S3[k]["base"]


def s3_short(t: str) -> str:
    return (t.replace("alibaba_", "Ali ").replace("cloudphysics_", "CP ").replace("metastorage_block_traces_", "mStor ")
            .replace("tencentblock_", "TBlk ").replace("twitter_cluster", "Tw ").replace("_sample10", ""))


s3_traces = sorted({k[0] for k in S3REL}, key=lambda t: (S3FAM[(t, "0.001")], t))
small3 = sorted(v for k, v in S3REL.items() if k[1] == "0.001")
large3 = sorted(v for k, v in S3REL.items() if k[1] == "0.1")
gains3 = sum(v > 0 for v in S3REL.values())
worst3 = min(S3REL, key=S3REL.get)
assert (gains3, round(statistics.median(small3), 2), round(statistics.median(large3), 2), round(small3[7], 2),
        round(large3[7], 2), round(S3REL[worst3], 2)) == (46, 0.83, 1.73, 0.51, 0.06, -2.15), "test 3 records disagree"
s = content_slide("Third held-out test, 24 new traces: the unchanged 0.25 ghost passes the consistency rule", "Kevin",
                  "test 3")
column_chart(s, 0.5, 1.35, 7.6, 5.45, [s3_short(t) for t in s3_traces][::-1],
             [("0.1% cache", tuple(S3REL[(t, "0.001")] for t in s3_traces[::-1])),
              ("10% cache", tuple(S3REL[(t, "0.1")] for t in s3_traces[::-1]))],
             "Test 3, ghost-fp=0.25: % fewer misses than SIEVE", [FP1, MUTED],
             kind=XL_CHART_TYPE.BAR_CLUSTERED, labels=False)
head(s, 8.4, 1.35, 4.4, "Rule C, written after tests 1 and 2")
stat(s, 8.4, 1.85, 4.43, f"{gains3} of 48", f"cells gain (rule: ≥ 80%); worst {sgn(S3REL[worst3])}%, "
     f"{s3_short(worst3[0])} at 10% (rule: ≥ −3%)")
stat(s, 8.4, 3.15, 4.43, f"{statistics.median(small3):+.2f}% / {statistics.median(large3):+.2f}%",
     f"median at 0.1% / 10%; one-sided 95% lower bounds {small3[7]:+.2f}% and {large3[7]:+.2f}% are both positive")
stat(s, 8.4, 4.45, 4.43, "Rule C: PASS", "every family median ≥ −1%; cost reported: 8.25 bits per slot")
note(s, 8.4, 5.8, 4.43, 0.9, "Alibaba, Tencent block, CloudPhysics reserves, Twitter 4 and 11, metaStorage 2-5, drawn "
     "before download. A consistency claim: the gain is no larger than in test 2.")

# ============================================================================================ slide 12 (S3-FIFO, cost)
fewer = lambda lab, f: sum(1 for k in S3REL if k[1] == f and S3[k]["ghost-fp=0.25"] < S3CMP[k][lab])
F_D = (fewer("s3fifod", "0.001"), fewer("s3fifod", "0.1"))
F_S = (fewer("s3fifo", "0.001"), fewer("s3fifo", "0.1"))
assert (F_D, F_S) == ((1, 13), (9, 15)), "test 3 comparison records disagree"
med = lambda lab, f: statistics.median(s3_rel(k, lab) for k in S3REL if k[1] == f)
TP = STUDY / "local_results/throughput"
DRAFT = os.environ.get("DRAFT") == "1"
if (TP / "summary_round3.json").is_file():
    RAT = {(r["comparison"], r["capacity"], int(r["threads"])): float(r["ratio_of_medians"])
           for r in csv.DictReader((TP / "throughput_ratios_all_round3.csv").open())}
    COST = {r["policy"]: r for r in json.loads((TP / "summary_round3.json").read_text())["costs"]}
else:
    assert DRAFT, "round-3 throughput results missing; build with DRAFT=1 for a draft deck"
    RAT, COST = {}, {}
s = content_slide("Against S3-FIFO: its adaptive variant still has fewer misses on 23 of 24 small-cache cells",
                  "Kevin", "s3fifo")
column_chart(s, 0.5, 1.35, 7.6, 5.3, ["0.1% cache", "10% cache"],
             [("ghost 0.25", (statistics.median(small3), statistics.median(large3))),
              ("S3-FIFO", (med("s3fifo", "0.001"), med("s3fifo", "0.1"))),
              ("S3FIFOd", (med("s3fifod", "0.001"), med("s3fifod", "0.1")))],
             "Test 3, median % fewer misses than SIEVE (24 traces, same capacity)", [FP1, ORANGE, NAVY],
             number_format="0.00")
head(s, 8.4, 1.35, 4.4, "Miss ratio, then cost")
stat(s, 8.4, 1.85, 4.43, f"{F_D[0]} and {F_D[1]} of 24", "test-3 cells at 0.1% and 10% where the ghost has fewer "
     f"misses than S3FIFOd (S3-FIFO: {F_S[0]} and {F_S[1]})")


def ratio_text(cmp_, cap):
    vals = [RAT.get((cmp_, cap, t)) for t in (1, 8)]
    return "pending" if None in vals else f"{vals[0]:.2f} / {vals[1]:.2f}"


stat(s, 8.4, 3.15, 4.43, ratio_text("sieve_ghost / sieve", "large"),
     "throughput of SIEVE + ghost over SIEVE at 1 / 8 threads, 100k objects per thread; S3-FIFO over SIEVE "
     + ratio_text("s3fifo / sieve", "large"))
hit = lambda p: f"{float(COST[p]['ns_per_hit_median']):.0f}" if p in COST else "?"
miss = lambda p: f"{float(COST[p]['ns_per_miss_median']):.0f}" if p in COST else "?"
stat(s, 8.4, 4.45, 4.43, f"{hit('sieve')} / {hit('sieve_ghost')} / {hit('s3fifo')} ns",
     f"per hit, SIEVE / ghost / S3-FIFO, one thread; per miss {miss('sieve')} / {miss('sieve_ghost')} / "
     f"{miss('s3fifo')} ns")
note(s, 8.4, 5.8, 4.43, 0.9, "4 cores, 8 hardware threads, other applications closed or paused; 7 passes, shuffled. "
     "The ghost is the cheaper change to SIEVE, not the better cache.")

# ============================================================================================ slide 13 (discussion)
s = content_slide(
    "Discussion: a consistent, cheap repair for SIEVE, not a better cache than S3-FIFO", "Kevin",
    "discussion")
cols = [("What held", GREEN, [
            f"Test 3: the unchanged 0.25 table gains on {gains3} of 48 new cells; Rule C passes.",
            "Twitter 41: SIEVE goes from worse than FIFO to better (+14.1%).",
            f"Where the hand is pinned near the head, the ghost moves it: {y50:.0f}% → {y50g:.0f}% of victims from the "
            "newest 1%."]),
        ("What didn't", RED, [
            "The frozen finalist fails Rule A (3, 4) and Rule B as worded.",
            f"Test 2: median {S2['median_small']:+.2f}% at 0.1% fails both median rules.",
            "Our guess for the Wiki loss was wrong, and so was half of our hand prediction.",
            f"S3FIFOd has fewer misses on {24 - F_D[0]} of 24 small-cache cells."]),
        ("Our errors, fixed", AMBER, [
            "Panel caches sized from the wrong count: all 210 cells re-run.",
            "Fig. 4 read at label centres, 0.0017 high: corrected to the ticks.",
            "The rule script pooled sizes; the old PDF dropped minus signs.",
            "The validation split was skipped and the skip not recorded."])]
for i, (label, dot, items) in enumerate(cols):
    bx = 0.5 + i * 4.18
    card(s, bx, 1.35, 3.97, 3.9, name=label)
    rect(s, bx + 0.2, 1.52, 0.32, 0.32, dot, shape=MSO_SHAPE.OVAL)
    text(s, bx + 0.62, 1.48, 3.2, 0.4, label, size=17, bold=True, color=MSO_THEME_COLOR.TEXT_2, anchor="ctr",
         space_after=0)
    text(s, bx + 0.2, 2.0, 3.6, 3.15, items, size=13, bullets=True, space_after=9)
rect(s, 0.5, 5.45, 12.33, 1.3, NAVY, adj=0.08, name="conclusion card")
text(s, 0.75, 5.53, 11.85, 1.15, [[("Conclusion: ", {"bold": True, "color": ORANGE}),
     ("at 8.25 bits per slot, re-admitting returning victims visited improves SIEVE consistently on traces it never saw "
      f"({gains3} of 48 cells, worst {sgn(S3REL[worst3])}%), with typical gains near 1%. It does not beat S3-FIFO's "
      "adaptive variant on miss ratio.", {"bold": False, "color": WHITE})]], size=14, anchor="ctr",
     space_after=0)

# ============================================================================================ slide 14 (thank you)
s = prs.slides.add_slide(DARK)
set_title(s, "Thank you", 44)
text(s, 0.9, 3.55, 11.0, 1.0, ["Every number in this talk comes from a saved log or CSV and is re-derived by "
                               "scripts/verify_improvement_numbers.py.",
                               "Corrections and their evidence: docs/review_20261206_errata.md and "
                               "docs/review_20261208_errata.md"], size=18, color=SUB)
text(s, 0.9, 4.75, 8.0, 0.45, "Kevin Arthur   and   Urcyle Umurangamirwa", size=22, bold=True,
     color=MSO_THEME_COLOR.BACKGROUND_1, space_after=0)
queue(s, 8.55, 5.45, 0.6, "ABCDEF", [ORANGE, NAVY, ORANGE, NAVY, NAVY, ORANGE], 4)
s.notes_slide.notes_text_frame.text = "Thank you. We are happy to take questions."

# Speaker notes come from the timed script, so the notes PowerPoint shows and the rehearsed text are the same.
SCRIPT = (HERE / "Speaker-Script.md").read_text()
sections = re.split(r"^## Slide (\d+):[^\n]*\n", SCRIPT, flags=re.M)
notes = {int(sections[i]): sections[i + 1].split("\n---")[0].strip() for i in range(1, len(sections), 2)}
assert sorted(notes) == list(range(1, len(prs.slides) + 1)), "script and deck have different slide counts"
for number, slide in enumerate(prs.slides, 1):
    # unwrap the script's hard line breaks inside a paragraph; keep blank lines between paragraphs
    slide.notes_slide.notes_text_frame.text = re.sub(r"(?<!\n)\n(?!\n)", " ", notes[number].replace("*", ""))

prs.save(str(OUT))
print(f"wrote {OUT} ({len(prs.slides)} slides)")
