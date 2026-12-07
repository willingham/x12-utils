import logging
from contextlib import contextmanager
from io import StringIO
from threading import Lock, get_ident
from typing import IO, Iterator

from pyx12 import params as x12n_params  # type: ignore[import-untyped]
from pyx12.x12n_document import x12n_document  # type: ignore[import-untyped]

_logger = logging.getLogger("pyx12")
_capture_lock = Lock()
_active_captures = 0
_saved_level: int | None = None


@contextmanager
def _validation_errors() -> Iterator[StringIO]:
    # pyx12 reports errors to a shared logger. Give each call its own buffer.
    global _active_captures, _saved_level
    thread = get_ident()
    with StringIO() as messages:
        handler = logging.StreamHandler(messages)
        handler.setLevel(logging.ERROR)
        handler.addFilter(lambda record: record.thread == thread)
        with _capture_lock:
            if _active_captures == 0 and _logger.getEffectiveLevel() > logging.ERROR:
                _saved_level = _logger.level
                _logger.setLevel(logging.ERROR)
            _logger.addHandler(handler)
            _active_captures += 1
        try:
            yield messages
        finally:
            with _capture_lock:
                _logger.removeHandler(handler)
                _active_captures -= 1
                if _active_captures == 0 and _saved_level is not None:
                    _logger.setLevel(_saved_level)
                    _saved_level = None
            handler.close()


def x12_validate(
    src: str | IO[str],
    params: x12n_params.ParamsBase | None = None,
    generate_html: bool = False,
    generate_997: bool = False,
    generate_xml: bool = False,
) -> dict[str, str | bool | list[str]]:
    """Validate X12 text or a text stream and return diagnostics and requested outputs."""
    source = StringIO(src) if isinstance(src, str) else src
    parameters = (
        params if isinstance(params, x12n_params.ParamsBase) else x12n_params.params()
    )
    with (
        StringIO() as ack,
        StringIO() as html,
        StringIO() as xml,
        _validation_errors() as errors,
    ):
        ok = x12n_document(
            param=parameters,
            src_file=source,
            fd_997=ack if generate_997 else None,
            fd_html=html if generate_html else None,
            fd_xmldoc=xml if generate_xml else None,
        )
        return {
            "html": html.getvalue(),
            "997": ack.getvalue(),
            "xml": xml.getvalue(),
            "errors": errors.getvalue().splitlines(),
            "ok": ok,
        }
