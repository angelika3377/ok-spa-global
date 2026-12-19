"""Searchable English and Chinese Curio Exchange reference."""
import json
import sys
from PySide6.QtWidgets import (QApplication, QLineEdit, QPushButton, QTableWidget,
                              QTableWidgetItem, QAbstractItemView, QLabel)
from ok.ui.qt.widget.CustomTab import CustomTab
from src.bureau_guide import ROOT, gift_guide
from src.task_icons import task_icon


class GiftPage(CustomTab):
    icon = task_icon("clues")

    @property
    def name(self):
        return "Gift Guide"

    def __init__(self):
        super().__init__()
        layout = self.vBoxLayout
        layout.addWidget(QLabel("Favourite gifts · Curio Exchange · Silver Palace Bureau"))
        search = QLineEdit()
        search.setPlaceholderText("Search by character or gift in English or Chinese")
        layout.addWidget(search)
        table = QTableWidget(0, 4)
        self.table = table
        table.setHorizontalHeaderLabels(["Character", "Gift", "Trust", "Antique Coins"])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().hide()
        for person in gift_guide():
            for gift in person["gifts"]:
                row = table.rowCount()
                table.insertRow(row)
                for col, value in enumerate((person["name"]+"  "+person["name_zh"],
                                             gift["name"]+"  "+gift["name_zh"], gift["trust"],
                                             gift["price"] if gift["price"] is not None else "Personal")):
                    table.setItem(row, col, QTableWidgetItem(str(value)))
        table.resizeColumnsToContents()
        table.setMinimumHeight(390)
        layout.addWidget(table)
        search.textChanged.connect(self.filter_rows)
        copy = QPushButton("Copy MCP config · read-only gift guide and saved exploration counts")
        copy.clicked.connect(self.copy_config)
        layout.addWidget(copy)

    def filter_rows(self, text):
        for row in range(self.table.rowCount()):
            self.table.setRowHidden(row, not any(text.casefold() in self.table.item(row, col).text().casefold()
                                                 for col in (0, 1)))

    def copy_config(self):
        config = {"command": sys.executable, "args": [str(ROOT / "src/bureau_guide.py")]}
        QApplication.clipboard().setText(json.dumps({"mcpServers": {"ok-spa-guide": config}}, indent=2))
        self.sender().setText("MCP configuration copied · click to copy again")
