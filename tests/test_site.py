from pathlib import Path
import subprocess

import pytest

from gnome_site import InputError, Links, Site, main, md, validate_links


REVISION = "a" * 40


@pytest.fixture
def source(tmp_path):
    files = {
        "manifest.md": "agent_id: specimen\nsummary: A specimen\nsubjects: document/file\npolicies: CN-01, ED-04\nchecks: em-dash ED-04 CANON-1\n---\nA manifest.\n",
        "doctrine/00-doctrine.md": "# Doctrine\n\n**CANON-1. State the present.**\n\nUse `a < b`.\n",
        "policies/CN-01-present.md": "policy_id: CN-01\nsubject: canon\nsummary: State the present\nmodel_class: none\nevidence: document/file\nquotable_name: document\ngraded: yes\nquotes_code: no\nimplemented: check\nceiling: warn\nclause: CANON-1 present\n---\nCheck the text.\n=== calibration\nNot measured.\n\nA previous model reported compliant text.\n",
        "cases/CN-01/seeded-01-past.md": "title: A past ruling\nexpect: CANON-1\ngrade: CANON-1 warn\nwhy: It records an old ruling.\ncommit: Fix the rule\n|\n| Explain the change.\nfile: rules.md +1 -1\n---\n<script>alert('case')</script>\n",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


def site(source, **kwargs):
    return Site(source, kwargs.get("doctrine", "doctrine"), kwargs.get("policies", "policies"),
                "https://github.com/example/specimen", REVISION, "Specimen")


def change(source, name, old, new):
    path = source / name
    path.write_text(path.read_text().replace(old, new))


def test_renders_current_routes_full_notes_and_expected_case(source):
    pages = site(source).pages()
    assert 'id="CANON-1"' in pages["doctrine/index.html"]
    policy = pages["policies/CN-01/index.html"]
    assert "previous model reported compliant text" in policy
    assert "<td>warn</td>" in policy
    assert "<td>check</td>" in policy
    assert f"/blob/{REVISION}/policies/CN-01-present.md" in policy
    case = pages["cases/CN-01/seeded-01-past/index.html"]
    assert "<h2>Status</h2><p>Warn</p>" in case and "<h2>Violations</h2>" in case
    assert "Explain the change." in case
    assert "<script>" not in case
    assert "Deterministic check" in pages["policies/ED-04/index.html"]
    assert not any(name.startswith("revisions/") for name in pages)
    validate_links(pages)


def test_nested_canonical_layout(source):
    nested = source / "skills/example/references"
    nested.mkdir(parents=True)
    (source / "doctrine").rename(nested / "doctrine")
    (source / "policies").rename(nested / "policies")
    pages = site(source, doctrine="skills/example/references/doctrine",
                 policies="skills/example/references/policies").pages()
    assert "references/policies/CN-01-present.md" in pages["policies/CN-01/index.html"]


@pytest.mark.parametrize("name,old,new,match", [
    ("policies/CN-01-present.md", "evidence: document/file\n", "", "missing fields"),
    ("policies/CN-01-present.md", "clause: CANON-1", "clause: ABSENT-1", "unresolved clause"),
    ("policies/CN-01-present.md", "ceiling: warn", "ceiling: maybe", "unsupported ceiling"),
    ("policies/CN-01-present.md", "model_class: none", "model_class: large", "disagree"),
    ("manifest.md", "CN-01, ED-04", "CN-01, ED-04, NO-1", "do not match"),
    ("manifest.md", "CN-01, ED-04", "CN-01, CN-01, ED-04", "do not match"),
    ("cases/CN-01/seeded-01-past.md", "expect: CANON-1", "expect: NO-1", "unresolved expected"),
    ("cases/CN-01/seeded-01-past.md", "grade: CANON-1 warn", "grade: NO-1 warn", "unsupported expected"),
])
def test_rejects_misleading_input(source, name, old, new, match):
    change(source, name, old, new)
    with pytest.raises(InputError, match=match):
        site(source)


def test_missing_optional_evidence_is_explicit(source):
    path = source / "policies/CN-01-present.md"
    path.write_text(path.read_text().split("=== calibration")[0])
    assert "Not recorded." in site(source).pages()["policies/CN-01/index.html"]


def test_duplicate_clause_fails(source):
    (source / "doctrine/01-duplicate.md").write_text("**CANON-1. Duplicate.**\n")
    with pytest.raises(InputError, match="Duplicate clause"):
        site(source)


@pytest.mark.parametrize("href", ["missing.html", "#absent", "javascript:alert(1)"])
def test_link_validation_rejects_broken_or_executable_links(href):
    with pytest.raises(InputError):
        validate_links({"index.html": f'<a href="{href}">Example</a>'})


def test_markdown_preserves_code_without_executing_html():
    rendered = md("`a < b`\n\n<script>alert(1)</script>\n\n```html\n<b>example</b>\n```")
    assert "<code>a &lt; b</code>" in rendered
    assert "<script>" not in rendered
    assert "&lt;b&gt;example&lt;/b&gt;" in rendered
    assert "&amp;lt;" not in rendered


def test_rejects_source_escape(source):
    with pytest.raises(InputError, match="escapes"):
        site(source, doctrine="../elsewhere")


def test_failure_does_not_write_output(source):
    output = source / "output"
    change(source, "manifest.md", "policies:", "absent:")
    assert main([str(source), str(output), "--repository", "https://github.com/example/specimen",
                 "--revision", REVISION, "--title", "Specimen"]) == 1
    assert not output.exists()


def test_output_is_not_overwritten(source):
    output = source / "output"
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_text("keep")
    assert main([str(source), str(output), "--repository", "https://github.com/example/specimen",
                 "--revision", REVISION, "--title", "Specimen"]) == 1
    assert sentinel.read_text() == "keep"


def test_cli_verifies_git_provenance_and_builds(source):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()
    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "Add fixture")
    revision = git("rev-parse", "HEAD")
    output = source / "output"
    args = [str(source), str(output), "--repository", "https://github.com/example/specimen",
            "--revision", revision, "--title", "Specimen"]
    assert main(args) == 0
    assert (output / "index.html").is_file()
    change(source, "manifest.md", "A specimen", "Changed specimen")
    args[1] = str(source / "second-output")
    assert main(args) == 1
    assert not (source / "second-output").exists()
    git("restore", "manifest.md")
    (source / "cases/CN-01/seeded-01-past.md").unlink()
    assert main(args) == 1
    assert not (source / "second-output").exists()


