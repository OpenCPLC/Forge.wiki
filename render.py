# render.py

"""
Render the wiki pages to PDF: each `<name>.md` becomes `.pdf/<name>.pdf`,
and a `<name>.pl.md` page is set in Polish.
The pages are written for GitHub's wiki:
an image comes from `.img/`, another page goes by its name,
and the metadata hides in an HTML comment, read here as front matter.
Only a file that opens with that comment is a page, so a plan without one stays out.

Usage:
  py render.py           # every page
  py render.py tests.pl  # one page
"""

import re, sys, time, warnings
from pdfmarq.paper import md_to_pdf, lang_style
from xaeian import Print, DIR, FILE, PATH, set_context

sys.stdout.reconfigure(encoding="utf-8")
p = Print()

ROOT = PATH.dirname(__file__)
OUT = ".pdf" # a dot folder: what the pages make, not a page
FONT_DIR = PATH.join(ROOT, ".fonts") # only the faces the pages use, so the wiki renders anywhere
MARGIN = 16 # mm
# `keep_together=False`: long lists and paragraphs flow on instead of leaving half a page empty.
# `mermaid_remote=False`: diagrams render with local `mmdc` only, never on mermaid.ink.
STYLE = dict(font_head="Sora", font_body="IBMPlexSans", font_mono="IBMPlexMono",
  keep_together=False, mermaid_remote=False)
META = re.compile(r"\A<!--\n(.*?\n)-->\n", re.DOTALL) # the metadata GitHub does not show

def pages() -> list[str]:
  """Every page as `<name>`, without `.md`."""
  names = DIR.file_list(".", exts=[".md"], shape="name", deep=False)
  return [PATH.stem(name) for name in sorted(names) if META.match(FILE.load(name))]

def front(text:str) -> str:
  """The metadata out of the page's opening comment, as the front matter pdfmarq reads."""
  return META.sub(r"---\n\1---\n", text, count=1)

def main(args:list[str]) -> int:
  """Render the pages `args` names, or every page; `1` when one of them has no metadata."""
  set_context(root_path=ROOT)
  every = pages()
  unknown = [a for a in args if a not in every]
  if unknown:
    p.err(f"No page with metadata: {', '.join(unknown)}")
    return 1
  chosen = [n for n in every if not args or n in args]
  w = len(str(max(len(chosen) - 1, 0)))
  for idx, page in enumerate(chosen):
    t0 = time.perf_counter()
    out = PATH.resolve(f"{OUT}/{page}.pdf")
    DIR.ensure(out, is_file=True)
    with warnings.catch_warnings(record=True) as caught:
      warnings.simplefilter("always")
      # emoji support would pin `markdown-it-py` back to 3.x, so it stays off without a word
      warnings.filterwarnings("ignore", message="emoji shortcodes")
      lang = "pl" if page.endswith(".pl") else "en"
      md_to_pdf(front(FILE.load(f"{page}.md")), out, style=lang_style(lang, **STYLE),
        margin=MARGIN, base_dir=ROOT, font_dir=FONT_DIR)
    p.inf(f"[{idx:0{w}}] {page}.md → {OUT}/{page}.pdf {time.perf_counter() - t0:.1f}s")
    for found in caught: p.wrn(f"[{idx:0{w}}] {page} | {str(found.message).splitlines()[0]}")
  return 0

if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
