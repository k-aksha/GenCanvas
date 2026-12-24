"""The promise: one command takes a new computer to a running GenCanvas. It downloads nothing without a yes, never installs a
file it cannot verify, says plainly what is missing, and does no work twice. Stand-ins replace every outside program."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODEL_SHA = "fa401b55b07ee70a54c6dae3903c783a6e65064312529ea57175cb5f8dec6634"  # published by Google, and the file this app was tested with
VISION_SHA = "021059cce659fe7f9170d5599761d7bbaf644b798dab9503aca30dc43e6beb14"
HASH = f'[ -e "$T/bad_file" ] && echo "0000  -" && exit; case "$*" in *mmproj*) echo "{VISION_SHA}  -";; *) echo "{MODEL_SHA}  -";; esac'
STUBS = {
    # curl: a download writes a file; an address answers only if its marker exists
    "curl": '''for a; do url=$a; done
case "$*" in
 *huggingface*) echo "curl $*" >> "$T/log"; [ -e "$T/offline" ] && exit 6
   while [ $# -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done; echo model > "$out";;
 *api/version*) [ -e "$T/ollama_up" ] || exit 7;;
 *api/documents*) [ -e "$T/gencanvas_up" ] || exit 22; echo "[]";;
 *) [ -e "$T/port_taken" ] || [ -e "$T/gencanvas_up" ] || exit 7;;
esac''',
    "ollama": '''echo "ollama $*" >> "$T/log"
case $1 in
 list) echo "NAME ID SIZE"; cat "$T/models" 2>/dev/null; exit 0;;
 pull) echo "$2:latest x" >> "$T/models";;
 create) grep -q "RENDERER gemma4" "$4" || exit 9; cp "$4" "$T/modelfile"; grep -q mmproj "$4" && touch "$T/vision"; echo "$2:latest x" >> "$T/models";;
 show) case "$*" in *--modelfile*) echo "FROM $T/blob";; *) echo completion; [ -e "$T/vision" ] && echo vision;; esac; exit 0;;
 serve) touch "$T/ollama_up"; sleep 5;;
esac''',
    "uv": 'echo "uv $* in $(basename "$PWD")" >> "$T/log"; case "$*" in *gencanvas.api*) mkdir -p .venv; touch "$T/gencanvas_up"; sleep 1.5;; esac',
    "node": 'cat "$T/node_version"',
    "npm": 'echo "npm $*" >> "$T/log"; case $1 in ci) mkdir -p node_modules; touch node_modules/.package-lock.json;; run) mkdir -p dist; echo page > dist/index.html;; esac',
    "shasum": HASH,
    "sha256sum": HASH,
    "open": 'echo "open $*" >> "$T/log"; case "$*" in "-a Ollama") touch "$T/ollama_up";; esac',
    "xdg-open": 'echo "open $*" >> "$T/log"',
    "df": 'echo "Filesystem 1024-blocks Used Available Capacity Mounted"; echo "disk 0 0 $(cat "$T/free_kb") 1% /"',
}


class Computer:
    def __init__(self, tmp):
        self.t, self.home, self.bin = tmp, tmp / "my gencanvas", tmp / "bin"  # a space in the folder's name must not matter
        self.bin.mkdir()
        for name, body in STUBS.items():
            (self.bin / name).write_text(f"#!/bin/sh\n{body}\n")
            (self.bin / name).chmod(0o755)
        for d in ("app/src", "app/public", "docs", "catalog", "server"):
            (self.home / d).mkdir(parents=True)
        for f in ("app/src/main.tsx", "app/package-lock.json", "app/index.html", "docs/start.md"):
            (self.home / f).write_text("x")
        shutil.copy2(ROOT / "gencanvas", self.home / "gencanvas")
        (tmp / "node_version").write_text("22.11.0")
        (tmp / "free_kb").write_text("50000000")

    def mark(self, name): (self.t / name).touch()

    def without(self, *names):
        for n in names:
            (self.bin / n).unlink()

    def run(self, *args, say="", **env):
        r = subprocess.run([self.home / "gencanvas", *args], input=say, text=True, capture_output=True, timeout=30, cwd=self.t,
                           env={"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.t), "T": str(self.t), **env})
        r.said = r.stdout + r.stderr
        return r

    @property
    def log(self):
        return (self.t / "log").read_text() if (self.t / "log").exists() else ""

    def forget(self):
        (self.t / "log").unlink(missing_ok=True)
        (self.t / "gencanvas_up").unlink(missing_ok=True)


@pytest.fixture
def pc(tmp_path):
    return Computer(tmp_path)


def test_a_new_computer_ends_with_gencanvas_open(pc):
    pc.mark("ollama_up")
    r = pc.run(say="y\n")
    assert r.returncode == 0, r.said
    order = [pc.log.index(x) for x in ("ollama pull embeddinggemma", "huggingface.co/google/gemma-4", "ollama create gemma4-e2b-base", "npm ci", "npm run build", "gencanvas.api in server", "open http://localhost:8790")]
    assert order[:3] == sorted(order[:3]) and order[3:] == sorted(order[3:])
    assert "3.3 GB" in r.said and "0.6 GB" in r.said


@pytest.mark.parametrize("answer", ["n\n", "\n", "", "what\n"])
def test_nothing_is_downloaded_without_a_yes(pc, answer):
    pc.mark("ollama_up")
    r = pc.run(say=answer)
    assert r.returncode != 0
    assert not any(x in pc.log for x in ("pull", "huggingface", "npm", "uv", "create"))


def test_check_only_reports(pc):
    pc.mark("ollama_up")
    r = pc.run("--check")
    assert "gemma4-e2b-base" in r.said and "embeddinggemma" in r.said
    assert not any(x in pc.log for x in ("pull", "huggingface", "npm", "uv", "create", "serve", "open"))
    assert not (pc.home / "app/dist").exists()


def test_the_second_time_it_just_starts_and_asks_nothing(pc):
    pc.mark("ollama_up")
    pc.run("--yes"); pc.forget()
    r = pc.run()
    assert r.returncode == 0, r.said
    assert "gencanvas.api" in pc.log and not any(x in pc.log for x in ("pull", "huggingface", "npm", "create"))


def test_the_page_is_built_again_after_an_update_without_asking(pc):
    pc.mark("ollama_up")
    pc.run("--yes"); pc.forget()
    later = (pc.home / "app/dist/index.html").stat().st_mtime + 10
    os.utime(pc.home / "docs/start.md", (later, later))
    pc.run()
    assert "npm run build" in pc.log and "npm ci" not in pc.log


def test_a_model_file_that_is_not_the_expected_one_is_refused_and_removed(pc):
    pc.mark("ollama_up"); pc.mark("bad_file")
    r = pc.run("--yes")
    assert r.returncode != 0 and "ollama create" not in pc.log and "gencanvas.api" not in pc.log
    assert not list(pc.home.rglob("*.gguf*"))


def test_a_download_that_breaks_off_can_go_on_later(pc):
    pc.mark("ollama_up"); pc.mark("offline")
    r = pc.run("--yes")
    assert r.returncode != 0 and "again" in r.said and "create" not in pc.log
    (pc.t / "offline").unlink()
    assert pc.run("--yes").returncode == 0
    assert "-C -" in pc.log  # curl's way to carry on where it stopped


def test_the_big_file_is_not_left_behind_twice(pc):
    pc.mark("ollama_up")
    pc.run("--yes")
    assert not list(pc.home.rglob("*.gguf*"))


@pytest.mark.parametrize("tool,site", [("ollama", "ollama.com"), ("uv", "astral.sh/uv"), ("node", "nodejs.org")])
def test_a_missing_tool_is_named_with_where_to_get_it(pc, tool, site):
    pc.mark("ollama_up"); pc.without(tool)
    r = pc.run("--yes")
    assert r.returncode != 0 and site in r.said and "gencanvas.api" not in pc.log and "huggingface" not in pc.log


def test_someone_without_ollama_is_told_what_they_do_have(pc):
    pc.without("ollama")
    r = pc.run()
    assert "Ollama is not installed" in r.said and "You already have uv and Node" in r.said


def test_someone_with_ollama_is_told_there_is_nothing_to_install(pc):
    pc.mark("ollama_up")
    for said in (pc.run("--check").said, pc.run(say="n\n").said):
        assert "You already have Ollama, uv and Node" in said and "not installed" not in said and "ollama.com" not in said


def test_ollama_that_is_only_closed_is_not_called_missing(pc):
    r = pc.run("--check")
    assert "installed but not running" in r.said and "ollama.com" not in r.said


def test_all_missing_tools_are_named_at_once(pc):
    pc.without("ollama", "uv", "node")
    said = pc.run().said
    assert all(s in said for s in ("ollama.com", "astral.sh/uv", "nodejs.org"))


@pytest.mark.parametrize("version,fine", [("18.20.0", False), ("20.18.9", False), ("20.19.0", True), ("22.11.0", True), ("24.1.0", True)])
def test_node_must_be_new_enough(pc, version, fine):
    pc.mark("ollama_up"); (pc.t / "node_version").write_text(version)
    r = pc.run("--yes")
    assert (r.returncode == 0) == fine, r.said
    assert fine or "20.19" in r.said


def test_node_is_not_needed_once_the_page_is_built(pc):
    pc.mark("ollama_up"); pc.run("--yes"); pc.forget(); pc.without("node", "npm")
    assert pc.run().returncode == 0


def test_ollama_is_started_when_it_is_not_running(pc):
    r = pc.run("--yes")
    assert r.returncode == 0, r.said
    assert "ollama serve" in pc.log or "open -a Ollama" in pc.log


def test_too_little_room_is_said_before_downloading(pc):
    pc.mark("ollama_up"); (pc.t / "free_kb").write_text("3000000")
    r = pc.run("--yes")
    assert r.returncode != 0 and "GB" in r.said and "huggingface" not in pc.log and "pull" not in pc.log


def test_a_gencanvas_that_is_running_is_opened_not_started_twice(pc):
    pc.mark("ollama_up"); pc.mark("gencanvas_up")
    r = pc.run()
    assert r.returncode == 0 and "open http://localhost:8790" in pc.log and "gencanvas.api" not in pc.log


def test_another_program_on_the_port_is_explained(pc):
    pc.mark("ollama_up"); pc.mark("port_taken")
    r = pc.run("--yes")
    assert r.returncode != 0 and "GENCANVAS_PORT" in r.said and "huggingface" not in pc.log


def test_another_port_is_used_when_asked(pc):
    pc.mark("ollama_up")
    pc.run("--yes", GENCANVAS_PORT="8795")
    assert "open http://localhost:8795" in pc.log


def test_a_model_of_your_own_is_never_replaced_by_the_standard_one(pc):
    pc.mark("ollama_up")
    r = pc.run("--yes", GENCANVAS_MODEL="mine")
    assert r.returncode != 0 and "mine" in r.said and "huggingface" not in pc.log


def test_an_unknown_option_changes_nothing(pc):
    r = pc.run("--chekc")
    assert r.returncode != 0 and "--check" in r.said and not pc.log


def test_a_new_computer_gets_a_model_that_can_see_pictures(pc):
    pc.mark("ollama_up")
    r = pc.run("--yes")
    assert r.returncode == 0, r.said
    made = (pc.t / "modelfile").read_text()
    assert "FROM ./model.gguf.part" in made and "FROM ./mmproj.gguf.part" in made
    assert "gemma-4-E2B-it-mmproj.gguf" in pc.log and "1 GB" in r.said


def installed_without_vision(pc):
    pc.mark("ollama_up"); pc.run("--yes"); pc.forget()  # set up once, then the model is the old kind, without vision
    (pc.t / "vision").unlink(); (pc.t / "modelfile").unlink(); (pc.t / "blob").touch()
    (pc.t / "models").write_text("gemma4-e2b-base:latest x\nembeddinggemma:latest x\n")


def test_an_older_setup_gets_only_the_vision_file(pc):
    installed_without_vision(pc)
    r = pc.run(say="y\n")
    assert r.returncode == 0, r.said
    made = (pc.t / "modelfile").read_text()
    assert f"FROM {pc.t}/blob" in made and "mmproj" in made
    assert "gemma-4-E2B_q4_0-it.gguf" not in pc.log and "3.3 GB" not in r.said


def test_saying_no_to_the_vision_file_alone_still_starts(pc):
    installed_without_vision(pc)
    r = pc.run(say="n\n")
    assert r.returncode == 0, r.said
    assert "gencanvas.api" in pc.log and "huggingface" not in pc.log and "create" not in pc.log
