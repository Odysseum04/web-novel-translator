"""Inline codec + XHTML run extraction/rewrite."""

from __future__ import annotations

import pytest

from webnovtrans import markup
from webnovtrans.epub.documents import XhtmlDocument
from webnovtrans.errors import MarkupError

from conftest import CH1


def _doc(body: str) -> XhtmlDocument:
    xml = ('<html xmlns="http://www.w3.org/1999/xhtml"><head/>'
           f"<body>{body}</body></html>").encode()
    return XhtmlDocument("t.xhtml", xml)


def _sources(doc):
    return [u.source for u in doc.units]


def test_units_use_placeholders_and_skip_separators():
    doc = XhtmlDocument("ch1.xhtml", CH1.encode())
    sources = _sources(doc)
    assert "Lin Feng opened his eyes.\u00a0Everything was <g1>dark</g1>." in sources
    assert "He drew <g1>Frostbite</g1>.<x2/>Silence." in sources
    # "* * *" and <hr/> are not units but mark scene breaks
    assert not any(s.strip("* ") == "" for s in sources)
    by_text = {u.plain: u for u in doc.units}
    assert by_text['"Who are you?" asked Mei.'].break_before == 2
    assert by_text["Chapter 1: The Awakening"].kind == "heading"


def test_mixed_block_runs_are_separate_units():
    doc = _doc('<div>Loose text before<p>Inner</p>loose after</div>')
    assert _sources(doc) == ["Loose text before", "Inner", "loose after"]


def test_wrapper_only_paragraph_has_no_useless_placeholder():
    doc = _doc('<p><em>All italic</em></p><p><span><i>Nested</i></span></p>')
    assert _sources(doc) == ["All italic", "Nested"]


def test_roundtrip_apply_reorders_and_preserves_attributes():
    doc = _doc('<p>He drew <em class="sword">Frostbite</em>.<br/>Silence.</p><p>Next.</p>')
    unit = doc.units[0]
    assert unit.source == "He drew <g1>Frostbite</g1>.<x2/>Silence."
    unit.apply(unit.check("Silence. <x2/>Il tira <g1>Glace-Mordante</g1>."))
    out = doc.to_bytes().decode()
    assert 'Silence. <br/>Il tira <em class="sword">Glace-Mordante</em>.' in out
    assert "<p>Next.</p>" in out


def test_apply_in_any_order_in_mixed_block():
    doc = _doc('<div>A<p>B</p>C<br/>D</div>')
    for unit, text in reversed(list(zip(doc.units, ["a", "b", "c<x1/>d"]))):
        unit.apply(unit.check(text))
    assert "<div>a<p>b</p>c<br/>d</div>" in doc.to_bytes().decode()


def test_nbsp_entity_and_epub_namespace_survive():
    doc = XhtmlDocument("ch1.xhtml", CH1.encode())
    for u in doc.units:
        u.apply(u.check(f"~{u.source}"))
    out = doc.to_bytes().decode()
    assert out.startswith('<?xml version="1.0" encoding="utf-8"?>')
    assert 'epub:type="title"' in out and "xmlns:epub" in out
    assert "\u00a0" in out                 # &nbsp; became a real NBSP, not lost
    assert '<img src="img/map.png" alt="map"/>' in out
    assert "xmlns=" not in out.split("<body>")[1]   # no redundant namespace declarations


def test_untouched_document_is_not_changed():
    doc = XhtmlDocument("ch1.xhtml", CH1.encode())
    assert doc.changed is False


@pytest.mark.parametrize("bad", [
    "He drew Frostbite.<x2/>Silence.",                       # <g1> missing
    "He drew <g1>Frostbite</g1>. Silence.",                  # <x2/> missing
    "<g1>He drew <g1>Frostbite</g1></g1><x2/>",              # duplicated
    "He <g1>drew</g1><x2/> <g3>x</g3>",                      # unknown placeholder
    "<g1>He drew <x2/></g1> Frostbite.</g1>",                # unbalanced
    "He drew <b>Frostbite</b>.<x2/><g1>a</g1>",              # stray HTML tag
    "   ",                                                   # empty
])
def test_validation_rejects(bad):
    enc = markup.encode_run("He drew ", [_el("<em>Frostbite</em>"), _el("<br/>")])
    with pytest.raises(MarkupError):
        markup.validate(bad, enc)


def _el(xml: str):
    from lxml import etree
    return etree.fromstring(xml)


def test_soft_repair_drops_formatting_but_keeps_opaque_elements():
    doc = _doc("<p>He drew <em>Frostbite</em>.<br/>Silence.</p>")
    unit = doc.units[0]
    fixed = unit.check("Il tira Glace.<x2/>Silence.")        # <g1> lost by the model
    assert fixed == "Il tira Glace.<x2/>Silence."
    unit.apply(fixed)
    assert "<p>Il tira Glace.<br/>Silence.</p>" in doc.to_bytes().decode()
    with pytest.raises(MarkupError):
        unit.check("Il tira Glace. Silence.")                 # <br/> lost: not repairable


def test_special_characters_roundtrip():
    doc = _doc("<p>Tom &amp; Jerry &lt;3 <em>x</em></p>")
    unit = doc.units[0]
    assert unit.source == "Tom &amp; Jerry &lt;3 <g1>x</g1>"
    unit.apply(unit.check("Tom &amp; Jerry &lt;3 <g1>y</g1>"))
    assert "<p>Tom &amp; Jerry &lt;3 <em>y</em></p>" in doc.to_bytes().decode()


def test_control_characters_are_stripped():
    doc = _doc("<p>Hello</p>")
    doc.units[0].apply("Bon\x00jour\x0b")
    assert "Bonjour" in doc.to_bytes().decode()
