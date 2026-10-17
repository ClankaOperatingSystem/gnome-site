"""Reader paths composed from gnome-owned content and source cases."""

from html import escape
from pathlib import Path
import tomllib
from urllib.parse import urlsplit

from . import InputError, within


class ReaderContent:
    def __init__(self, site, path: Path, preview: bool):
        try:
            self.data = tomllib.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as error:
            raise InputError(f"{path}: invalid reader content: {error}") from error
        self.site = site
        self.path = path.resolve()
        self.preview = preview
        data = self.data
        if data.get("schema") != 1:
            raise InputError("Reader content requires schema = 1")
        for key in ("introduction", "scope", "outside_scope"):
            if not isinstance(data.get(key), str) or not data[key].strip():
                raise InputError(f"Reader content requires {key}")
        resources = data.get("resources", {})
        if not isinstance(resources, dict):
            raise InputError("Reader resources must be a table")
        for key in ("glossary", "guide", "adoption", "format"):
            value = resources.get(key, "")
            if not isinstance(value, str) or urlsplit(value).scheme != "https" or not urlsplit(value).netloc:
                raise InputError(f"Reader content requires an HTTPS {key} resource")
        sources = data.get("sources", {})
        if not isinstance(sources, dict):
            raise InputError("Reader sources must be a table")
        self.sources = {}
        for key in ("readme", "skill"):
            self.sources[key] = self.source_file(sources.get(key))
        self.checks = data.get("checks", [])
        if not isinstance(self.checks, list) or not self.checks:
            raise InputError("Reader content requires checks")
        for check in self.checks:
            if not isinstance(check, dict):
                raise InputError("Each reader check must be a table")
            if check.get("audience", "contributor") not in {"author", "contributor"}:
                raise InputError("Reader check audience must be author or contributor")
            for key in ("title", "command", "purpose"):
                if not isinstance(check.get(key), str) or not check[key].strip():
                    raise InputError(f"Reader check requires {key}")
            check["path"] = self.source_file(check.get("source"))
            if "policy" in check and check["policy"] not in site.order:
                raise InputError("Reader check refers to an unknown policy")
        example = data.get("example", {})
        if not isinstance(example, dict):
            raise InputError("Reader example must be a table")
        self.example_policy = example.get("policy")
        if self.example_policy not in site.policies:
            raise InputError("Reader example refers to an unknown policy")
        cases = {doc.path.stem: doc for doc in site.cases[self.example_policy]}
        try:
            self.before = cases[example["before"]]
            self.after = cases[example["after"]]
        except KeyError as error:
            raise InputError("Reader example refers to a missing case") from error
        if not self.before.one("expect") or self.after.one("expect"):
            raise InputError("Reader example needs a faulty case and a compliant case")
        for key in ("title", "explanation"):
            if not isinstance(example.get(key), str) or not example[key].strip():
                raise InputError(f"Reader example requires {key}")

    def source_file(self, name):
        if not isinstance(name, str) or not name:
            raise InputError("Reader content requires a source file path")
        path = within(self.site.source, name)
        if not path.is_file():
            raise InputError(f"Reader source file is missing: {name}")
        return path

    def source_paths(self):
        paths = [*self.sources.values(), *(check["path"] for check in self.checks)]
        if not self.preview:
            paths.append(self.path)
        return paths

    def resource(self, name, label):
        return f'<a href="{escape(self.data["resources"][name], quote=True)}">{escape(label)}</a>'

    def source(self, key, label):
        return self.site.source_link(self.sources[key], label)

    def home(self, link):
        cards = [
            ("learn/index.html", "Improve a contribution", "Understand feedback, compare examples and check your work."),
            ("maintain/index.html", "Maintain the standards", "Inspect a rule, examine its evidence and propose a change."),
            ("assess/index.html", "Assess the coverage", "See what these standards address and what supports confidence in them."),
        ]
        body = '<p class="lead">' + escape(self.data["introduction"]) + '</p><div class="reader-paths">'
        for path, title, description in cards:
            body += '<section><h2>' + link("index.html", path, title) + '</h2><p>' + escape(description) + '</p></section>'
        body += '</div><p>' + self.resource("glossary", "Words used in these standards") + ' · '
        body += link("index.html", "example/index.html", self.data["example"]["title"]) + '</p>'
        return body

    def policy_actions(self, key, path, link):
        body = '<section class="actions"><h2>Use or improve this standard</h2><ul>'
        body += '<li>' + link(path, 'learn/index.html', 'Understand feedback and check your work') + '</li>'
        body += '<li>' + link(path, 'contribute/index.html', 'Propose a case or a correction') + '</li>'
        body += '<li>' + self.resource('adoption', 'How an adopted revision changes') + '</li></ul>'
        directory = f'cases/{key}' if (self.site.source / 'cases' / key).is_dir() else 'cases'
        url = f'{self.site.repository}/tree/{self.site.revision}/{directory}'
        body += '<p><a href="' + escape(url, quote=True) + '">Open the source case directory</a></p>'
        matching = [check for check in self.checks if check.get('policy') == key]
        for check in matching:
            body += '<h3>' + escape(check['title']) + '</h3><p>' + escape(check['purpose']) + '</p>'
            body += '<pre><code>' + escape(check['command']) + '</code></pre>'
            body += '<p>' + self.site.source_link(check['path'], 'Check source') + '</p>'
        return body + '</section>'

    def render(self, page, link, names):
        example = self.data["example"]
        policy_path = f"policies/{self.example_policy}/index.html"

        def route(current, target, label):
            return link(current, target, label)

        def example_link(current):
            return route(current, "example/index.html", example["title"])

        def checks_body(audience):
            body = '<p>Run the check from the work directory shown in its command. Replace the example paths with your local paths.</p>' if audience == 'author' else '<p>Run these commands in a checkout of the gnome.</p>'
            for check in self.checks:
                if check.get('audience', 'contributor') != audience:
                    continue
                body += '<section><h3>' + escape(check['title']) + '</h3><p>' + escape(check['purpose']) + '</p>'
                body += '<pre><code>' + escape(check['command']) + '</code></pre>'
                body += '<p>' + self.site.source_link(check['path'], 'Command source') + '</p></section>'
            return body

        path = 'example/index.html'
        body = '<p class="lead">' + escape(example['explanation']) + '</p><p>' + route(path, policy_path, names[self.example_policy]) + '</p>'
        for label, doc in [('Example with a fault', self.before), ('Compliant example', self.after)]:
            case_path = f'cases/{self.example_policy}/{doc.path.stem}/index.html'
            body += '<section><h2>' + label + '</h2><h3>' + escape(doc.one('title')) + '</h3>'
            body += '<pre class="example-text">' + escape(doc.body) + '</pre><p>' + escape(doc.one('why')) + '</p>'
            body += '<p>' + route(path, case_path, 'Read the example and explanation') + ' · ' + self.site.source_link(doc.path) + '</p></section>'
        body += '<h2>Follow the standard</h2><p>' + route(path, policy_path, names[self.example_policy]) + '</p>'
        body += '<p>' + route(path, 'contribute/index.html', 'Disagree with this example? Propose a correction') + '</p>'
        page(path, example['title'], body)

        path = 'learn/index.html'
        body = '<p class="lead">Use the standard to understand a finding and decide what to change.</p><ol>'
        body += '<li>Open the rule linked by the finding and compare its words with the quoted passage.</li>'
        body += '<li>Compare the examples and their explanations: ' + example_link(path) + '.</li>'
        body += '<li>Revise the work, or ' + route(path, 'contribute/index.html', 'propose a case that shows why the finding is wrong') + '.</li></ol>'
        body += '<p>' + route(path, 'doctrine/index.html', 'Read the standards') + ' · ' + self.source('skill', 'Use the writing or tidying skill') + '</p>'
        body += '<h2>Checks you can run</h2>' + checks_body('author')
        body += '<p>' + route(path, 'weaknesses/index.html', 'Read about known limitations') + '.</p>'
        page(path, 'Improve a contribution', body)

        path = 'maintain/index.html'
        body = '<p class="lead">Trace a standard to the source that you can change.</p><ol>'
        body += '<li>' + route(path, 'doctrine/index.html', 'Read the rule and the policies that apply it') + '.</li>'
        body += '<li>' + route(path, 'cases/index.html', 'Compare the examples') + ' and '
        body += route(path, 'weaknesses/index.html', 'the recorded measurements and limitations') + '.</li>'
        body += '<li>' + route(path, 'contribute/index.html', 'Prepare and check a contribution') + '.</li></ol>'
        body += '<h2>Work through an example</h2><p>' + example_link(path) + '</p>'
        body += '<h2>Adoption and curation</h2><p>' + self.resource('guide', 'Read the maintainer guide') + ' · '
        body += self.resource('adoption', 'Read how a merged change reaches its adopters') + '</p>'
        body += '<p>This site shows the gnome’s current source. It does not report which revision a team has deployed.</p>'
        page(path, 'Maintain the standards', body)

        path = 'assess/index.html'
        body = '<p class="lead">' + escape(self.data['scope']) + '</p>'
        body += '<h2>Outside this scope</h2><p>' + escape(self.data['outside_scope']) + '</p>'
        body += '<h2>Inspect the basis for confidence</h2><ul><li>' + example_link(path) + '</li><li>'
        body += route(path, 'weaknesses/index.html', 'Read the evidence and known limitations') + '</li><li>'
        body += route(path, 'maintain/index.html', 'See how standards can be corrected') + '</li></ul>'
        body += '<h2>What is in use by your team</h2><p>Ask the team which revision and policies it has adopted, '
        body += 'and which checks affect merging. The gnome’s presence here does not establish those settings.</p><p>'
        body += self.resource('adoption', 'Read the adoption guide') + '</p>'
        page(path, 'Assess the coverage', body)

        path = 'contribute/index.html'
        body = '<p class="lead">Make the smallest example that explains the proposed change.</p>'
        body += '<h2>Choose the owning source</h2><ul><li>A rule’s wording: open its source on the '
        body += route(path, 'doctrine/index.html', 'doctrine page') + '.</li><li>A judgement or its instructions: open the policy’s source.</li>'
        body += '<li>A missing or mistaken example: open its case source or the policy’s cases directory.</li></ul>'
        body += '<h2>Prepare a contribution</h2><ol><li>Use a branch or fork of the gnome repository.</li>'
        body += '<li>Keep the example’s expected answer and explanation explicit. Use invented names and remove private material.</li>'
        body += '<li>Follow ' + self.resource('format', 'the case format') + ' and ' + self.source('readme', 'this gnome’s instructions') + '.</li>'
        body += '<li>Run the checks below and open a pull request to the gnome. Explain the observed problem and the intended result.</li></ol>'
        body += '<h2>Check the change</h2>' + checks_body('contributor')
        body += '<h2>Measurement and adoption</h2><p>' + self.resource('guide', 'The maintainer guide owns the measurement procedure') + '. '
        body += self.resource('adoption', 'The adoption guide explains how an accepted change reaches a server or garden') + '.</p>'
        page(path, 'Contribute a case or correction', body)
