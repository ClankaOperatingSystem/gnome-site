"""Render the current contents of one gnome without contacting a server."""

import argparse
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from pathlib import Path
import posixpath
import re
import subprocess
import sys
from urllib.parse import quote, unquote, urlsplit

import markdown


ID = re.compile(r"[A-Z]+-\d+\Z")
CLAUSE = re.compile(r"^\*\*([A-Z]+-\d+)\. (.+?)\.\*\*", re.MULTILINE)
REQUIRED_POLICY = {"policy_id", "subject", "summary", "evidence"}
# The header fields a policy may leave out, and the value each then
# takes by the subject its evidence names, as bugflow's
# docs/policy-package.md gives them from bugflow v0.0.39. A checked
# policy's model_class is none whatever its subject.
DEFAULTED_FIELDS = ("model_class", "quotable_name", "graded", "quotes_code")
_PARTS = "title, description, commit messages or file paths"
HEADER_DEFAULTS = {
    "pull-request/description": ("medium", "title or description", "yes", "no"),
    "pull-request/scope": ("medium", _PARTS, "yes", "no"),
    "pull-request/commits": ("large", "commit summaries", "yes", "no"),
    "pull-request/patches": (
        "medium", "title, description, commit messages, file paths or patches", "yes", "yes",
    ),
    "document/file": ("medium", "document", "yes", "no"),
    "document/glossary": ("large", "document", "yes", "no"),
    "scope/canon": ("large", "document", "yes", "no"),
}


def fill_defaults(doc: "Document") -> None:
    """Give the policy each header field it leaves out, with the value
    the server gives it, so the site shows the values in force."""
    evidence = doc.one("evidence")
    subject = evidence if "/" in evidence else f"pull-request/{evidence}"
    if subject not in HEADER_DEFAULTS:
        raise InputError(f"{doc.path}: unsupported evidence: {evidence}")
    values = dict(zip(DEFAULTED_FIELDS, HEADER_DEFAULTS[subject]))
    if doc.one("implemented", "judge") == "check":
        values["model_class"] = "none"
    for name, value in values.items():
        doc.fields.setdefault(name, [value])


class InputError(ValueError):
    """The supplied sources cannot produce a faithful site."""


@dataclass
class Document:
    path: Path
    fields: dict[str, list[str]]
    body: str

    def one(self, key: str, default: str = "") -> str:
        return self.fields.get(key, [default])[0]


def read_document(path: Path, required: set[str], repeated=()) -> Document:
    header, separator, body = path.read_text(encoding="utf-8").partition("\n---\n")
    if not separator:
        raise InputError(f"{path}: missing header separator")
    fields: dict[str, list[str]] = {}
    for line in header.splitlines():
        if line.startswith("|") and "commit" in fields:
            fields["commit"][-1] += "\n" + line.removeprefix("|").lstrip()
            continue
        key, colon, value = line.partition(":")
        if not colon or not key or (key in fields and key not in repeated):
            raise InputError(f"{path}: invalid or duplicate header line: {line}")
        fields.setdefault(key, []).append(value.strip())
    if required - fields.keys():
        raise InputError(f"{path}: missing fields: {', '.join(sorted(required - fields.keys()))}")
    return Document(path, fields, body)


def identifier(value: str) -> str:
    if not ID.fullmatch(value):
        raise InputError(f"Invalid identifier: {value}")
    return value


def within(root: Path, name: str) -> Path:
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise InputError(f"Source escapes the repository: {name}")
    return path


def md(text: str) -> str:
    # Treat source HTML as text. Examples and instructions are content, never scripts.
    renderer = markdown.Markdown(extensions=["tables", "fenced_code"])
    renderer.preprocessors.deregister("html_block")
    renderer.inlinePatterns.deregister("html")
    rendered = renderer.convert(text)
    return re.sub(r"(</?h)([1-6])(>)", lambda m: f"{m[1]}{min(int(m[2]) + 1, 6)}{m[3]}", rendered)


