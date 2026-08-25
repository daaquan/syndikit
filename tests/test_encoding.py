"""L0 tests, including the feedparser defects this layer is designed around."""

import pickle

import pytest

from syndikit.diagnostics import SyndikitError
from syndikit.encoding import decode, detect

BODY = "<rss><channel><title>t</title></channel></rss>"


def codes(document) -> set[str]:
    return {d.code for d in document.diagnostics}


def test_declaration_is_recorded_not_rewritten():
    document = decode(f'<?xml version="1.0" encoding="utf-8"?>{BODY}'.encode())
    assert document.text == BODY
    assert document.prolog.decl is not None
    assert document.prolog.decl.encoding == "utf-8"
    assert document.prolog.decl.raw == '<?xml version="1.0" encoding="utf-8"?>'


def test_leading_whitespace_is_stripped_and_reported():
    """kurtmckee/feedparser#511: a leading newline made the declaration double."""
    document = decode(f'\n  <?xml version="1.0"?>{BODY}'.encode())
    assert document.text == BODY
    assert document.prolog.whitespace == "\n  "
    assert "prolog.leading-whitespace" in codes(document)


def test_prolog_round_trips():
    raw = '\n<?xml version="1.0" standalone="yes"?><a/>'
    document = decode(raw.encode())
    prolog = document.prolog
    rebuilt = (prolog.bom or "") + prolog.whitespace + prolog.decl.raw + document.text
    assert rebuilt == raw


@pytest.mark.parametrize(
    ("encoding", "expected"),
    [("shift_jis", "cp932"), ("euc-jp", "euc_jp"), ("utf-8", "utf-8")],
)
def test_declared_encodings_decode(encoding, expected):
    text = "<a>あいう</a>"
    document = decode(f'<?xml version="1.0" encoding="{encoding}"?>{text}'.encode(encoding))
    assert document.text == text
    assert document.encoding == expected


def test_bom_wins_over_declaration():
    raw = b"\xef\xbb\xbf" + b'<?xml version="1.0" encoding="shift_jis"?><a>x</a>'
    document = decode(raw)
    assert document.encoding_source == "bom"
    assert document.prolog.bom == "﻿"
    assert "encoding.disagreement" in codes(document)


def test_utf16_without_bom_is_sniffed():
    raw = '<?xml version="1.0" encoding="utf-16"?><a>x</a>'.encode("utf-16-le")
    assert detect(raw).encoding in {"utf-16", "utf-16-le"}


def test_undeclared_japanese_is_guessed_with_a_warning():
    document = decode("<a>あいうえお</a>".encode("euc-jp"))
    assert document.text == "<a>あいうえお</a>"
    assert "encoding.guessed" in codes(document)


def test_undecodable_bytes_never_raise():
    document = decode(b"<a>\x80\xf2\xf6\x81\xb7\xcc</a>")
    assert "</a>" in document.text
    assert document.diagnostics


def test_strict_raises_on_error_severity():
    with pytest.raises(SyndikitError):
        decode(b"<a>\x80\xf2\xf6\x81\xb7\xcc</a>", strict=True)


def test_str_input_skips_detection():
    document = decode(f"<?xml version='1.0'?>{BODY}")
    assert document.encoding_source == "caller"
    assert document.text == BODY


def test_documents_are_picklable():
    """feedparser#511 defect 2: results must survive multiprocessing."""
    document = decode(f"\n<?xml version='1.0'?>{BODY}".encode())
    assert pickle.loads(pickle.dumps(document)) == document
