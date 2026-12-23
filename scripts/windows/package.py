"""Run with Python on Windows after staging the exported static assets in Git."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
URL = "https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip"
SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"


def install(stage):
    archive = stage.parent / "python.zip"
    urllib.request.urlretrieve(URL, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Unexpected embedded Python archive")
    with zipfile.ZipFile(archive) as z:
        z.extractall(stage / "runtime")
    subprocess.run([
        sys.executable, "-m", "pip", "install", "--python-version", "3.13",
        "--only-binary=:all:", "--no-compile", "--target", stage / "runtime/packages",
        "-r", HERE / "dependencies.txt",
    ], check=True)


def assemble(stage):
    (stage / "runtime/python313._pth").write_text(
        "python313.zip\n.\npackages\n../services/api\nimport site\n", encoding="ascii"
    )
    paths = subprocess.check_output(["git", "ls-files", "-z", "services/api/app"], cwd=ROOT)
    for rel in paths.decode().split("\0"):
        if rel and (ROOT / rel).is_file():
            target = stage / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, target)
    if not (stage / "services/api/app/static/index.html").exists():
        raise ValueError("Missing static build")
    for name in (".env.example", "LICENSE", "docs/third-party-notices.md"):
        shutil.copy(ROOT / name, stage)
    shutil.copy(HERE / "guide.txt", stage / "使用说明.txt")
    shutil.copy(ROOT / "site/sample.docx", stage / "示例课件-数据结构.docx")
    shutil.copy(HERE / "dependencies.txt", stage / "runtime")
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/codepage:65001", "/platform:x64", "/optimize+",
                    "/win32icon:" + str(HERE / "app.ico"),
                    "/out:" + str(stage / "启动期末练场.exe"), HERE / "Launcher.cs"], check=True)


def package(stage, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "x", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for file in sorted(stage.rglob("*")):
            rel = file.relative_to(stage)
            if not file.is_file() or rel.parts[:3] == ("runtime", "packages", "bin"):
                continue
            if rel.parts[0] == "data" or file.name == ".env" or "__pycache__" in rel.parts:
                raise ValueError("Unexpected local data")
            z.write(file, Path("TermPractice") / rel)
    print(hashlib.sha256(dest.read_bytes()).hexdigest(), dest)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp) / "TermPractice"
        install(build)
        assemble(build)
        package(build, ROOT / "dist/Term-Practice-Windows-x64.zip")
