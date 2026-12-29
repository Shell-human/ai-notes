import pathlib, subprocess, sys, tempfile, shutil, os
# Smoke tests run against a temp copy of the vault tools
def run(cmd, cwd): return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True)
src = pathlib.Path(__file__).resolve().parents[2]
tmp = pathlib.Path(tempfile.mkdtemp())
shutil.copytree(src, tmp, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", ".vault-index.json"))
r = run("python3 .vault-tools/vault.py validate", tmp); assert r.returncode == 0, r.stdout
(tmp/"10-笔记"/"坏链接.md").write_text("---\ntitle: 坏链接\ntags: [测试]\n---\n[[不存在的笔记]]\n")
r = run("python3 .vault-tools/vault.py validate", tmp); assert r.returncode == 1 and "broken link" in r.stdout, r.stdout
(tmp/"10-笔记"/"坏链接.md").unlink()
(tmp/"10-笔记"/"示例副本.md").write_text("---\ntitle: 总索引\ntags: []\n---\n dup\n")
r = run("python3 .vault-tools/vault.py validate", tmp); assert r.returncode == 1 and "duplicate" in r.stdout, r.stdout
r = run("python3 .vault-tools/vault.py manifest", tmp); assert (tmp/".vault-manifest.json").exists()
print("all tests passed")
