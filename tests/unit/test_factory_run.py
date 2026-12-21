from factory_poc.services import factory_run

INDEX_ECHO = (
    '{"role": "tool", "content": "Read the three pages: `cat /kit/companion/engineering.md '
    '/kit/knowledge/repo.md` and skills/patroni-ha-change/SKILL.md"}\n'
)
READ = (
    '{"name": "bash", "arguments": {"command": '
    '"cat /kit/INDEX.md; cat /kit/knowledge/config.md | head -30"}}\n'
)
SKILL = '{"name": "bash", "arguments": {"command": "cat /kit/skills/patroni-new-setting/SKILL.md"}}\n'


def test_only_pages_in_a_shell_command_count_as_opened(tmp_path):
    logs = tmp_path / "copilot-logs"
    logs.mkdir()
    # the index text echoed back in a request is not a read; a `command` argument is
    (logs / "process-1.log").write_text(INDEX_ECHO + READ)
    (logs / "process-2.log").write_text(SKILL + INDEX_ECHO)
    assert factory_run.kit_pages_opened(tmp_path) == [
        "knowledge/config.md",
        "skills/patroni-new-setting/SKILL.md",
    ]


def test_no_logs_means_nothing_opened(tmp_path):
    assert factory_run.kit_pages_opened(tmp_path) == []
