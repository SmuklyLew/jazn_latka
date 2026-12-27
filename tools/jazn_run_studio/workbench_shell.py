"""Operator navigation and commands over existing Window/Controller contracts."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QEvent, QObject, Qt, QSize
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QBoxLayout, QDialog, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QTabBar, QToolBar, QVBoxLayout,
)

from .core import STUDIOS
from .workbench_icons import activity_icon

if TYPE_CHECKING:
    from .window import Window


class CommandPalette(QDialog):
    def __init__(self, host: Window, commands: list[QAction]):
        super().__init__(host)
        self.setWindowTitle("Wyszukiwarka poleceń")
        self.resize(620, 400)
        layout = QVBoxLayout(self)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Szukaj polecenia lub sekcji…")
        self.query.setAccessibleName("Filtr poleceń")
        self.results = QListWidget()
        self.results.setAccessibleName("Dostępne polecenia")
        layout.addWidget(self.query)
        layout.addWidget(self.results)
        self.commands = commands
        self.query.textChanged.connect(self.filter)
        self.query.returnPressed.connect(self.execute)
        self.results.itemActivated.connect(lambda _item: self.execute())
        self.query.installEventFilter(self)
        self.filter("")

    def filter(self, text: str) -> None:
        self.results.clear()
        for index, command in enumerate(self.commands):
            if text.casefold() in command.text().casefold():
                item = QListWidgetItem(command.text().replace("&", ""))
                item.setData(Qt.ItemDataRole.UserRole, index)
                item.setToolTip(command.toolTip() or command.text())
                self.results.addItem(item)
        self.results.setCurrentRow(0)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.KeyPress and watched is getattr(self, "query", None):
            from PySide6.QtGui import QKeyEvent
            if isinstance(event, QKeyEvent) and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                delta = 1 if event.key() == Qt.Key.Key_Down else -1
                self.results.setCurrentRow(max(0, min(self.results.count() - 1, self.results.currentRow() + delta)))
                return True
        return super().eventFilter(watched, event)

    def execute(self) -> None:
        item = self.results.currentItem()
        if item is None:
            return
        action = self.commands[item.data(Qt.ItemDataRole.UserRole)]
        self.accept()
        action.trigger()


# Dedicated view containers; the existing QListWidget/QStackedWidget indices remain stable.
ACTIVITY_GROUPS = {
    "Pulpit": ("Pulpit",),
    "Czat": ("Czat lokalny",),
    "Usługi": ("Usługi i procesy", "Diagnostyka", "Połączenie z ChatGPT"),
    "MEMORY": ("Dowody MEMORY",),
    "Testy i TPA": ("Katalog testów", "TPA"),
    "Studia": ("Studia Jaźni", "Konfiguracja Qt", "Wersje Qt"),
    "Developer": ("Developer",),
    "Ustawienia": ("Ustawienia", "Modele AI", "O programie"),
}
ACTIVITY_ICONS = dict(zip(ACTIVITY_GROUPS, (
    "dashboard", "chat", "services", "memory", "tests", "studios", "developer", "settings"
)))


class WorkbenchShell(QObject):
    def __init__(self, host: Window):
        super().__init__(host)
        self.host = host
        self.commands: list[QAction] = []
        self.palette_dialog: CommandPalette | None = None
        self.compact_sidebar: bool | None = None
        self.menus = {name: host.menuBar().addMenu(name) for name in
                      ("Plik", "Edycja", "Widok", "Terminal", "Usługi", "Jaźń", "Studia", "TPA", "Narzędzia", "Pomoc")}
        self.command("Plik", "Kreator konfiguracji…", host.open_setup)
        self.command("Plik", "Instalacja i aktualizacja Jaźni…", self.open_installer)
        self.command("Plik", "Zapisz ustawienia Studio", host.save, "Ctrl+S")
        self.command("Plik", "Eksportuj raport diagnostyczny…", host.export)
        self.command("Plik", "Zamknij Studio", host.close, "Alt+F4")
        for label, method, shortcut in (("Cofnij", "undo", "Ctrl+Z"), ("Ponów", "redo", "Ctrl+Y"),
                                        ("Wytnij", "cut", "Ctrl+X"), ("Kopiuj", "copy", "Ctrl+C"),
                                        ("Wklej", "paste", "Ctrl+V"), ("Zaznacz wszystko", "selectAll", "Ctrl+A")):
            # Editors own their normal shortcuts, preserving native Qt behavior.
            self.command("Edycja", label, lambda key=method: self.edit(key))
        self.command("Widok", "Wyszukaj polecenie…", self.open_palette, "Ctrl+Shift+P")
        self.command("Widok", "Nawigacja", host.toggle_sidebar)
        self.command("Widok", "Nawigacja po lewej / prawej", host.switch_sidebar)
        self.command("Widok", "Przywróć bezpieczny układ", host.reset_layout)
        from .workbench_theme import WORKBENCH_PROFILES
        for profile in WORKBENCH_PROFILES:
            self.command("Widok", "Styl JSS: " + profile.label,
                         lambda key=profile.key: host.select_style(key))
        self.command("Widok", "Monitor Jaźni — usługi, procesy, zadania i finalizacja…", host.open_service_status)
        self.command("Widok", "Problemy", lambda: host.workspace.show(0))
        self.command("Widok", "Output / Logi", lambda: host.workspace.show(1))
        self.command("Widok", "Ostatni panel narzędzi", lambda: host.workspace.show(
            host.workspace.tabs.currentIndex()), "F12")
        self.command("Widok", "Ukryj panel narzędzi", host.workspace.dock.hide, "Shift+Esc")
        self.command("Widok", "Historia TPA i zadań", lambda: host.workspace.show(3))
        self.command("Widok", "Dane techniczne", lambda: host.workspace.show(4))
        self.command("Terminal", "Konsole zadań w dolnym panelu", lambda: host.workspace.show(2))
        self.command("Terminal", "Interaktywny lokalny PTY", lambda: host.workspace.show(5))
        self.command("Terminal", "Otwórz PowerShell w osobnym oknie", host.workspace.open_system_terminal)
        self.command("Terminal", "Otwórz lokalny czat Jaźni (run.py)", host.workspace.open_tty)
        self.command("Terminal", "Obsługa PTY / ConPTY", lambda: QMessageBox.information(
            host, "Terminal", "Konsole zadań to nie terminal TTY. Wbudowany lokalny PTY uruchamia PowerShell na Windows (opcjonalny pywinpty) lub powłokę na Linux. Obsługa zaawansowanych sekwencji VT/ANSI pozostaje ograniczona; sesja nie zarządza daemonem Jaźni."))
        self.command("Usługi", "Panel usług", lambda: host.navigate("Usługi i procesy"))
        self.command("Usługi", "Sprawdź wszystkie usługi", host.refresh_services)
        for operation, label in (("start", "Start wybranej usługi"), ("stop", "Stop wybranej usługi"), ("restart", "Restart wybranej usługi")):
            self.command("Usługi", label, lambda op=operation: host.selected_service_action(op))
        self.command("Jaźń", "Czat lokalny", lambda: host.navigate("Czat lokalny"))
        self.command("Jaźń", "Połączenie z ChatGPT", lambda: host.navigate("Połączenie z ChatGPT"))
        self.command("Jaźń", "Dowody MEMORY", lambda: host.navigate("Dowody MEMORY"))
        targets = {"operator": "Developer", "start": "Usługi i procesy", "configuration": "Konfiguracja Qt",
                   "versions": "Wersje Qt", "memory": "Dowody MEMORY", "tests": "Katalog testów"}
        for studio in STUDIOS:
            self.command("Studia", studio.label, lambda key=studio.key: self.studio(key, targets))
        for label in ("Import/Export rozmów — formularze MEMORY", "Restore MEMORY — dostępność"):
            self.command("Studia", label, lambda: QMessageBox.information(host, "Migracja Studio",
                "Pełny natywny workflow importu/restore pozostaje w P4. Klasyczne narzędzia są zachowane; operacje wymagają planu i izolowanego projektu."))
        self.command("TPA", "Otwórz TPA — 22 scenariusze", lambda: host.navigate("TPA"))
        self.command("TPA", "Rozpocznij pełny odbiór…", lambda: (host.navigate("TPA"), host.local_acceptance_panel.open_full_acceptance()), "Ctrl+Alt+T")
        self.command("TPA", "Sprawdź gotowość TPA", lambda: host.local_acceptance_panel.check_ready())
        self.command("Narzędzia", "Ustawienia", lambda: host.navigate("Ustawienia"), "Ctrl+,")
        self.command("Narzędzia", "Diagnostyka", lambda: host.navigate("Diagnostyka"))
        self.command("Narzędzia", "Developer", lambda: host.navigate("Developer"))
        self.command("Pomoc", "O programie i licencje", lambda: host.navigate("O programie"))
        self.command("Pomoc", "Wyszukaj polecenie…", self.open_palette)
        self.section_tabs = QTabBar()
        self.section_tabs.setObjectName("heartSectionTabs")
        self.section_tabs.setAccessibleName("Otwarte sekcje Studio")
        self.section_tabs.setExpanding(False)
        self.section_tabs.setUsesScrollButtons(True)
        self.section_tabs.setMovable(True)
        self.section_tabs.setTabsClosable(True)
        self.section_tabs.tabCloseRequested.connect(self.close_section_tab)
        canvas = host.topbar.parentWidget()
        layout = canvas.layout() if canvas is not None else None
        if isinstance(layout, QBoxLayout):
            layout.insertWidget(1, self.section_tabs)
        self.section_tabs.currentChanged.connect(self.select_tab)
        host.nav.currentRowChanged.connect(self.sync_section)
        self.activity = QToolBar("Aktywność", host)
        self.activity.setObjectName("heartActivityBar")
        self.activity.setAccessibleName("Pasek aktywności JSS")
        self.activity.setMovable(False)
        self.activity.setFloatable(False)
        self.activity.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.activity.setIconSize(QSize(22, 22))
        self.activity.setMinimumWidth(48)
        self.activity.setMaximumWidth(48)
        self.active_group = "Pulpit"
        self.activity_actions: dict[str, QAction] = {}
        for group, kind in ACTIVITY_ICONS.items():
            action = self.activity.addAction(activity_icon(kind, "#B8C6D5"), group)
            action.setCheckable(True)
            action.setToolTip("Otwórz obszar: " + group)
            action.triggered.connect(lambda _checked=False, name=group: self.activate_group(name))
            self.activity_actions[group] = action
        host.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.activity)
        host.installEventFilter(self)
        self.sync_section(host.nav.currentRow())

    def command(self, menu: str, label: str, callback: Callable, shortcut: str = "") -> None:
        action = self.menus[menu].addAction(label)
        action.setToolTip(menu + " / " + label)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(lambda _checked=False: self.host.guard(callback))
        self.commands.append(action)

    def open_installer(self) -> None:
        import subprocess
        import sys
        try:
            script = self.host.core.root / "install.py"
            if not script.is_file():
                raise FileNotFoundError("Brak install.py w folderze SYSTEMU.")
            subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", str(script),
                              "--from-jss"], cwd=self.host.core.root)
        except OSError as exc:
            QMessageBox.warning(self.host, "Instalator", str(exc))

    def open_palette(self) -> None:
        self.palette_dialog = CommandPalette(self.host, self.commands)
        self.palette_dialog.show()
        self.palette_dialog.query.setFocus()

    def edit(self, method: str) -> None:
        widget = self.host.focusWidget()
        callback = getattr(widget, method, None)
        if callable(callback):
            callback()
        else:
            self.host.statusBar().showMessage("Pole z fokusem nie obsługuje tej operacji edycji.", 5000)

    def studio(self, key: str, targets: dict[str, str]) -> None:
        self.host.navigate(targets.get(key, "Studia Jaźni"))
        index = self.host.studio_choice.findData(key)
        if key not in targets and index >= 0:
            self.host.studio_choice.setCurrentIndex(index)
            self.host.load_studio_operations()

    @staticmethod
    def group_for_section(title: str) -> str:
        return next((group for group, sections in ACTIVITY_GROUPS.items()
                     if title in sections), "Pulpit")

    def apply_activity_filter(self, search: str | None = None) -> None:
        """Activity groups replace a monolithic page list; search spans all sections."""
        text = (self.host.section_search.text() if search is None else search).casefold().strip()
        visible = set(ACTIVITY_GROUPS[self.active_group])
        for row in range(self.host.nav.count()):
            item = self.host.nav.item(row)
            item.setHidden(text not in item.text().casefold() if text else item.text() not in visible)
        # Section search is global, including while the chat sidebar is active.
        page_matches = any(not self.host.nav.item(i).isHidden() for i in range(self.host.nav.count()))
        is_chat = self.active_group == "Czat" and (not text or not page_matches)
        self.host.nav.setVisible(not is_chat)
        self.host.chat_sidebar.setVisible(is_chat)
        self.host.sidebar_heading.setText("WYNIKI" if text else "ROZMOWY" if is_chat else self.active_group.upper())
        for index in range(self.host.chat_session_list.count()):
            item = self.host.chat_session_list.item(index)
            item.setHidden(bool(text and text not in item.text().casefold()))
        for group, action in self.activity_actions.items():
            action.setChecked(group == self.active_group)

    def activate_group(self, group: str) -> None:
        if group not in ACTIVITY_GROUPS:
            return
        self.active_group = group
        self.apply_activity_filter()
        if self.host.current_section.text() not in ACTIVITY_GROUPS[group]:
            self.host.navigate(ACTIVITY_GROUPS[group][0])
        else:
            self.host.nav.setFocus()

    def refresh_activity_icons(self) -> None:
        from .workbench_theme import workbench_colors
        c = workbench_colors(self.host.core.settings.theme, self.host.core.settings.accent)
        for group, action in self.activity_actions.items():
            action.setIcon(activity_icon(ACTIVITY_ICONS[group], c.accent if action.isChecked() else c.muted))

    def sync_section(self, row: int) -> None:
        item = self.host.nav.item(row)
        if item is None:
            return
        title = item.text()
        self.active_group = self.group_for_section(title)
        self.apply_activity_filter()
        self.refresh_activity_icons()
        index = next((i for i in range(self.section_tabs.count()) if self.section_tabs.tabText(i) == title), -1)
        if index < 0:
            index = self.section_tabs.addTab(title)
        self.section_tabs.setCurrentIndex(index)

    def select_tab(self, index: int) -> None:
        if index >= 0:
            self.host.navigate(self.section_tabs.tabText(index))

    def close_section_tab(self, index: int) -> None:
        """Close a navigation tab, never its runtime-owned view or active job."""
        if not 0 <= index < self.section_tabs.count():
            return
        closing_current = index == self.section_tabs.currentIndex()
        self.section_tabs.removeTab(index)
        # A closed tab is reopened by the normal navigation handler. Preserve
        # the central widget and all of its jobs, including when it was last.
        if closing_current and self.section_tabs.count() == 0:
            self.host.statusBar().showMessage(
                "Zakładka zamknięta. Wybierz sekcję w nawigacji, aby ją przywrócić.",
                5000,
            )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize and watched is getattr(self, "host", None):
            compact = self.host.width() < 1050
            if compact and self.compact_sidebar is None:
                self.compact_sidebar = not self.host.sidebar.isHidden()
                self.host.sidebar.hide()
            elif not compact and self.compact_sidebar is not None:
                self.host.sidebar.setVisible(self.compact_sidebar)
                self.compact_sidebar = None
            self.activity.setVisible(True)
            self.section_tabs.setVisible(not compact)
            self.host.workbench_status.setVisible(not compact)
        return False
