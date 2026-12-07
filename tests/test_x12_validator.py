import logging
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier
from xml.etree import ElementTree

import pytest
from pyx12 import params as x12n_params

from x12_utils import x12_validator
from x12_utils.x12_validator import x12_validate

from .edi_samples import invalid_edi, valid_edi


def test_valid_edi():
    assert x12_validate(valid_edi) == {
        "html": "",
        "997": "",
        "xml": "",
        "errors": [],
        "ok": True,
    }


@pytest.mark.parametrize(
    "html,ack,xml",
    [
        (True, False, False),
        (False, True, False),
        (False, False, True),
        (True, True, True),
    ],
)
def test_optional_outputs(html, ack, xml):
    result = x12_validate(valid_edi, None, html, ack, xml)
    assert result["ok"] is True
    assert result["errors"] == []
    assert ("<html" in result["html"].lower()) == html
    assert ("ST*999*" in result["997"]) == ack
    if xml:
        ElementTree.fromstring(result["xml"])
    for key, enabled in (("html", html), ("997", ack), ("xml", xml)):
        if not enabled:
            assert result[key] == ""


def test_custom_file_descriptor_and_parameters(monkeypatch):
    source = StringIO(valid_edi)
    params = x12n_params.params()
    original = x12_validator.x12n_document

    def validate(**kwargs):
        assert kwargs["param"] is params
        assert kwargs["src_file"] is source
        return original(**kwargs)

    monkeypatch.setattr(x12_validator, "x12n_document", validate)
    assert x12_validate(src=source, params=params)["ok"] is True
    assert not source.closed


def test_invalid_edi():
    result = x12_validate(invalid_edi)
    assert result["ok"] is False
    assert result["errors"]
    assert all(isinstance(message, str) for message in result["errors"])


def test_concurrent_errors_are_isolated_and_logger_is_restored(monkeypatch):
    logger = logging.getLogger("pyx12")
    handlers, level = list(logger.handlers), logger.level
    barrier = Barrier(2, timeout=10)

    def validate(*, src_file, **kwargs):
        barrier.wait()
        logger.error(src_file.read())
        barrier.wait()
        return False

    monkeypatch.setattr(x12_validator, "x12n_document", validate)
    try:
        logger.setLevel(logging.CRITICAL)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(x12_validate, ["first", "second"]))
        assert [result["errors"] for result in results] == [["first"], ["second"]]
        assert logger.level == logging.CRITICAL
        assert logger.handlers == handlers
    finally:
        logger.setLevel(level)


def test_exception_cleans_up_handler(monkeypatch):
    logger = logging.getLogger("pyx12")
    handlers = list(logger.handlers)

    def fail(**kwargs):
        raise OSError("read failed")

    monkeypatch.setattr(x12_validator, "x12n_document", fail)
    with pytest.raises(OSError, match="read failed"):
        x12_validate(valid_edi)
    assert logger.handlers == handlers
