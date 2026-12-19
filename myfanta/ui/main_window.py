"""Application window and navigation between pages."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..paths import ApplicationPaths
from ..settings import read_fascia_scale, read_team_composition
from .auction_page import AuctionPage
from .config_editor import ConfigFilesDialog
from .studio_page import StudioPage


class MyFantaWindow(QMainWindow):
    def __init__(self, paths: ApplicationPaths | None = None) -> None:
        super().__init__()
        self.setWindowTitle("MyFanta")
        self.resize(1100, 700)
        self.setMinimumSize(760, 480)
        self.paths = paths if paths is not None else ApplicationPaths()
        composition = read_team_composition(self.paths.team_composition)
        fascia_scale = read_fascia_scale(self.paths.fascia_labels)

        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.home_page = self._create_home_page()
        self.auction_page = AuctionPage(self.paths, composition, fascia_scale)
        self.studio_page = StudioPage(self.paths, fascia_scale)
        for page in (self.home_page, self.auction_page, self.studio_page):
            self.pages.addWidget(page)
        self.studio_button.clicked.connect(self.studio_page.start_studio)
        self.auction_button.clicked.connect(self.auction_page.start_auction)
        self.config_button.clicked.connect(self.open_config_editor)
        for page in (self.auction_page, self.studio_page):
            page.home_requested.connect(self.show_home)
            page.opened.connect(lambda page=page: self.pages.setCurrentWidget(page))

    def _create_home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(48, 48, 48, 48)
        layout.addStretch()

        title = QLabel("MyFanta")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 34px; font-weight: 700;")
        layout.addWidget(title)

        subtitle = QLabel("Scegli la modalità")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)

        self.studio_button = QPushButton("Studio")
        self.auction_button = QPushButton("Asta")
        self.config_button = QPushButton("Configurazione")
        for button in (self.studio_button, self.auction_button, self.config_button):
            button.setMinimumSize(220, 52)
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignCenter)

        layout.addStretch()
        return page

    def show_home(self) -> None:
        self.pages.setCurrentWidget(self.home_page)

    def open_config_editor(self) -> None:
        ConfigFilesDialog(self.paths.config_dir, self, paths=self.paths).exec()
