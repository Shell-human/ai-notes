import pathlib, subprocess, sys, tempfile, shutil, os
# Smoke tests run against a temp copy of the vault tools
def run(cmd, cwd): return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True)
src = pathlib.Path(__file__).resolve().parents[2]
tmp = pathlib.Path(tempfile.mkdtemp())
shutil.copytree(src, tmp, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", ".vault-index.json"))
r = run("python3 .vault-tools/vault.py validate", tmp); assert r.returncode == 0, r.stdout
(tmp/"10-notes"/"broken-link.md").write_text("---\ntitle: broken-link\ntags: [test]\n---\n[[missing-note]]\n")
r = run("python3 .vault-tools/vault.py validate", tmp); assert r.returncode == 1 and "broken link" in r.stdout, r.stdout
(tmp/"10-notes"/"broken-link.md").unlink()
(tmp/"10-notes"/"example-copy.md").write_text("---\ntitle: Index\ntags: []\n---\n dup\n")
r = run("python3 .vault-tools/vault.py validate", tmp); assert r.returncode == 1 and "duplicate" in r.stdout, r.stdout
r = run("python3 .vault-tools/vault.py manifest", tmp); assert (tmp/".vault-manifest.json").exists()
print("all tests passed")