CSS = """
:root { color-scheme: light; --ink:#202c36; --muted:#52616d; --line:#d7dedf;
  --accent:#075b60; --paper:#fffefb; background:#f3f5f3; color:var(--ink); }
* { box-sizing:border-box; }
body { margin:0; font:16px/1.65 system-ui,sans-serif; }
a { color:var(--accent); text-underline-offset:.18em; overflow-wrap:anywhere; }
a:hover { color:#123d41; }
a:focus-visible { outline:3px solid #dc9c33; outline-offset:3px; }
header { background:var(--paper); border-bottom:1px solid var(--line); padding:1rem 2rem; }
header a { font-weight:650; text-decoration:none; }
.layout { display:grid; grid-template-columns:15rem minmax(0,1fr); max-width:90rem; margin:auto; }
nav { padding:2rem 1.5rem; align-self:start; position:sticky; top:0; max-height:100vh; overflow:auto; }
nav a { display:block; padding:.35rem .5rem; border-radius:3px; text-decoration:none; }
nav a[aria-current=page] { background:#dfeae6; font-weight:650; }
nav .group { margin-top:1.2rem; font-size:.8rem; text-transform:uppercase; letter-spacing:.08em; color:var(--muted); }
main { background:var(--paper); padding:2.5rem 3rem; min-width:0; min-height:85vh; }
article { max-width:58rem; }
h1 { font:600 clamp(1.8rem,3vw,2.5rem)/1.2 system-ui,sans-serif; margin:0 0 1rem; letter-spacing:-.025em; }
h2 { margin-top:2rem; line-height:1.3; } h3 { line-height:1.4; }
.lead { font-size:1.15rem; color:var(--muted); }
.meta,footer { font-size:.85rem; color:var(--muted); }
footer { margin-top:3rem; padding-top:1rem; border-top:1px solid var(--line); }
table { border-collapse:collapse; width:100%; margin:1rem 0; }
th,td { border-bottom:1px solid var(--line); text-align:left; padding:.6rem; vertical-align:top; overflow-wrap:anywhere; }
th { font-weight:600; } .fields th { width:12rem; }
table:not(.fields):not(.catalogue) th:first-child { white-space:nowrap; }
.fields { table-layout:fixed; }
.examples th:first-child { white-space:normal !important; }
.examples ul { margin:0; padding-left:1.2rem; }
.examples td:nth-child(2) { white-space:nowrap; }
pre { padding:1rem; background:#eef2ef; overflow:auto; font-size:.85rem; }
code { font-size:.9em; } blockquote { border-left:3px solid var(--line); margin-left:0; padding-left:1rem; }
section { scroll-margin-top:1rem; } section:target { background:#fff4d9; }
details { border:1px solid var(--line); padding:1rem; margin:1rem 0; }
summary { cursor:pointer; font-weight:600; }
.skip { position:absolute; left:-9999px; } .skip:focus { left:1rem; top:1rem; background:white; padding:1rem; }
.reader-paths { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:1rem; margin:2rem 0; }
.reader-paths section { border-top:3px solid var(--accent); padding:.5rem .8rem; background:#f1f5f2; }
.reader-paths h2 { font-size:1.2rem; margin:.5rem 0; }
.reader-paths p { font-size:.95rem; }
.actions { border-top:1px solid var(--line); margin-top:2rem; }
.preview { color:var(--muted); font-size:.85rem; }
.example-text { white-space:pre-wrap; overflow-wrap:anywhere; font:inherit; }
@media(max-width:760px) { .layout { display:block; } nav { position:static; max-height:none; padding:1rem; }
 nav .policies { display:none; } nav a { display:inline-block; } main { padding:1.5rem; } header { padding:1rem; }
 .fields th { width:8rem; }
 .examples thead { display:none; }
 .examples, .examples tbody, .examples tr, .examples th, .examples td { display:block; }
 .examples tr { padding:.75rem 0; border-bottom:1px solid var(--line); }
 .examples th, .examples td { border:0; padding:.2rem 0; }
 .examples td::before { content:attr(data-label) ": "; font-weight:600; }
 .catalogue thead { display:none; }
 .catalogue, .catalogue tbody, .catalogue tr, .catalogue th, .catalogue td { display:block; }
 .catalogue tr { padding:.75rem 0; border-bottom:1px solid var(--line); }
 .catalogue th, .catalogue td { border:0; padding:.2rem 0; }
 .catalogue td::before { content:"Method: "; color:var(--muted); }
 .reader-paths { grid-template-columns:1fr; }
 }
"""


