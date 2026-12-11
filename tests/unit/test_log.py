import io
import logging

from reconagent.log import configure_logging, redact

DSN = "postgresql://recon_writer:hunter2@ep-x.neon.tech/recon"


def test_redact_removes_dsn_password_and_key_paths():
    text = f"connect {DSN} password=hunter2 key=/home/a/loader.service-account.json"
    cleaned = redact(text, ())
    assert "hunter2" not in cleaned
    assert "loader.service-account.json" not in cleaned


def test_redact_removes_registered_secrets():
    assert "topsecret" not in redact("value topsecret here", ("topsecret",))


def test_logger_output_is_redacted():
    stream = io.StringIO()
    logger = configure_logging(("hunter2",), stream=stream)
    logger.error("failed for %s", DSN)
    try:
        raise RuntimeError(f"boom {DSN}")
    except RuntimeError:
        logger.exception("crash")
    assert "hunter2" not in stream.getvalue()
    assert "failed for" in stream.getvalue()
    logging.getLogger("reconagent").handlers.clear()
