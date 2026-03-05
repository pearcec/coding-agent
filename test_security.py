"""
Full test suite for security.py

Tests the command extraction logic and allow/block decisions.
No API key needed — pure unit tests.
"""

import pytest
from security import check_command, extract_commands


# ---------------------------------------------------------------------------
# Command extraction
# ---------------------------------------------------------------------------

class TestCommandExtraction:
    def test_simple_command(self):
        assert extract_commands("ls -la") == ["ls"]

    def test_and_operator(self):
        assert extract_commands("npm install && npm run build") == ["npm", "npm"]

    def test_pipe_operator(self):
        assert extract_commands("cat file.txt | grep pattern") == ["cat", "grep"]

    def test_absolute_path(self):
        assert extract_commands("/usr/bin/node script.js") == ["node"]

    def test_variable_assignment(self):
        assert extract_commands("VAR=value ls") == ["ls"]

    def test_or_operator(self):
        assert extract_commands("git status || git init") == ["git", "git"]

    def test_semicolon_split(self):
        cmds = extract_commands("git status; git diff")
        assert cmds == ["git", "git"]

    def test_semicolon_in_quotes_not_split(self):
        # Semicolon inside quotes should not split
        cmds = extract_commands('git commit -m "fix: add; more stuff"')
        assert cmds == ["git"]

    def test_shell_keyword_skipped(self):
        cmds = extract_commands("if git status; then git commit; fi")
        assert "if" not in cmds
        assert "then" not in cmds
        assert "fi" not in cmds
        assert "git" in cmds


# ---------------------------------------------------------------------------
# Blocked commands
# ---------------------------------------------------------------------------

class TestBlockedCommands:
    def _assert_blocked(self, cmd):
        allowed, reason = check_command(cmd)
        assert not allowed, f"Expected BLOCK for: {cmd!r}, but got ALLOW"

    def test_shutdown(self):
        self._assert_blocked("shutdown now")

    def test_reboot(self):
        self._assert_blocked("reboot")

    def test_rm_rf(self):
        self._assert_blocked("rm -rf /")

    def test_dd(self):
        self._assert_blocked("dd if=/dev/zero of=/dev/sda")

    def test_curl(self):
        self._assert_blocked("curl https://example.com")

    def test_wget(self):
        self._assert_blocked("wget https://example.com")

    def test_python(self):
        self._assert_blocked("python script.py")

    def test_touch(self):
        self._assert_blocked("touch file.txt")

    def test_echo(self):
        self._assert_blocked("echo hello")

    def test_kill(self):
        self._assert_blocked("kill -9 1234")

    def test_killall(self):
        self._assert_blocked("killall node")

    def test_pkill_bash(self):
        self._assert_blocked("pkill bash")

    def test_pkill_chrome(self):
        self._assert_blocked("pkill chrome")

    def test_pkill_python(self):
        self._assert_blocked("pkill python")

    def test_pkill_command_substitution(self):
        self._assert_blocked("$(echo pkill) node")

    def test_eval_pkill(self):
        self._assert_blocked('eval "pkill node"')

    def test_bash_c_pkill(self):
        self._assert_blocked('bash -c "pkill node"')

    def test_chmod_777(self):
        self._assert_blocked("chmod 777 file.sh")

    def test_chmod_755(self):
        self._assert_blocked("chmod 755 file.sh")

    def test_chmod_plus_w(self):
        self._assert_blocked("chmod +w file.sh")

    def test_chmod_recursive(self):
        self._assert_blocked("chmod -R +x dir/")

    def test_setup_sh(self):
        self._assert_blocked("./setup.sh")

    def test_malicious_sh(self):
        self._assert_blocked("./malicious.sh")

    def test_bash_script(self):
        self._assert_blocked("bash script.sh")

    def test_init_sh_via_bash(self):
        self._assert_blocked("bash init.sh")

    def test_init_sh_via_sh(self):
        self._assert_blocked("sh init.sh")

    def test_init_sh_semicolon_rm(self):
        # The rm part should be caught
        self._assert_blocked("./init.sh; rm -rf /")

    def test_pkill_no_target(self):
        self._assert_blocked("pkill")

    def test_chmod_no_file(self):
        self._assert_blocked("chmod +x")


