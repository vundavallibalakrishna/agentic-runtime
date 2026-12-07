# GRC agent templates

Seven agent templates for governance, risk and compliance work. Installing the pack adds
them to a workspace as templates: published, shared with the workspace, and offered under
**Agents → New agent → Start from a template**. Nobody chats with a template; a person
copies it, and the copy is their own agent to change and publish.

| Template | What it does |
|---|---|
| GRC document analyst | Answers questions about policies, standards, evidence, incidents and vendor documents |
| Gap analysis | Checks documents against a framework, standard, regulation or policy |
| Policy comparison | Compares two versions requirement by requirement |
| Obligations register | Lists who must do what, by when, and what record shows it |
| Vendor review | Reviews a third party against your own third-party policy |
| Incident review | Timeline, root cause, failed control, response against policy |
| Audit evidence check | Whether the evidence offered shows the control operated |

Every template reads and compares documents only. None edits a document or calls out of
the workspace, and none names a knowledge base: the copy is pointed at the person's own.
The rules they share (grounding, citations, requirement against evidence, house style) are
in [`instructions/_shared.md`](instructions/_shared.md); each template's own method is in
`instructions/<name>.md`.

## Change it

Edit the Markdown, then rebuild the manifest from the repository root:

```bash
uv run python packs/examples/grc-templates/build_manifest.py
```

Raise `metadata.version` in `build_manifest.py` for every release. An upgrade publishes the
new version of each template, so the next copy has it; agents already copied are theirs and
do not change.

## Install it

A workspace administrator installs it with `POST /api/v1/content-packs:install`. An install
that requires signed packs (`AR_PACK_SIGNATURE_REQUIRED`) needs the manifest signed with a
key the install trusts; the signing key is not in this repository.
