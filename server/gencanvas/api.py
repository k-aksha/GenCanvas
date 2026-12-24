"""Local web server: upload documents, ask questions, keep the board of answers."""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import queue
import re
import shutil
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field, SecretStr
from .rag_pipeline.config import Config
from .rag_pipeline.service import Service
from .rag_pipeline.chunk import chunk_blocks
from .rag_pipeline.parse import parse
from .rag_pipeline.stage import blocks_to_md, doc_key, md_to_blocks, put_text, staging_dir

from . import ask as asking
from . import columns, compare, count, doubt, mcp_server, pipeline, research
from .agents import Agents, Gate
from .guard import guard
from .keep import Backups, Removed
from .metrics import Metrics, components, measure
from .models import Models
from .tables import TableStore, scan
from .turns import Turns
from .uploads import Prepared, Uploads

ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger(__name__)
COLLECTION = "documents"
MAX_EACH = 6  # each one is a separate run of the model
BATCH = 16  # passages indexed in one go, about a second. A question waits for one batch at most
MAX_BYTES = 50 * 1024 * 1024
# Which version of the answering code this is. A saved answer from another version is not given again.
VERSION = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(Path(__file__).parent.rglob("*.py")))).hexdigest()[:12]
TYPES = {".pdf", ".md", ".txt", ".jpg", ".jpeg", ".png"}


class Drawn(BaseModel):
    ok: bool
    reason: str = ""


class Key(BaseModel):
    provider: str = Field(max_length=40)
    key: SecretStr = Field(min_length=1, max_length=500)


class Connection(Key):
    model: str = Field(min_length=1, max_length=200)
    agreed: bool = False


class NewAgent(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    documents: list[int] | None = None  # None: all, including ones added later


class Switch(BaseModel):
    on: bool


class Choice(BaseModel):
    model: str = Field(max_length=200)


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=500)


def same_words(question: str) -> str:
    """Capitals, spacing and the closing mark aside, is it the same question?"""
    return " ".join(question.casefold().split()).rstrip(" ?.!")


def _pipeline_home(data: Path) -> Path:
    """Where the passages are kept. A folder from before the search was named RagPipeline is renamed once."""
    old, home = data / "ragkit", data / "rag_pipeline"
    if old.exists() and not home.exists():
        old.rename(home)
    return home


