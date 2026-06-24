from app.data.chunker import chunk_markdown


def test_sections_become_chunks():
    md = "# A\nfirst body text here.\n\n## B\nsecond section body."
    chunks = chunk_markdown(md, target_chars=200)
    sections = {c.section for c in chunks}
    assert {"A", "B"} <= sections
    assert all(c.text for c in chunks)