class Site:
    def __init__(self, source: Path, doctrine: str, policies: str, repository: str,
                 revision: str, title: str, content: Path | None = None,
                 preview_content: Path | None = None):
        self.source = source.resolve()
        if not re.fullmatch(r"[0-9a-f]{40}", revision):
            raise InputError("Revision must be a full Git commit hash")
        url = urlsplit(repository)
        if url.scheme != "https" or not url.netloc or url.query or url.fragment:
            raise InputError("Repository must be an HTTPS source repository URL")
        self.repository = repository.rstrip("/")
        self.revision = revision
        self.title = title
        self.input_paths = ["manifest.md", doctrine, policies, "cases"]
        self.manifest = read_document(within(self.source, "manifest.md"),
                                      {"agent_id", "summary", "subjects", "policies"})
        if any(not self.manifest.one(key) for key in ("agent_id", "summary", "subjects", "policies")):
            raise InputError("Manifest has an empty required field")
        self.doctrine = sorted(within(self.source, doctrine).glob("*.md"))
        if not self.doctrine:
            raise InputError("No doctrine files found")
        self.clauses: dict[str, tuple[Path, str]] = {}
        for path in self.doctrine:
            within(self.source, str(path.relative_to(self.source)))
            for match in CLAUSE.finditer(path.read_text(encoding="utf-8")):
                key = match[1]
                if key in self.clauses:
                    raise InputError(f"Duplicate clause: {key}")
                self.clauses[key] = (path, match[2])
        if not self.clauses:
            raise InputError("No doctrine clauses found")
        self.policies: dict[str, Document] = {}
        for path in sorted(within(self.source, policies).glob("*.md")):
            within(self.source, str(path.relative_to(self.source)))
            doc = read_document(path, REQUIRED_POLICY, ("clause",))
            fill_defaults(doc)
            key = identifier(doc.one("policy_id"))
            if key in self.policies:
                raise InputError(f"Duplicate policy: {key}")
            for name in (*REQUIRED_POLICY, *DEFAULTED_FIELDS):
                if not doc.one(name):
                    raise InputError(f"{key}: empty {name}")
            for name, choices in {
                "model_class": {"none", "small", "medium", "large"},
                "graded": {"yes", "no"}, "quotes_code": {"yes", "no"},
                "ceiling": {"warn", "fail"}, "implemented": {"judge", "check"},
            }.items():
                if name in doc.fields and doc.one(name) not in choices:
                    raise InputError(f"{key}: unsupported {name}: {doc.one(name)}")
            if (doc.one("implemented", "judge") == "check") != (doc.one("model_class") == "none"):
                raise InputError(f"{key}: implementation and model class disagree")
            refs = doc.fields.get("clause", [])
            if not refs or any(r.split()[0] not in self.clauses for r in refs if r.strip()) or any(not r.strip() for r in refs):
                raise InputError(f"{key}: missing or unresolved clause")
            if not doc.body.partition("\n=== calibration\n")[0].strip():
                raise InputError(f"{key}: missing instructions")
            self.policies[key] = doc
        self.checks: dict[str, tuple[str, str]] = {}
        for check in self.manifest.one("checks").split(","):
            if not check.strip():
                continue
            parts = check.split()
            if len(parts) != 3 or parts[2] not in self.clauses:
                raise InputError(f"Invalid manifest check: {check}")
            name, key, clause = parts
            identifier(key)
            if key in self.checks or key in self.policies:
                raise InputError(f"Duplicate check or policy: {key}")
            self.checks[key] = (name, clause)
        declared = [identifier(p.strip()) for p in self.manifest.one("policies").split(",")]
        if len(declared) != len(set(declared)) or set(declared) != self.policies.keys() | self.checks.keys():
            raise InputError("Manifest policies do not match policy files and checks")
        self.order = declared
        self.cases: dict[str, list[Document]] = {key: [] for key in declared}
        for path in sorted(within(self.source, "cases").glob("*/*.md")):
            within(self.source, str(path.relative_to(self.source)))
            if not re.fullmatch(r"(?:clean|seeded)-[0-9]+-[a-z0-9-]+\.md", path.name):
                raise InputError(f"Unsupported case filename: {path.name}")
            key = path.parent.name
            if key not in self.cases:
                raise InputError(f"Case refers to unknown policy: {path}")
            doc = read_document(path, {"title", "expect", "why"}, ("commit", "file"))
            if not doc.one("title") or not doc.one("why"):
                raise InputError(f"{path}: empty case title or explanation")
            expected = [s.strip() for s in re.split(r"[,|]", doc.one("expect")) if s.strip()]
            if any(ref not in self.clauses for ref in expected):
                raise InputError(f"{path}: unresolved expected clause")
            judged = {r.split()[0] for r in self.policies[key].fields["clause"]} if key in self.policies else {self.checks[key][1]}
            if set(expected) - judged:
                raise InputError(f"{path}: case expects a clause outside its policy")
            for grade in doc.one("grade").split(",") if "grade" in doc.fields else []:
                words = grade.split()
                if not words or words[-1] not in {"warn", "fail"} or len(words) > 2 or (len(words) == 2 and words[0] not in expected):
                    raise InputError(f"{path}: unsupported expected grade")
            self.cases[key].append(doc)
        self.readers = None
        if content is not None and preview_content is not None:
            raise InputError("Choose committed reader content or preview content, not both")
        if content is not None or preview_content is not None:
            from .readers import ReaderContent
            path = within(self.source, str(content)) if content is not None else preview_content
            self.readers = ReaderContent(self, path, preview_content is not None)
            self.input_paths.extend(str(path.relative_to(self.source)) for path in self.readers.source_paths())

    def source_link(self, path: Path, label="Source") -> str:
        relative = path.relative_to(self.source).as_posix()
        url = f"{self.repository}/blob/{self.revision}/{quote(relative)}"
        return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'

    def verify_revision(self) -> None:
        paths = [self.manifest.path, *self.doctrine]
        paths.extend(doc.path for doc in self.policies.values())
        paths.extend(doc.path for cases in self.cases.values() for doc in cases)
        if self.readers:
            paths.extend(self.readers.source_paths())
        names = [path.relative_to(self.source).as_posix() for path in paths]

        def git(*args):
            result = subprocess.run(["git", "-C", str(self.source), *args],
                                    capture_output=True, text=True, check=False)
            if result.returncode:
                raise InputError(result.stderr.strip() or "Cannot verify source revision")
            return result.stdout

        tracked = set(git("ls-tree", "-r", "--name-only", self.revision).splitlines())
        if set(names) - tracked:
            raise InputError("Rendered source files are absent from the supplied revision")
        if git("diff", "--name-only", self.revision, "--", *self.input_paths).strip():
            raise InputError("Rendered source files differ from the supplied revision")

    def pages(self) -> dict[str, str]:
        pages: dict[str, str] = {}
        names = {key: doc.one("summary") for key, doc in self.policies.items()}
        names.update({key: self.clauses[clause][1] for key, (_, clause) in self.checks.items()})
        labels = {key: title for key, (_, title) in self.clauses.items()} | names

        def readable(fragment):
            renderer = NamedReferences(labels)
            renderer.feed(fragment)
            return "".join(renderer.parts)


        def relative(current, target):
            return posixpath.relpath(target, posixpath.dirname(current) or ".")

        def link(current, target, label):
            return f'<a href="{relative(current, target)}">{escape(label)}</a>'

        def page(path, title, body):
            navigation = [("index.html", "Overview")]
            if self.readers:
                navigation += [("learn/index.html", "Improve a contribution"),
                               ("maintain/index.html", "Maintain the standards"),
                               ("assess/index.html", "Assess the coverage"),
                               ("contribute/index.html", "Contribute a correction")]
            navigation += [("doctrine/index.html", "Doctrine"), ("cases/index.html", "Cases"),
                           ("weaknesses/index.html", "Calibration &amp; limits")]
            nav = "".join(
                f'<a href="{relative(path, target)}"' + (' aria-current="page"' if target == path else '') + f'>{label}</a>'
                for target, label in navigation
            )
            nav += '<div class="policies"><p class="group">Policies and checks</p>'
            nav += "".join(link(path, f"policies/{key}/index.html", names[key]) for key in self.order) + "</div>"
            body = readable(body)
            preview = '<p class="preview">Reader guidance preview</p>' if self.readers and self.readers.preview else ''
            pages[path] = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} · {escape(self.title)}</title><style>{CSS}</style></head>
