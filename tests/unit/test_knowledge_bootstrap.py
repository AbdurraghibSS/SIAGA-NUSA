"""Clean clone: PDF panduan diunduh sendiri, dan scheduler membangun koleksi RAG hanya kalau kosong."""

from pipeline import knowledge, scheduler


class FakeResp:
    def __init__(self, content: bytes, status: int = 200):
        self.content, self.status_code = content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, by_url: dict):
        self.by_url, self.calls = by_url, []

    def get(self, url, timeout=None):
        self.calls.append(url)
        resp = self.by_url.get(url)
        if isinstance(resp, Exception):
            raise resp
        return resp or FakeResp(b"%PDF-1.7 isi")


def test_download_missing_skips_existing_and_sources_without_url(tmp_path):
    with_url = [s for s in knowledge.SOURCES if s.url]
    (tmp_path / with_url[0].file).write_bytes(b"%PDF- sudah ada")
    session = FakeSession({})

    res = knowledge.download_missing(tmp_path, session)

    assert with_url[0].url not in session.calls                     # yang sudah ada tidak diunduh ulang
    assert len(session.calls) == len(with_url) - 1                  # sumber tanpa URL tidak dicoba
    assert sorted(res["downloaded"]) == sorted(s.file for s in with_url[1:])
    assert res["failed"] == []
    assert not list(tmp_path.glob("*.part"))


def test_download_missing_rejects_html_and_survives_errors(tmp_path):
    with_url = [s for s in knowledge.SOURCES if s.url]
    session = FakeSession({with_url[0].url: FakeResp(b"<html>halaman error</html>"),
                           with_url[1].url: ConnectionError("putus"),
                           with_url[2].url: FakeResp(b"", status=404)})

    res = knowledge.download_missing(tmp_path, session)

    assert set(res["failed"]) == {s.file for s in with_url[:3]}
    assert not (tmp_path / with_url[0].file).exists()               # HTML tidak disimpan sebagai PDF
    assert len(res["downloaded"]) == len(with_url) - 3


def test_scheduler_builds_knowledge_only_when_collection_empty(monkeypatch):
    calls = []
    monkeypatch.setattr(scheduler.run, "main", lambda argv: calls.append(argv) or 0)

    monkeypatch.setattr(knowledge, "collection_ready", lambda: True)
    scheduler.ensure_knowledge()
    assert calls == []

    monkeypatch.setattr(knowledge, "collection_ready", lambda: False)
    scheduler.ensure_knowledge()
    assert calls == [["knowledge"]]
