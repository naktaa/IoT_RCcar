import sys

try:
    from PySide2.QtWidgets import QApplication
except ImportError:
    try:
        from PySide6.QtWidgets import QApplication
        print("PySide6로 실행합니다.")
    except ImportError:
        print("PySide2 또는 PySide6가 설치되어 있지 않습니다. `pip install PySide2` 또는 `pip install PySide6` 후 다시 시도하세요.")
        sys.exit(1)

from app import MainApp


def main():
    app = QApplication(sys.argv)
    window = MainApp()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()

