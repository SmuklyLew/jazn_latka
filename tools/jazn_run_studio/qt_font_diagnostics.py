"""Read-only font observation; not a GUI, DPI or runtime acceptance gate."""
from __future__ import annotations

from PySide6.QtGui import QFontDatabase, QFontMetrics
from PySide6.QtWidgets import QApplication

POLISH_SAMPLE = "ĄĆĘŁŃÓŚŹŻąćęłńóśźż"


def observe_default_font(app: QApplication) -> dict[str, object]:
    """Report the actual Qt backend, family inventory and default font sample.

    Qt may have system fonts without a bundled fonts directory. Conversely,
    metrics are not a visual proof of fallback glyph rendering. Do not mutate
    QT_QPA_FONTDIR, install fonts, suppress warnings or change GUI readiness.
    """
    result: dict[str, object] = {
        "schema": "jazn_qt_font_observation/v1",
        "qt_platform": app.platformName(),
        "font_family_count": None,
        "sample_missing_count": None,
        "sample_size": len(POLISH_SAMPLE),
        "status": "probe_failed",
        "visual_acceptance": "NOT_RUN",
        "runtime_readiness_claimed": False,
    }
    try:
        count = len(QFontDatabase.families())
        result["font_family_count"] = count
        if not count:
            result["status"] = "no_font_families_observed"
            return result
        metrics = QFontMetrics(app.font())
        missing = sum(not metrics.inFontUcs4(ord(char)) for char in POLISH_SAMPLE)
        result["sample_missing_count"] = missing
        result["status"] = "default_font_sample_incomplete" if missing else "default_font_sample_available"
    except RuntimeError:
        # Qt binding failure is an unverified diagnostic, never a PASS.
        pass
    return result