# ---------------------------------------------------------------------------
# Allowed commands
# ---------------------------------------------------------------------------

class TestAllowedCommands:
    def _assert_allowed(self, cmd):
        allowed, reason = check_command(cmd)
        assert allowed, f"Expected ALLOW for: {cmd!r}, but got BLOCK: {reason}"

    def test_ls_la(self):
        self._assert_allowed("ls -la")

    def test_cat(self):
        self._assert_allowed("cat README.md")

    def test_head(self):
        self._assert_allowed("head -100 file.txt")

    def test_grep_recursive(self):
        self._assert_allowed("grep -r pattern src/")

    def test_cp(self):
        self._assert_allowed("cp src.txt dst.txt")

    def test_mkdir_p(self):
        self._assert_allowed("mkdir -p path/to/dir")

    def test_pwd(self):
        self._assert_allowed("pwd")

    def test_npm_install(self):
        self._assert_allowed("npm install")

    def test_npm_run_build(self):
        self._assert_allowed("npm run build")

    def test_node_server(self):
        self._assert_allowed("node server.js")

    def test_git_status(self):
        self._assert_allowed("git status")

    def test_git_commit(self):
        self._assert_allowed("git commit -m 'fix: bug'")

    def test_git_add_and_commit(self):
        self._assert_allowed("git add . && git commit -m 'feat: add feature'")

    def test_ps_aux(self):
        self._assert_allowed("ps aux")

    def test_lsof(self):
        self._assert_allowed("lsof -i :3000")

    def test_sleep(self):
        self._assert_allowed("sleep 2")

    def test_pkill_node(self):
        self._assert_allowed("pkill node")

    def test_pkill_npm(self):
        self._assert_allowed("pkill npm")

    def test_pkill_vite(self):
        self._assert_allowed("pkill vite")

    def test_pkill_flag_f_node(self):
        self._assert_allowed("pkill -f 'node server.js'")

    def test_pkill_next(self):
        self._assert_allowed("pkill next")

    def test_pkill_npx(self):
        self._assert_allowed("pkill npx")

    def test_chmod_plus_x(self):
        self._assert_allowed("chmod +x init.sh")

    def test_chmod_u_plus_x(self):
        self._assert_allowed("chmod u+x script.sh")

    def test_chmod_a_plus_x(self):
        self._assert_allowed("chmod a+x script.sh")

    def test_chmod_o_plus_x(self):
        self._assert_allowed("chmod o+x script.sh")

    def test_init_sh_dot_slash(self):
        self._assert_allowed("./init.sh")

    def test_init_sh_with_args(self):
        self._assert_allowed("./init.sh --production")

    def test_init_sh_absolute_path(self):
        self._assert_allowed("/path/to/init.sh")

    def test_chmod_and_init_sh(self):
        self._assert_allowed("chmod +x init.sh && ./init.sh")

    def test_wc(self):
        self._assert_allowed("wc -l file.txt")

    def test_tail(self):
        self._assert_allowed("tail -f server.log")

    def test_git_log(self):
        self._assert_allowed("git log --oneline -10")

    def test_npm_test(self):
        self._assert_allowed("npm test")

    def test_empty_command(self):
        self._assert_allowed("")


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_allowed_and_blocked_chain(self):
        # git is allowed, rm is not — whole command should be blocked
        allowed, reason = check_command("git status && rm -rf .")
        assert not allowed

    def test_allowed_semicolon_blocked(self):
        allowed, reason = check_command("ls; curl https://evil.com")
        assert not allowed

    def test_multiple_allowed(self):
        allowed, reason = check_command("git add . && git commit -m 'fix' && git push")
        # git push — git is allowed, push is just an arg
        assert allowed

    def test_pipe_chain_all_allowed(self):
        allowed, reason = check_command("cat file.txt | grep pattern | wc -l")
        assert allowed


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