<body><a class="skip" href="#main">Skip to content</a><header>{link(path, 'index.html', self.title)}</header>
<div class="layout"><nav aria-label="Reference">{nav}</nav><main id="main"><article><h1>{escape(title)}</h1>{body}
<footer>{preview}Current configuration · Source revision <a href="{escape(self.repository, quote=True)}/tree/{self.revision}"><code>{self.revision}</code></a></footer>
</article></main></div></body></html>'''

        rows = ""
        for key in self.order:
            doc = self.policies.get(key)
            summary = names[key]
            kind = "Deterministic check" if not doc or doc.one("implemented") == "check" else "Model judgement"
            rows += f'<tr><th scope="row">{link("index.html", f"policies/{key}/index.html", summary)}</th><td>{kind}</td></tr>'
        page("index.html", self.title,
             (self.readers.home(link) if self.readers else f'<p class="lead">{escape(self.manifest.one("summary"))}</p>')
             + f'<p>{self.source_link(self.manifest.path, "Manifest source")}</p>'
             '<h2>Policies and checks</h2><table class="catalogue"><thead><tr><th>Purpose</th><th>Method</th></tr></thead><tbody>'
             + rows + '</tbody></table><details><summary>Manifest explanation</summary>' + md(self.manifest.body) + '</details>')
        body = ""
        for path in self.doctrine:
            text = path.read_text(encoding="utf-8")
            matches = list(CLAUSE.finditer(text))
            body += f'<p class="meta">{self.source_link(path, path.name)}</p>'
            body += md(text[:matches[0].start()] if matches else text)
            for i, match in enumerate(matches):
                end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
                body += f'<section id="{match[1]}">' + md(f"**{match[2]}.**" + text[match.end():end])
                owners = [key for key, doc in self.policies.items() if any(r.split()[0] == match[1] for r in doc.fields["clause"])]
                owners += [key for key, (_, clause) in self.checks.items() if clause == match[1]]
                body += '<p class="meta">' + ("Policies: " + ", ".join(link("doctrine/index.html", f"policies/{key}/index.html", names[key]) for key in owners) if owners else "No policy or check declared for this clause.") + '</p></section>'
        page("doctrine/index.html", "Doctrine", body)
        def case_result(case):
            refs = [ref.strip() for ref in re.split(r"[,|]", case.one("expect")) if ref.strip()]
            grades = [grade.split() for grade in case.one("grade").split(",") if grade.strip()]
            status = "Pass" if not refs else ("Fail" if any(g[-1] == "fail" for g in grades)
                                               else "Warn" if grades else "Not recorded")
            return status, refs

        def violations(current, refs):
            return ('<ul>' + ''.join('<li>' + link(current, f"doctrine/index.html#{ref}",
                        self.clauses[ref][1]) + '</li>' for ref in refs) + '</ul>') if refs else "None"

        def example_row(current, target, title, status, refs):
            return ('<tr><th scope="row">' + link(current, target, title) + '</th>'
                    '<td data-label="Status">' + status + '</td><td data-label="Violations">'
                    + violations(current, refs) + '</td></tr>')

        def example_table(rows):
            return ('<table class="examples"><thead><tr><th>Example</th><th>Status</th>'
                    '<th>Violations</th></tr></thead><tbody>' + rows + '</tbody></table>')

        all_cases = ""
        notes_body = "<p>These are the source's complete calibration notes. Dates and limitations remain attached to each policy.</p>"
        for key in self.order:
            path = f"policies/{key}/index.html"
            doc = self.policies.get(key)
            case_links = ""
            for case in self.cases[key]:
                case_path = f"cases/{key}/{case.path.stem}/index.html"
                status, refs = case_result(case)
                case_links += example_row(path, case_path, case.one("title"), status, refs)
                all_cases += example_row("cases/index.html", case_path, case.one("title"), status, refs)
                metadata = "".join(f'<tr><th>{escape(k)}</th><td><pre>{escape(chr(10).join(v)) if k in {"commit", "file"} else readable(escape(chr(10).join(v)))}</pre></td></tr>' for k,v in case.fields.items())
                page(case_path, case.one("title"),
                     '<p>' + link(case_path, path, names[key]) + ' · ' + self.source_link(case.path) + '</p>'
                     '<p>The status and violations are the case’s expected judgement, not a measured evaluator result.</p>'
                     '<h2>Status</h2><p>' + status + '</p><h2>Violations</h2>' + violations(case_path, refs)
                     + '<p>' + escape(case.one("why")) + '</p>'
                     '<h2>Case fields</h2><table class="fields">' + metadata + '</table><h2>Submitted content</h2><pre>' + escape(case.body) + '</pre>')
            metadata = ""
            if doc:
                instructions, _, notes = doc.body.partition("\n=== calibration\n")
                notes = notes.strip() or "Not recorded."
                fields = dict(doc.fields)
                fields.setdefault("implemented", ["judge"])
                fields.setdefault("ceiling", ["fail (protocol default)"])
                metadata = "".join(f'<tr><th>{escape(k.replace("_", " "))}</th><td>{escape(", ".join(v))}</td></tr>' for k,v in fields.items() if k not in {"clause", "policy_id", "summary"})
                refs = [r.split()[0] for r in doc.fields["clause"]]
                body = f'<p>{self.source_link(doc.path)}</p>'
            else:
                name, clause = self.checks[key]
                refs = [clause]
                instructions = f"The manifest declares the deterministic check `{name}`. No model judgement is declared for this check."
                notes = "Not recorded."
                body = '<p class="lead">Deterministic check: ' + escape(name) + '</p><p>' + self.source_link(self.manifest.path, "Check declaration") + '</p>'
            body += '<h2>Standard</h2><ul>' + "".join('<li>' + link(path, f"doctrine/index.html#{ref}", self.clauses[ref][1]) + '</li>' for ref in refs) + '</ul>'
            body += '<h2>Examples</h2><p>Statuses and violations are expected judgements from the source cases.</p>' + (example_table(case_links) if case_links else '<p>Not recorded.</p>')
            if metadata:
                body += '<details><summary>Technical metadata</summary><table class="fields">' + metadata + '</table></details>'
            body += '<details><summary>Instructions</summary>' + md(instructions) + '</details><h2>Calibration and limitations</h2>' + md(notes)
            if self.readers:
                body += self.readers.policy_actions(key, path, link)
            page(path, names[key], body)
            notes_body += '<h2>' + link("weaknesses/index.html", path, names[key]) + '</h2>' + md(notes)
        page("cases/index.html", "Cases", "<p>Statuses and violations are expected judgements from the source cases.</p>" + example_table(all_cases))
        page("weaknesses/index.html", "Calibration and limitations", notes_body)
        if self.readers:
            self.readers.render(page, link, names)
        validate_links(pages)
        return pages


class NamedReferences(HTMLParser):
    """Use names in prose while retaining source examples and link targets."""

    def __init__(self, labels):
        super().__init__(convert_charrefs=False)
        self.labels = labels
        self.parts = []
        self.literal_depth = 0

    def handle_starttag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())
        if tag == "pre":
            self.literal_depth += 1

    def handle_startendtag(self, tag, attrs):
        self.parts.append(self.get_starttag_text())

    def handle_endtag(self, tag):
        self.parts.append(f"</{tag}>")
        if tag == "pre":
            self.literal_depth -= 1

    def handle_data(self, data):
        if not self.literal_depth:
            data = re.sub(r"\b[A-Z]+-\d+\b",
                          lambda m: escape(self.labels[m[0]]) if m[0] in self.labels else m[0], data)
        self.parts.append(data)

    def handle_entityref(self, name):
        self.parts.append(f"&{name};")

    def handle_charref(self, name):
        self.parts.append(f"&#{name};")


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            if attrs["id"] in self.ids:
                raise InputError(f"Duplicate HTML id: {attrs['id']}")
            self.ids.add(attrs["id"])
        for key in ("href", "src"):
            if key in attrs:
                self.links.append(attrs[key])


def validate_links(pages: dict[str, str]) -> None:
    parsed = {}
    for path, content in pages.items():
        parsed[path] = Links()
        parsed[path].feed(content)
    for path, doc in parsed.items():
        for href in doc.links:
            url = urlsplit(href)
            if url.scheme or url.netloc:
                if url.scheme not in {"https", "http", "mailto"}:
                    raise InputError(f"{path}: unsupported link: {href}")
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(url.path))) if url.path else path
            if url.path.endswith("/"):
                target += "/index.html"
            if target not in parsed or (url.fragment and unquote(url.fragment) not in parsed[target].ids):
                raise InputError(f"{path}: unresolved internal link: {href}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="New or empty output directory")
    parser.add_argument("--doctrine", default="doctrine")
    parser.add_argument("--policies", default="policies")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--title", required=True)
    reader_input = parser.add_mutually_exclusive_group()
    reader_input.add_argument("--content", type=Path, help="Gnome-owned reader TOML, relative to source")
    reader_input.add_argument("--preview-content", type=Path, help="Draft reader TOML outside the source revision")
    args = parser.parse_args(argv)
    try:
        output = args.output.resolve()
        if output == args.source.resolve() or args.source.resolve().is_relative_to(output):
            raise InputError("Output must not contain the source repository")
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise InputError("Output must be a new or empty directory")
        site = Site(args.source, args.doctrine, args.policies, args.repository, args.revision,
                    args.title, args.content, args.preview_content)
        site.verify_revision()
        pages = site.pages()
        for path, content in pages.items():
            target = output / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        print(f"Wrote {len(pages)} pages to {output}")
        return 0
    except (InputError, OSError) as error:
        print(f"gnome-site: {error}", file=sys.stderr)
        return 1
