"""Private draft list and explicit save policy. Authentication stays in the browser SDK."""

from dataclasses import dataclass, field
from uuid import uuid4

from .editor import document, draft_index, save_document


@dataclass
class Library:
    visible: bool = False
    items: list | None = None
    selected: dict | None = None
    query: str = ""
    failed: bool = False
    loading: int = 0
    pending: dict = field(default_factory=dict)
    status: dict = field(default_factory=dict)
    primary_id: str | None = None

    @property
    def matches(self):
        needle = self.query.strip().lower()
        return [item for item in self.items or [] if needle in item["search"]]

    def refresh(self, app):
        if self.visible and app.online:
            app.sequence += 1
            self.loading = app.sequence
            self.failed = False
            app.effect("load", token=self.loading)

    def save(self, app, primary):
        if not app.online or (not primary and not self.selected):
            return
        if primary:
            if app.outdated or not app.draft:
                return
            text = app.draft
            self.primary_id = self.primary_id or uuid4().hex
            identifier = self.primary_id
        else:
            text, identifier = self.selected["markdown"], self.selected["id"]
        if identifier in self.pending:
            return
        record = save_document(text, False)
        if not record:
            self.status[identifier] = ("blocked", None)
            return
        app.sequence += 1
        self.pending[identifier] = (app.sequence, text, app.source.revision, primary)
        self.status.pop(identifier, None)
        app.effect("save", token=app.sequence, identifier=identifier, record=record)

    def handle(self, app, event, value):
        if event == "toggle":
            self.visible = not self.visible
            if self.visible:
                self.refresh(app)
                app.focus("saved-drafts-heading")
        elif event == "retry":
            self.refresh(app)
        elif event == "loaded" and value["token"] == self.loading:
            self.loading = 0
            self.failed = value["items"] is None
            if not self.failed:
                self.items = draft_index(value["items"])
        elif event == "filter":
            self.query = value
        elif event == "open":
            if not self.selected or self.selected["id"] != value:
                item = next((row for row in self.matches if row["id"] == value), None)
                if item:
                    self.selected = dict(item, report=document(item["markdown"]))
        elif event == "edit" and self.selected:
            self.selected.update(markdown=value, report=document(value))
        elif event == "save":
            self.save(app, value == "primary")
        elif event == "saved":
            identifier = value["identifier"]
            request = self.pending.get(identifier)
            if not request or request[0] != value["token"]:
                return
            _, text, revision, primary = self.pending.pop(identifier)
            if value["ok"]:
                self.status[identifier] = ("saved", text)
                if primary and revision == app.source.revision:
                    app.saved = (revision, text)
                self.refresh(app)
            else:
                self.status[identifier] = ("error", None)
