"""FramePilot AI — ponto de entrada."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app import theme  # noqa: E402
from app.context import AppContext  # noqa: E402
from app.main_window import MainWindow  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("FramePilot AI")
    app.setOrganizationName("FramePilotAI")
    theme.apply_theme(app)
    ctx = AppContext()
    win = MainWindow(ctx)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
