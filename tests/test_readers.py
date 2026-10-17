import subprocess

import pytest

from gnome_site import InputError, Site, validate_links
from test_site import source, REVISION


@pytest.fixture
def reader_source(source):
    (source / "cases/CN-01/clean-01-present.md").write_text(
        "title: A current rule\nexpect:\nwhy: It states the current rule.\n---\nThe rule applies now.\n"
    )
    (source / "README.md").write_text("The contribution instructions.\n")
    (source / "SKILL.md").write_text("The skill instructions.\n")
    content = source / "site.toml"
    content.write_text('''schema = 1
introduction = "Write for the reader."
scope = "Maintained prose."
outside_scope = "Program behaviour."
[resources]
glossary = "https://example.org/words"
guide = "https://example.org/guide"
adoption = "https://example.org/adoption"
format = "https://example.org/format"
[sources]
readme = "README.md"
skill = "SKILL.md"
[example]
title = "State the current rule"
policy = "CN-01"
before = "seeded-01-past"
after = "clean-01-present"
explanation = "Compare the expected answers."
[[checks]]
title = "Validate the format"
command = "example-check"
purpose = "Validate the format only."
source = "manifest.md"
[[checks]]
title = "Check prose"
audience = "author"
policy = "CN-01"
command = "example-prose-check"
purpose = "Check the selected prose."
source = "manifest.md"
''')
    return source


def reader_site(root, **kwargs):
    return Site(root, "doctrine", "policies", "https://github.com/example/specimen",
                kwargs.pop("revision", REVISION), "Specimen", **kwargs)


def test_reader_routes_use_source_cases_and_owning_documents(reader_source):
    pages = reader_site(reader_source, content=reader_source / "site.toml").pages()
    for name in ("learn", "maintain", "assess", "contribute", "example"):
        assert f"{name}/index.html" in pages
    assert "Write for the reader." in pages["index.html"]
    example = pages["example/index.html"]
    assert "It records an old ruling." in example
    assert "It states the current rule." in example
    assert "Read the example and explanation" in example
    assert "<script>" not in example
    assert "https://example.org/words" in pages["index.html"]
    assert "example-prose-check" in pages["learn/index.html"]
    assert "example-check" not in pages["learn/index.html"]
    assert "example-check" in pages["contribute/index.html"]
    assert "example-prose-check" not in pages["contribute/index.html"]
    assert "Readme" not in pages["contribute/index.html"]
    assert "/README.md" in pages["contribute/index.html"]
    assert "Open the source case directory" in pages["policies/CN-01/index.html"]
    validate_links(pages)


def test_preview_is_labelled_but_does_not_claim_a_source_revision(reader_source):
    site = reader_site(reader_source, preview_content=reader_source / "site.toml")
    assert "Reader guidance preview" in site.pages()["index.html"]
    assert reader_source / "site.toml" not in site.readers.source_paths()
    assert reader_source / "README.md" in site.readers.source_paths()


@pytest.mark.parametrize("old,new,match", [
    ('after = "clean-01-present"', 'after = "absent"', 'missing case'),
    ('after = "clean-01-present"', 'after = "seeded-01-past"', 'faulty case and a compliant'),
    ('policy = "CN-01"', 'policy = "UNKNOWN-1"', 'unknown policy'),
    ('readme = "README.md"', 'readme = "../README.md"', 'escapes'),
    ('glossary = "https://example.org/words"', 'glossary = "javascript:alert(1)"', 'HTTPS glossary'),
    ('schema = 1', 'schema = 2', 'schema = 1'),
])
def test_invalid_reader_input_fails(reader_source, old, new, match):
    content = reader_source / "site.toml"
    content.write_text(content.read_text().replace(old, new))
    with pytest.raises(InputError, match=match):
        reader_site(reader_source, content=content)


def test_published_reader_content_is_verified_against_git(reader_source):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(reader_source), *args], text=True).strip()
    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "Add reader fixture")
    revision = git("rev-parse", "HEAD")
    site = reader_site(reader_source, revision=revision, content=reader_source / "site.toml")
    site.verify_revision()
    (reader_source / "site.toml").write_text((reader_source / "site.toml").read_text() + "\n# Changed guidance\n")
    with pytest.raises(InputError, match="differ"):
        site.verify_revision()
    git("restore", "site.toml")
    (reader_source / "README.md").write_text("Changed instructions.\n")
    with pytest.raises(InputError, match="differ"):
        site.verify_revision()