def test_link_validation_accepts_directory_routes():
    validate_links({"index.html": '<a href="doctrine/#CANON-1">Rule</a>',
                    "doctrine/index.html": '<section id="CANON-1">Rule</section>'})


def test_named_references_preserve_routes_and_literal_evidence(source):
    change(source, "policies/CN-01-present.md", "Check the text.",
           "Check CANON-1 and CN-01.\n\n```text\nCANON-1 is literal evidence.\n```")
    change(source, "cases/CN-01/seeded-01-past.md", "<script>", "CANON-1 <script>")
    pages = site(source).pages()
    policy = pages["policies/CN-01/index.html"]
    assert '<h1>State the present</h1>' in policy
    assert 'href="../../doctrine/index.html#CANON-1">State the present</a>' in policy
    assert "Check State the present and State the present." in policy
    assert "CANON-1 is literal evidence." in policy
    assert policy.index("<h2>Standard") < policy.index("<h2>Examples") < policy.index("<summary>Technical metadata")
    doctrine = pages["doctrine/index.html"]
    assert 'id="CANON-1"' in doctrine
    assert "<strong>State the present.</strong>" in doctrine
    assert "<strong>CANON-1" not in doctrine
    case = pages["cases/CN-01/seeded-01-past/index.html"]
    assert '<h2>Status</h2><p>Warn</p>' in case
    assert '>State the present</a>' in case
    assert 'State the present warn</pre>' in case
    assert 'CANON-1 &lt;script&gt;' in case
    validate_links(pages)


def test_reference_names_escape_markup_without_changing_targets():
    from gnome_site import NamedReferences

    renderer = NamedReferences({"RULE-1": "Words & <examples>"})
    renderer.feed('<a href="#RULE-1">RULE-1</a><pre>RULE-1 &amp; literal</pre>')
    assert "".join(renderer.parts) == (
        '<a href="#RULE-1">Words &amp; &lt;examples&gt;</a>'
        '<pre>RULE-1 &amp; literal</pre>')


def test_example_table_uses_highest_grade_and_named_violations(source):
    change(source, "doctrine/00-doctrine.md", "Use `a < b`.",
           "Use `a < b`.\n\n**CANON-2. Give the reason.**\nExplain it.")
    change(source, "policies/CN-01-present.md", "clause: CANON-1 present",
           "clause: CANON-1 present\nclause: CANON-2 reason")
    change(source, "cases/CN-01/seeded-01-past.md", "expect: CANON-1\ngrade: CANON-1 warn",
           "expect: CANON-1, CANON-2\ngrade: CANON-1 warn, CANON-2 fail")
    for route in ("policies/CN-01/index.html", "cases/index.html"):
        page = site(source).pages()[route]
        assert '<th>Example</th><th>Status</th><th>Violations</th>' in page
        assert '<td data-label="Status">Fail</td>' in page
        assert '>State the present</a>' in page and '>Give the reason</a>' in page
    change(source, "cases/CN-01/seeded-01-past.md",
           "expect: CANON-1, CANON-2\ngrade: CANON-1 warn, CANON-2 fail", "expect: ")
    page = site(source).pages()["policies/CN-01/index.html"]
    assert '<td data-label="Status">Pass</td><td data-label="Violations">None</td>' in page


def test_a_header_without_defaulted_fields_shows_the_defaults(source):
    for line in ("model_class: none\n", "quotable_name: document\n", "graded: yes\n", "quotes_code: no\n"):
        change(source, "policies/CN-01-present.md", line, "")
    policy = site(source).pages()["policies/CN-01/index.html"]
    assert "<td>none</td>" in policy
    assert "<td>document</td>" in policy


def test_a_named_field_overrides_its_default(source):
    change(source, "policies/CN-01-present.md", "quotable_name: document\n", "quotable_name: page\n")
    assert "<td>page</td>" in site(source).pages()["policies/CN-01/index.html"]