def create_app(data: Path | None = None, service: Service | None = None, planner=asking.plan, helper=None, hosts: list[str] | None = None) -> FastAPI:
    data = data or Path(os.environ.get("GENCANVAS_DATA", ROOT / "data"))
    svc = service or Service(replace(Config.from_env(), home=_pipeline_home(data)))
    guard(svc.store(COLLECTION))
    svc.embedder = prepared = Prepared(svc.embedder)
    tables = TableStore(data / "board.db")
    uploads = data / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    incoming = data / "incoming"
    shutil.rmtree(incoming, ignore_errors=True)  # left over from files that were waiting when it last stopped
    incoming.mkdir()
    removed, backups = Removed(data), Backups(data)
    due = threading.Event()  # set when a backup is wanted sooner than the next look
    one_at_a_time = Turns()  # one model in memory, so questions queue
    one_file = threading.Lock()
    metrics = Metrics(tables.db, tables.lock)
    metrics.backfill_answers()
    models = Models(svc.cfg.ollama_url, os.environ.get("GENCANVAS_MODEL", "gemma4-e2b-base"), svc.cfg.embed_model,
                    saved=metrics.fact("model"), save=lambda name: metrics.set_fact("model", name),
                    check=asking.can_answer, recall=metrics.fact, remember=metrics.set_fact)
    checking = threading.Lock()
    # A stand-in planner has no model behind it, so there is nothing to ask again.
    again = (lambda *doubted: doubt.stands(models.current, *doubted)) if planner is asking.plan else None
    prove = (lambda *asked: doubt.prove(models.current, *asked)) if planner is asking.plan else None
    find = (lambda *asked: doubt.find(models.current, *asked)) if planner is asking.plan else None
    pick = (lambda *asked: columns.pick(models.current, *asked)) if planner is asking.plan else None
    helper = helper or (research.Helper(models) if planner is asking.plan else research.NoHelper())
    agents = Agents(tables.db, tables.lock, metrics)

    def keep_house():
        while True:
            try:
                removed.expire()
                with one_at_a_time.background:  # so nothing changes while it is copied
                    backups.daily()
            except Exception:
                log.exception("could not make today's backup")
            due.wait(3600)
            due.clear()

    @contextlib.asynccontextmanager
    async def lifespan(_):
        threading.Thread(target=keep_house, daemon=True).start()
        async with mcp.session_manager.run():  # a mounted app's own start-up does not run
            yield

    app = FastAPI(title="gencanvas", lifespan=lifespan)

    def scan_pdf(path: Path, progress):
        from pdfminer.pdfdocument import PDFPasswordIncorrect
        from pdfplumber.utils.exceptions import PdfminerException
        try:
            return scan(path, progress)
        except PdfminerException as e:
            if any(isinstance(x, PDFPasswordIncorrect) for x in (*e.args, e.__cause__, e.__context__)):
                raise HTTPException(422, f"{path.name} is locked with a password. Save a copy without the password and add that.") from e
            raise HTTPException(422, f"{path.name} is damaged or is not really a PDF. Try opening it, then save a new copy and add that.") from e

    def text_of(path: Path) -> str:
        return (staging_dir(svc.cfg, COLLECTION) / doc_key(path) / "content.md").read_text(encoding="utf-8")

    def measured(path: Path, scanned=None) -> dict:
        found, rejected, pages = scanned or (scan(path) if path.suffix.lower() == ".pdf" else ([], 0, None))
        passages = next((d["chunks"] for d in svc.store(COLLECTION).list_documents() if d["path"] == str(path)), 0)
        return {**measure(text_of(path)), "bytes": path.stat().st_size, "pages": pages, "passages": passages, "tables": len(found), "rejected": rejected}

    def backfill_documents():
        """Documents added before logging began: measured from the stored copy, so there is no reading time."""
        known = metrics.known_documents()
        for d in svc.store(COLLECTION).list_documents():
            path = Path(d["path"])
            try:
                if d["path"] not in known and path.exists():
                    added = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(path.stat().st_mtime))
                    metrics.parsed(d["path"], "read", **measured(path), created=added, backfilled=1)
            except Exception:
                log.exception("could not measure %s", path.name)

    if any(d["path"] not in metrics.known_documents() for d in svc.store(COLLECTION).list_documents()):
        threading.Thread(target=backfill_documents, daemon=True).start()

    def shared(only: set[str] | None) -> list[dict]:
        return [d for d in svc.store(COLLECTION).list_documents() if only is None or d["path"] in only]

    def counted(word: str, only=None) -> dict[str, int]:
        return {Path(d["path"]).name: count.occurrences(word, text_of(Path(d["path"]))) for d in shared(only)}

    @app.exception_handler(RuntimeError)
    async def failed(_, e: RuntimeError):
        return JSONResponse({"detail": str(e)}, status_code=503)

    @app.get("/api/documents")
    def documents():
        found, facts = tables.all(), metrics.latest()
        return [{"id": d["id"], "name": Path(d["path"]).name, "chunks": d["chunks"], **facts.get(d["path"], {}),
                 "tables": [{"title": t.title, "page": t.page, "rows": len(t.rows)} for t in found if t.doc == d["path"]]}
                for d in svc.store(COLLECTION).list_documents()]

    @app.get("/api/documents/search")
    def search_inside(q: str):
        """Where a word or phrase occurs in each document, on every page."""
        out = {}
        for d in svc.store(COLLECTION).list_documents():
            if hit := count.find(q[:100], [(b.page, b.text) for b in md_to_blocks(text_of(Path(d["path"])))]):
                out[d["id"]] = hit
        return out

    def save(file: UploadFile) -> Path:
        name = re.sub(r"[^\w. -]", "_", Path(file.filename or "").name).lstrip(".")
        if Path(name).suffix.lower() not in TYPES:
            metrics.parsed(name, "refused", reason="Not a PDF, Markdown, text or picture file")
            raise HTTPException(415, "Please upload a PDF, Markdown, text, JPG or PNG file.")
        body = file.file.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            metrics.parsed(name, "refused", reason="Larger than 50 MB")
            raise HTTPException(413, "That file is larger than 50 MB.")
        # It waits in a folder of its own, so a file that cannot be read never replaces one that could.
        path = Path(tempfile.mkdtemp(dir=incoming)) / name
        path.write_bytes(body)
        return path

    @contextlib.contextmanager
    def in_place(new: Path, path: Path):
        """Puts a new file where it belongs. If reading it fails, the version before it comes back."""
        staged, kept = staging_dir(svc.cfg, COLLECTION) / doc_key(path), new.parent / "before"
        kept.mkdir()
        if path.exists():
            shutil.copy2(path, kept / "file")
        if staged.exists():
            shutil.copytree(staged, kept / "staged")
        try:
            os.replace(new, path)
            yield
        except BaseException:
            path.unlink(missing_ok=True)
            shutil.rmtree(staged, ignore_errors=True)
            if (kept / "file").exists():
                os.replace(kept / "file", path)
            if (kept / "staged").exists():
                shutil.move(kept / "staged", staged)
            raise

    def read(new: Path, progress=lambda stage, part: None) -> int:
        """Reads one file into the search index and the tables. Returns how many tables it found."""
        try:
            return read_as(new, (uploads / new.name).resolve(), progress)
        finally:
            shutil.rmtree(new.parent, ignore_errors=True)

    def prepare(new: Path, path: Path, progress) -> tuple[str, dict]:
        """The file's text, and a vector for each passage. Questions go in between the batches."""
        progress("text", 0)
        try:
            text = re.sub(r"\r\n?", "\n", blocks_to_md(parse(new, svc.cfg.parser)))
        except Exception as e:
            raise HTTPException(422, f"Could not read {path.name}: {e}.") from e
        passages = [c.text for c in chunk_blocks(md_to_blocks(text), svc.cfg.chunk_words, svc.cfg.chunk_overlap)] if text.strip() else []
        if not passages:
            raise HTTPException(422, f"Could not read {path.name}: no text was found in it.")
        now = svc.store(COLLECTION).find_by_path(str(path))
        if now and now["sha256"] == hashlib.sha256(text.encode()).hexdigest():
            return text, {}  # the same text is there already
        vectors: dict = {}
        for i in range(0, len(passages), BATCH):
            with one_at_a_time.background:
                try:
                    vectors.update(zip(passages[i:i + BATCH], svc.embedder.embed(passages[i:i + BATCH])))
                except Exception as e:
                    raise HTTPException(422, f"Could not read {path.name}: {e}.") from e
            progress("index", min(1, (i + BATCH) / len(passages)))
        return text, vectors

    def read_as(new: Path, path: Path, progress) -> int:
        with one_file:
            t0, size = time.perf_counter(), new.stat().st_size
            try:
                scanned = scan_pdf(new, lambda part: progress("tables", part)) if path.suffix.lower() == ".pdf" else ([], 0, None)
                text, vectors = prepare(new, path, progress)
                # Everything slow is done. The new version goes in with one short turn, so a question sees the old one or the new one.
                with one_at_a_time.background:
                    documents_change()
                    with in_place(new, path), prepared.using(vectors):
                        put_text(svc.cfg, COLLECTION, path, text)
                        stats = svc.ingest(COLLECTION, [path])
                        if stats.failed:
                            raise HTTPException(422, f"Could not read {path.name}: {stats.failed[0].split(': ', 1)[-1]}.")
                        tables.replace_document(str(path), scanned[0])
                    values = measured(path, scanned)
            except Exception as e:
                metrics.parsed(str(path), "failed", reason=str(getattr(e, "detail", None) or e)[:300], bytes=size, seconds=round(time.perf_counter() - t0, 1))
                raise
            metrics.parsed(str(path), "read", **values, seconds=round(time.perf_counter() - t0, 1))
            return len(scanned[0])

    @app.post("/api/documents")
    def upload(file: UploadFile):
        path = save(file)
        return {"name": path.name, "tables": read(path)}

    returning: dict[Path, str] = {}  # files being put back, and where each is kept until it has been read

    def read_and_settle(new: Path, progress) -> int:
        kept = returning.pop(new, None)
        found = read(new, progress)
        if kept:
            removed.erase(kept)
        return found

    queue_of_files = Uploads(read_and_settle)

    @app.get("/api/removed")
    def list_removed():
        return removed.list()

    @app.post("/api/removed/{removed_id}/restore", status_code=202)
    def put_back(removed_id: str):
        """Reads the file again like a new one. It stays among the removed until that has worked."""
        found = removed.find(removed_id)
        if not found:
            raise HTTPException(404, "That document is no longer kept.")
        file, name = found
        if any(Path(d["path"]).name == name for d in svc.store(COLLECTION).list_documents()):
            raise HTTPException(409, f"There is already a document named {name}. Remove that one first.")
        if any(kept == removed_id and waiting.exists() for waiting, kept in returning.items()):  # a cancelled one has no file
            raise HTTPException(409, "That document is already being put back.")
        new = Path(tempfile.mkdtemp(dir=incoming)) / name
        shutil.copy2(file, new)
        returning[new] = removed_id
        return queue_of_files.add(new)

    @app.delete("/api/removed/{removed_id}", status_code=204)
    def erase(removed_id: str):
        if not removed.erase(removed_id):
            raise HTTPException(404, "That document is no longer kept.")
        backups.forget()
        due.set()

    @app.post("/api/uploads", status_code=202)
    def upload_many(files: list[UploadFile]):
        """Takes any number of files and reads them one by one in the background."""
        jobs = []
        for f in files:
            try:
                jobs.append(queue_of_files.add(save(f)))
            except HTTPException as e:
                jobs.append(queue_of_files.refused(Path(f.filename or "file").name, e.detail))
        return jobs

    @app.get("/api/uploads")
    def uploading():
        return queue_of_files.list()

    @app.delete("/api/uploads/{job_id}", status_code=204)
    def dismiss_upload(job_id: int):
        if not queue_of_files.dismiss(job_id):
            raise HTTPException(409, "That file is being read or is already done.")

    @app.delete("/api/documents/{doc_id}", status_code=204)
    def remove_document(doc_id: int):
        with one_at_a_time:
            store = svc.store(COLLECTION)
            doc = store.get_document(doc_id)
            if doc is None:
                raise HTTPException(404, "That document is no longer here.")
            documents_change()
            path = Path(doc["path"])
            # reading a file re-indexes everything left in staging, so a copy there would bring the document back.
            shutil.rmtree(staging_dir(svc.cfg, COLLECTION) / doc_key(path), ignore_errors=True)
            store.delete_document(doc_id)
            tables.remove_document(str(path))
            metrics.forget_document(str(path))
            agents.forget(str(path))
            if path.parent == uploads.resolve():
                if path.exists():
                    removed.put(path)

    @app.get("/api/board")
    def board():
        with tables.lock:
            rows = tables.db.execute("SELECT id,question,messages,meta FROM answers ORDER BY id DESC").fetchall()
        return [{"id": i, "question": q, "messages": json.loads(m), "meta": json.loads(x)} for i, q, m, x in rows]

    @app.delete("/api/board/{answer_id}", status_code=204)
    def remove(answer_id: int):
        with tables.lock, tables.db:
            tables.db.execute("DELETE FROM answers WHERE id=?", (answer_id,))
        metrics.forget_answer(answer_id)

    @app.delete("/api/board", status_code=204)
    def clear_history():
        """Deletes every saved answer. One still being written is empty until it is done, so it is left alone."""
        with tables.lock, tables.db:
            gone = [i for i, in tables.db.execute("DELETE FROM answers WHERE messages != '[]' RETURNING id").fetchall()]
        for answer_id in gone:
            metrics.forget_answer(answer_id)
        backups.forget()
        due.set()

    def free(before):
        """Takes the previous model out of memory, once it has finished answering."""
        def run():
            with one_at_a_time:
                try:
                    if before != models.current:
                        models.unload(before)
                except OSError:
                    log.info("could not unload %s", before.name)
        threading.Thread(target=run, daemon=True).start()

    def online(work):
        try:
            return work()
        except PermissionError as e:
            raise HTTPException(403, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/settings/online/models")
    def online_models(k: Key):
        return online(lambda: models.online_models(k.provider, k.key.get_secret_value()))

    @app.put("/api/settings/online")
    def connect(c: Connection):
        def work():
            if not c.agreed:
                raise ValueError("Agree first that text from your documents will be sent to this company.")
            return models.connect(c.provider, c.model, c.key.get_secret_value())
        free(online(work))
        return models.report()

    @app.delete("/api/settings/online")
    def disconnect():
        models.disconnect()
        return models.report()

    @app.get("/api/setup")
    def setup():
        return models.setup()

    @app.get("/api/settings")
    def settings():
        report = models.report()
        if report["checking"] and checking.acquire(blocking=False):
            def run():
                try:
                    with one_at_a_time.background:  # questions wait a moment instead of sharing memory with a second model
                        models.check_new()
                except OSError:
                    log.info("could not test the installed models")
                finally:
                    checking.release()
            threading.Thread(target=run, daemon=True).start()
        return report

    @app.put("/api/settings")
    def choose_model(c: Choice):
        try:
            before = models.choose(c.model)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except OSError as e:
            raise HTTPException(503, "Ollama is not running.") from e
        free(before)
        return models.report()

    @app.get("/api/metrics")
    def report():
        return metrics.report()

    @app.post("/api/metrics/ui/{log_id}", status_code=204)
    def drawn(log_id: int, d: Drawn):
        """The page says whether it could draw an answer; the server only knows the A2UI was valid."""
        metrics.drawn(log_id, d.ok, d.reason)

    def documents_change():
        """Called in the same turn as the change, just before it, so no answer from before can pass as current."""
        metrics.set_fact("documents_version", str(int(metrics.fact("documents_version") or 0) + 1))

    def basis() -> str:
        """Everything an answer depends on, besides the question."""
        return f"{VERSION} {models.current.provider} {models.current.name} {metrics.fact('documents_version') or 0}"

    def saved_answer(question: str) -> dict | None:
        """The answer to the same question, if nothing it depends on has changed since."""
        now = basis()  # takes the same lock, so not inside it
        with tables.lock:
            rows = tables.db.execute("""SELECT id, question, messages, meta, created FROM answers WHERE json_extract(meta, '$.basis') = ?
                AND NOT EXISTS (SELECT 1 FROM ui_log WHERE answer_id = answers.id AND status = 'failed') ORDER BY id DESC""", (now,)).fetchall()
        for i, asked, messages, meta, created in rows:
            if same_words(asked) == same_words(question):
                return {"id": i, "question": asked, "messages": json.loads(messages), "meta": json.loads(meta), "reused": created.replace(" ", "T") + "Z"}
        return None

    def closest(query: str, k: int, only: set[str] | None) -> list:
        """The best passages from the documents that may be seen."""
        if only is None:
            return svc.search(COLLECTION, query, k=k)
        # the search ranks everything, so look as deep as it takes for the shared documents to come up.
        everything = sum(d["chunks"] for d in svc.store(COLLECTION).list_documents())
        return [h for h in svc.search(COLLECTION, query, k=max(k, everything)) if h.path in only][:k]

    def passages_for(question: str, only=None) -> list:
        ranked = closest(question, 40, only)
        hits = asking.pick_passages(question, ranked)
        if asking.wants_overview(question):
            store, wanted = svc.store(COLLECTION), {h.path for h in hits}
            docs = [d for d in store.list_documents() if d["path"] in wanted][:4]
            starts = [h for d in docs for h in asking.opening(store, d["id"], 700 // len(docs))]
            hits = starts + [h for h in hits if h.chunk_id not in {s.chunk_id for s in starts}][:4]
        return asking.with_lead_in(svc.store(COLLECTION), hits)

    def answer(q: Question, say=lambda stage: None, only: set[str] | None = None, keep: bool = True) -> dict:
        """Answers one question. `say` is told each real step as it starts, so the page can show it.

        `only` limits it to some documents. With `keep` off the answer is not added to the history."""
        if not shared(only):
            raise HTTPException(409, "Upload a document first.")
        if only is None and (ready := saved_answer(q.question)):
            return ready
        waiting = lambda ahead: say(f"{ahead} question{'s' if ahead > 1 else ''} ahead of yours" if ahead else "Waiting a moment for other work to finish")
        with one_at_a_time.question(waiting):
            if only is None and (ready := saved_answer(q.question)):  # someone ahead asked the same
                return ready
            t0, based_on = time.perf_counter(), basis()
            step, answer_id = "Searching the documents", None
            word = count.term(q.question)
            each = not word and asking.wants_each(q.question) and asking.wants_overview(q.question)
            try:
                pair = None
                if not word and not each:
                    pair = compare.evidence(q.question, lambda text: passages_for(text, only), [t for t in tables.all() if only is None or t.doc in only])
                if pair:
                    (a, b, topic), first, second = pair
                    names = tuple(re.sub(r"^(the|our|my) ", "", s, flags=re.I) for s in (a, b))
                    say(f"Reading {names[0]} and {names[1]} apart")
                    step = "Model's plan"
                    text = lambda hits: "\n".join(h.text for h in hits)
                    rows = compare.unnamed(compare.checked(helper.compare(topic, names[0], text(first), names[1], text(second)), text(first), text(second)), names)
                    if not rows:
                        pair = None  # nothing could be set side by side, so answer it the ordinary way
                if pair:
                    pass
                elif each:
                    store, docs = svc.store(COLLECTION), shared(only)
                    parts = []
                    for i, d in enumerate(docs[:MAX_EACH], 1):
                        name = Path(d["path"]).stem
                        say(f"Reading {name} ({i} of {min(len(docs), MAX_EACH)})")
                        # Openings are often prefaces, so add the passages closest to the title's subject.
                        near = closest(f"{name}: main argument and conclusion", 60, only)
                        hits = [h for h in near if h.path == d["path"]][:4]
                        hits += [h for h in asking.opening(store, d["id"], 300) if h.chunk_id not in {x.chunk_id for x in hits}]
                        hits = asking.with_lead_in(store, hits)
                        step = "Model's plan"
                        question = f"What is the subject of “{name}”, and what does it argue or set out? Leave out how it was written or published."
                        parts.append((name, planner(models.current, question, hits, []), hits))
                elif not word:
                    say("Working out what you are asking")
                    questions = helper.split(q.question)
                    evidence = research.gather(questions, lambda text: passages_for(text, only), helper, [t for t in tables.all() if only is None or t.doc in only], say)
                    step = "Model's plan"
                    for i, e in enumerate(evidence, 1):
                        of = f"part {i} of {len(evidence)}" if len(evidence) > 1 else "the answer"
                        say(f"Writing {of} from {len(e['hits'])} passages")
                        e["plan"] = planner(models.current, e["question"], e["hits"], e["tables"])
                else:
                    say(f"Counting “{word}” on every page")
                if keep:
                    with tables.lock, tables.db:
                        answer_id = tables.db.execute("INSERT INTO answers(question,messages,meta) VALUES(?, '[]', '{}')", (q.question,)).lastrowid
                step = "Building the A2UI"
                surface = f"answer-{answer_id or 'agent'}"
                if pair:
                    messages, meta = compare.compose(surface, names, rows, first, second)
                elif word:
                    messages, meta = asking.compose_count(surface, word, counted(word, only))
                elif each:
                    messages, meta = asking.compose_each(surface, parts, max(0, len(docs) - MAX_EACH))
                else:
                    checks = ("fix", "doubt", "extras") if len(evidence) == 1 else ("fix", "doubt")  # Tabs cannot sit inside a card of several answers
                    made = [pipeline.answer(surface, e["plan"], e["question"], e["hits"], e["tables"], e["covered"] if len(e["searches"]) > 1 else None, again, prove, pick, find, checks) for e in evidence]
                    messages, meta = made[0] if len(made) == 1 else asking.compose_parts(surface, made)
                    meta["steps"] = [{"question": e["question"], "searches": e["searches"], "covered": e["covered"], "passages": len(e["hits"]),
                                      "documents": len({h.path for h in e["hits"]}), "table": next((t.title for t in e["tables"] if t.id == m["table"]), None)}
                                     for e, (_, m) in zip(evidence, made)]
                meta["seconds"] = round(time.perf_counter() - t0, 1)
                if based_on == basis():  # else the model was changed halfway
                    meta["basis"] = based_on
                meta["log"] = metrics.generated(q.question if keep else "Asked by an agent", "checked", answer_id=answer_id, view=meta["view"], components=components(messages),
                                                notes=meta["notes"], seconds=meta["seconds"])
                if keep:
                    with tables.lock, tables.db:
                        tables.db.execute("UPDATE answers SET messages=?, meta=? WHERE id=?", (json.dumps(messages), json.dumps(meta), answer_id))
            except Exception as e:
                cut = isinstance(e, json.JSONDecodeError)
                reason = "The model's reply was cut off" if cut else f"{type(e).__name__}: {e}"
                metrics.generated(q.question if keep else "Asked by an agent", "failed", step=step, reason=reason[:300], seconds=round(time.perf_counter() - t0, 1))
                if answer_id is not None:  # do not leave an empty answer on the board
                    with tables.lock, tables.db:
                        tables.db.execute("DELETE FROM answers WHERE id=?", (answer_id,))
                if cut:
                    raise HTTPException(502, "The model's reply was cut off. Try a shorter question.") from e
                if isinstance(e, OSError):
                    raise HTTPException(503, f"The local model did not answer. Is Ollama running? ({e})" if models.current.provider == "ollama" else f"{models.current.name} did not answer. Check the connection and the key in Settings.") from e
                raise
        return {"id": answer_id, "question": q.question, "messages": messages, "meta": meta}

    @app.post("/api/ask")
    def ask(q: Question):
        return answer(q)

    @app.post("/api/ask/stream")
    def ask_stream(q: Question):
        """One JSON object per line: {"stage"} while working, then {"answer"} or {"error"}."""
        events: queue.Queue = queue.Queue()

        def work():  # its own thread, so closing the page neither loses the answer nor holds the lock
            try:
                events.put({"answer": answer(q, lambda stage: events.put({"stage": stage}))})
            except HTTPException as e:
                events.put({"error": e.detail})
            except Exception as e:
                log.exception("question failed")
                events.put({"error": str(e) if isinstance(e, RuntimeError) else "Something went wrong while answering. Please try again."})
            events.put(None)

        threading.Thread(target=work, daemon=True).start()
        return StreamingResponse((json.dumps(e) + "\n" for e in iter(events.get, None)), media_type="application/x-ndjson")

    class Shelf:
        """This app's documents, as the MCP server reads them. File names only: agents never see folder paths."""

        def documents(self, only):
            facts, found = metrics.latest(), tables.all()
            return [{"id": d["id"], "name": Path(d["path"]).name, "pages": facts.get(d["path"], {}).get("pages"), "words": facts.get(d["path"], {}).get("words"),
                     "tables": sum(t.doc == d["path"] for t in found)} for d in shared(only)]

        def _within(self, document_id, only):
            """Narrows to one document, without ever widening what may be seen."""
            return only if document_id is None else {d["path"] for d in shared(only) if d["id"] == document_id}

        def search(self, query, limit, document_id, only):
            if not (seen := shared(self._within(document_id, only))):
                return []
            hits = closest(query, limit, None if only is None and document_id is None else {d["path"] for d in seen})
            return [{"passage_id": h.chunk_id, "document": Path(h.path).name, "page": h.page, "snippet": asking._excerpt(h.text, 400)} for h in hits]

        def passage(self, passage_id, only):
            row = svc.fetch(COLLECTION, passage_id) if shared(only) else None
            return {"passage_id": row.id, "document": Path(row.path).name, "page": row.page, "text": row.text} if row and (only is None or row.path in only) else None

        def tables(self, document_id, only):
            seen = {d["path"] for d in shared(self._within(document_id, only))}
            return [{"table_id": t.id, "title": t.title, "document": Path(t.doc).name, "page": t.page, "columns": t.header, "rows": len(t.rows)} for t in tables.all() if t.doc in seen]

        def table(self, table_id, only):
            t = next((t for t in tables.all() if t.id == table_id and (only is None or t.doc in only)), None)
            return t and {"title": t.title, "document": Path(t.doc).name, "page": t.page, "columns": t.header, "rows": [[c[0] for c in r] for r in t.rows]}

        def ask(self, question, only):
            try:
                made = answer(Question(question=question), only=only, keep=False)
            except HTTPException as e:
                raise ValueError(e.detail) from e
            body = made["messages"][0]["createSurface"]
            said = [" ".join(str(c[k]) for k in ("title", "label", "text", "message", "value") if isinstance(c.get(k), (str, int, float))) for c in body["components"]]
            return {"answer": "\n".join(s for s in said if s), "data": body["dataModel"], "view": made["meta"]["view"],
                    "passages": [{"document": p["doc"], "page": p["page"], "text": p["match"].strip()} for p in made["meta"].get("passages", [])], "a2ui": made["messages"]}

    mcp = mcp_server.build(Shelf(), agents, "knowledge-base")
    app.mount("/mcp", Gate(mcp.streamable_http_app(streamable_http_path="/", json_response=True, stateless_http=True), agents))

    def agent_report() -> dict:
        report, ids = agents.report(), {d["path"]: d["id"] for d in shared(None)}
        for a in report["agents"]:
            a["documents"] = None if a["documents"] is None else [Path(p).name for p in a["documents"] if p in ids]
        return report

    @app.get("/api/agents")
    def list_agents():
        return agent_report()

    @app.put("/api/agents")
    def switch_agents(s: Switch):
        agents.switch(s.on)
        return agent_report()

    @app.post("/api/agents", status_code=201)
    def add_agent(a: NewAgent):
        paths = None if a.documents is None else [d["path"] for d in shared(None) if d["id"] in a.documents]
        if paths == []:
            raise HTTPException(400, "Choose at least one document.")
        agent_id, key = agents.add(a.name.strip() or "Agent", paths)
        return {"id": agent_id, "key": key, **agent_report()}

    @app.delete("/api/agents/{agent_id}")
    def remove_agent(agent_id: int):
        if not agents.remove(agent_id):
            raise HTTPException(404, "That agent is no longer here.")
        return agent_report()

    @app.middleware("http")
    async def fresh_page(request, call_next):
        if request.url.path == "/mcp":  # people leave the last slash off
            request.scope["path"] = "/mcp/"
        # A browser says which site a request comes from. Another site must not add, change or remove anything here.
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD") and request.url.path.startswith("/api") and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "That request came from another website, so it was refused."}, status_code=403)
        response = await call_next(request)
        if request.url.path in ("/", "/index.html"):  # else browsers keep showing the page from before an update
            response.headers["Cache-Control"] = "no-cache"
        return response

    if hosts:  # else a site could point its own name at this computer and pass as this page
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    if (ROOT / "app" / "dist").exists():
        app.mount("/", StaticFiles(directory=ROOT / "app" / "dist", html=True))
    return app


def main():
    import uvicorn

    names = [h.strip() for h in os.environ.get("GENCANVAS_HOSTS", "").split(",") if h.strip()]
    uvicorn.run(create_app(hosts=["localhost", "127.0.0.1", *names]), host="127.0.0.1", port=int(os.environ.get("GENCANVAS_PORT", "8790")))


if __name__ == "__main__":
    main()
