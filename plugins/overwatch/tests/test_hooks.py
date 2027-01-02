"""The hooks: python3 -m unittest discover -s tests -p 'test_*.py' (from the plugin folder)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "overwatch_hook.py")


class Hooks(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.config = os.path.join(self.dir.name, "config")
        self.set("")

    def set(self, text):
        with open(self.config, "w") as f:
            f.write(text)

    def run_hook(self, what, data):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OW_")}
        env.update(OW_CONFIG=self.config, CLAUDE_PLUGIN_DATA=os.path.join(self.dir.name, "data"))
        p = subprocess.run([sys.executable, "-I", HOOK, what], input=data if isinstance(data, str) else json.dumps(data), capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["hookSpecificOutput"] if p.stdout.strip() else {}

    def denied(self, command, cwd=None):
        return self.run_hook("bash", {"tool_input": {"command": command}, "cwd": cwd or self.dir.name}).get("permissionDecision") == "deny"

    def edit(self, path, session="s1", **more):
        return self.run_hook("edit", {"session_id": session, "tool_input": {"file_path": path}, **more}).get("additionalContext", "")

    def test_rewriting_or_deleting_a_remote_branch_is_stopped(self):
        for c in ("git push --force", "git push -f origin feat/a", "git push -uf origin a", "git push --force-with-lease=a origin a",
                  "git push origin +feat/a", "git push --mirror", "cd /tmp && git push --force", "git -C x -c a=b push --force", "FOO=1 git push -f",
                  "git push origin :old", "git push origin --delete old", "git push -d origin old", "git commit -m x; git push \\\n --force", "(git push -f)",
                  "if true; then git push --force; fi", "/usr/bin/git push --force", "bash -c 'git push --force origin x'", "zsh -lc \"cd a && git push -f\"",
                  "timeout 5 git push -f origin x", "heavy git push -f", "nice -n 10 git push --mirror", "sudo -n bash -c 'git push origin :x'"):
            self.assertTrue(self.denied(c), c)

    def test_normal_work_goes_on(self):
        for c in ("git push", "git push -u origin feat/a", "git push origin HEAD:refs/heads/feat/a", "git push --tags", "git push --follow-tags",
                  "git commit -m 'never git push --force'", "git log -f", "grep -rn 'git push --force' docs", "echo \"git push -f\"", "git fetch --force",
                  "rm -f x", "git push origin fix/f", "git stash push -m force", "git push origin main"):
            self.assertFalse(self.denied(c), c)

    def test_comments_and_heredocs_neither_hide_nor_fake_a_push(self):
        for c in ("# don't lose work\ngit push --force", "git status # it's fine\ngit push -f origin x",
                  "cat > a.md <<'EOF'\ndon't\nEOF\ngit push --force", "cat <<-EOF\n\tdon't\n\tEOF\ngit push -f",
                  "bash <<'EOF'\ngit push --force\nEOF", "cat <<'EOF' | sh\ngit push -f\nEOF", "ssh host <<EOF\ngit push -f\nEOF",
                  "cat <<EOF\n$(git push -f)\nEOF", "echo \"a <<EOF\"\ngit push --force", "echo $((1<<2))\ngit push --force",
                  "cat <<< x\ngit push -f", "git commit -m \"$(cat <<'EOF'\nit's \"done\nEOF\n)\" && git push -f",
                  "echo $'it\\'s'\ngit push -f", "echo it's\ngit push -f", "cat <<'A' <<'B'\nx\nA\ny'\nB\ngit push -f",
                  "bash -c '\n# publish\ngit push --force origin x'", "cat > a.md <<EOF\nrun \\`git status\\`\nEOF\ngit push --force origin x",
                  "cat > x.sh <<'EOF'\ngit push --force\nEOF\nbash x.sh", "cat > x.sh <<'EOF'\ngit push --force\nEOF\nchmod +x x.sh && ./x.sh",
                  "if git push --force origin x; then echo; fi", "echo a\\ #b; git push --force", "echo $(date)#b; git push --force", "echo $((1))#b; git push --force", "cat <(ls)#b; git push --force",
                  "ls \\\n# don't\ngit push --force", "echo a\\\n#b; git push --force",
                  "echo a\\\n\\\n#b; git push --force", "echo a\\ \\\n#b; git push --force", "echo $(date)\\\n#b; git push --force",
                  "echo $(((1)))#b; git push --force", "echo $((1+(2)))#b; git push --force", "cat <((ls))#b; git push --force", "cat =(ls)#b; git push --force",
                  "cat >> x.sh <<'EOF'\ngit push --force\nEOF\nbash x.sh", "cat >>x.sh <<'EOF'\ngit push --force\nEOF\nbash x.sh",
                  "echo>a&&cat>x.sh <<'EOF'\ngit push --force\nEOF\nbash x.sh", "tee a.sh x.sh <<'EOF'\ngit push --force\nEOF\nbash x.sh",
                  "tee \"a.sh\" \"$S/x.sh\" >/dev/null <<'EOF'\ngit push --force\nEOF\nbash \"$S/x.sh\"",
                  "tee x.sh <<'EOF'\ngit push --force\nEOF\nbash x.sh", "cat <<'EOF' | tee -a /tmp/x.sh >/dev/null\ngit push --force\nEOF\nsh /tmp/x.sh",
                  "cat > /tmp/x.sh <<'EOF'\ngit push --force\nEOF\ncd /tmp && bash x.sh", "cat > x.sh <<'EOF'\ngit push -f\nEOF\nbash < x.sh",
                  "cat > \"$S/x.sh\" <<'EOF'\ngit push -f\nEOF\nbash \"$S/x.sh\"", "while ! git push -f origin x; do sleep 1; done", "out=\"$(git push --force origin x 2>&1)\"",
                  "git branch | xargs -I {} git push origin --delete {}", "bash -c \"$(cat <<'EOF'\ngit push -f\nEOF\n)\""):
            self.assertTrue(self.denied(c), c)
        for c in ("cat > a.md <<'EOF'\nnever\ngit push --force origin x\nEOF", "git commit -F - <<'EOF'\nfix\n\ngit push -f is refused\ngit push -f\nEOF",
                  "git commit -m \"$(cat <<'EOF'\nit's done\n\ngit push --force\nEOF\n)\" && git push", "ls # git push --force",
                  "cat > a.md <<'EOF'\necho aGk= | base64 -d | sh\nEOF",
                  "cat > a.md <<EOF\nNever run \\`git push --force\\` or \\$(git push -f) here\nEOF", "git commit -m 'one\n\ngit push --force\n'",
                  "gh pr create --title \"Fix bash script\" --body-file - <<'EOF'\ngit push --force\nEOF", "cat > bin/sh <<'EOF'\ngit push -f\nEOF",
                  "cat > a.md <<'EOF'\ngit push -f\nEOF\ncat a.md; git add . a.txt"):
            self.assertFalse(self.denied(c), c)

    def test_protected_branches_when_the_owner_asks_for_it(self):
        self.set("OW_PROTECTED_BRANCHES=main,master\nOW_MAIN_OK=notes\n")
        for name in ("shop-api", "notes"):
            d = os.path.join(self.dir.name, name)
            subprocess.run(["git", "init", "-q", "-b", "main", d], check=True)
        shop, notes = os.path.join(self.dir.name, "shop-api"), os.path.join(self.dir.name, "notes")
        for c in ("git push origin main", "git push", "git push origin HEAD", "git push origin feat/a:main", "git push origin HEAD:refs/heads/main"):
            self.assertTrue(self.denied(c, shop), c)
        self.assertTrue(self.denied("cd shop-api && git push"))
        self.assertTrue(self.denied("git -C shop-api push origin main"))
        self.assertFalse(self.denied("git push origin feat/a", shop))
        self.assertFalse(self.denied("git push --tags", shop))
        self.assertFalse(self.denied("git push origin main", notes))
        subprocess.run(["git", "-C", shop, "checkout", "-q", "-b", "feat/a"], check=True)
        self.assertFalse(self.denied("git push", shop))

    def test_a_token_in_a_command_is_stopped(self):
        token = "ghp_" + "a1B2" * 9
        self.assertTrue(self.denied("curl -H 'Authorization: Bearer " + token + "' https://example.com"))
        for token in ("sk_" + "live_" + "a1B2" * 6, "rk_" + "live_" + "a1B2" * 6, "whsec_" + "a1B2" * 8, "sb_" + "secret_" + "a1B2" * 6, "sbp_" + "a1b2" * 10, "ASIA" + "A1B2" * 4):
            self.assertTrue(self.denied("export KEY=" + token), token[:8])
        for c in ("grep -rn sk_live_ src", "echo sk_live_your_key_here", "echo sb_secret_your_service_role_key_here", "echo sb_secret_xxxxxxxxxxxxxxxxxxxx", "echo sk_live_xxxxxxxxxxxxxxxxxxxx", "echo whsec_xxxxxxxxxxxxxxxxxxxxxxxxxxxx", "stripe listen --api-key \"$KEY\""):
            self.assertFalse(self.denied(c), c)
        self.assertFalse(self.denied("curl -H @header.txt https://example.com"))
        self.assertFalse(self.denied("grep -rn ghp_ src"))

    def test_decode_and_run_is_stopped(self):
        for c in ("echo aGk= | base64 -d | sh", "base64 --decode x | sudo bash", "eval \"$(echo aGk= | base64 -D)\"", "echo x | base64 -d | python3", "bash <(echo x | base64 -d)",
                  "echo x | base64 -d | python3 -", "echo x | base64 -d | python3 - a", "echo x | base64 -d | python3 -u 2>/dev/null", "echo x | base64 -d | node && ls",
                  "echo x | base64 -d | python3 -c 'import sys; exec(sys.stdin.read())'", "echo x | base64 -d | perl", "echo x | base64 -d | python3 -c \"\nimport sys\nexec(sys.stdin.read())\"",
                  "echo x | base64 -d | python3 -X utf8 -",
                  "echo x | base64 -d | python3 -c 'import subprocess, sys; subprocess.run(sys.stdin.read(), shell=True)'",
                  "echo x | base64 -d | python3 -c 'import os, sys; os.execvp(\"sh\", [\"sh\", \"-c\", sys.stdin.read()])'",
                  "echo x | base64 -d | node -e 'require(\"child_process\").execSync(require(\"fs\").readFileSync(0))'",
                  "echo x | base64 -d | perl -e '$c = <STDIN>; print `$c`'", "echo x | base64 -d | ruby -e 'puts %x(#{STDIN.read})'",
                  "echo x | base64 -d | ruby -e \"puts %x(#{STDIN.read})\"", "echo x | base64 -d | perl -e \"\\$c = <STDIN>; print \\`\\$c\\`\"",
                  "echo x | base64 -d | perl -F ',' -e 'print qx($_)'", "echo x | base64 -d | node --input-type=module", "bash -c \"echo x | base64 -d | python3\"", "echo x | base64 -d | python3 /dev/stdin"):
            self.assertTrue(self.denied(c), c)
        for c in ("base64 -d secret.b64 > secret", "echo hi | sh", "echo x | base64 | tee y", "echo x | base64 -d | python3 -m json.tool",
                  "echo x | base64 -d | python3 -I -c 'import json, sys; print(json.load(sys.stdin))'", "echo x | base64 -d | node -e '1'", "echo x | base64 -d | jq .",
                  "echo x | base64 -d | python3 show.py", "echo x | base64 -d | python3 \"$S/show.py\"", "echo x | base64 -d | node './a.js'",
                  "echo x | base64 -d | python3 -m json.tool && kubectl exec pod -- ls", "echo x | base64 -d | python3 -m json.tool; docker exec a ls",
                  "echo x | base64 -d | python3 -c 'import re, sys; print(re.compile(\"a\").findall(sys.stdin.read()))'"):
            self.assertFalse(self.denied(c), c)

    def test_the_short_list_comes_once_per_kind_and_session(self):
        cases = {"/w/src/App.tsx": "overwatch:ui", "/w/internal/job.go": "overwatch:backend", "/w/deploy/app.yaml": "overwatch:platform",
                 "/w/website/index.html": "overwatch:landing", "/w/.github/workflows/ci.yml": "overwatch:platform", "/w/server/index.ts": "overwatch:backend"}
        for i, (path, skill) in enumerate(cases.items()):
            text = self.edit(path, "k{}".format(i))
            self.assertIn(skill, text, path)
            self.assertIn("\n- ", text, path)
        screen = self.edit("/w/a.tsx", "s")
        self.assertIn("overwatch:ux", screen)
        self.assertIn("overwatch:ui", screen)
        self.assertEqual(self.edit("/w/b.tsx", "s"), "")
        self.assertTrue(self.edit("/w/b.go", "s"))
        self.assertTrue(self.edit("/w/b.tsx", "s", agent_id="a1"))
        for path in ("/w/README.md", "/w/package.json", "/w/src/util.ts", ""):
            self.assertEqual(self.edit(path, "other"), "", path)
        self.set("OW_FILE_RULES=0\n")
        self.assertEqual(self.edit("/w/c.tsx", "new"), "")

    def test_the_rules_reach_sessions_and_agents(self):
        self.assertIn("overwatch:ship", self.run_hook("session", {})["additionalContext"])
        with open(os.path.join(self.dir.name, "session.md"), "w") as f:
            f.write("Answer in Dutch.")
        self.assertTrue(self.run_hook("session", {})["additionalContext"].endswith("Answer in Dutch."))
        self.assertIn("1.", self.run_hook("agent", {})["additionalContext"])
        self.set("OW_SESSION_RULES=0\n")
        self.assertEqual(self.run_hook("session", {}), {})
        self.assertEqual(self.run_hook("agent", {}), {})

    def test_a_broken_input_never_stops_the_work(self):
        for what in ("session", "agent", "edit", "bash", "nonsense"):
            self.run_hook(what, "not json")
        self.assertFalse(self.denied("git push 'unclosed"))


if __name__ == "__main__":
    unittest.main()
