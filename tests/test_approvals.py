from kakao_channel.approvals import Approvals, Prompt


def test_oldest_first_and_removed_when_ended():
    approvals = Approvals()
    first, second = (Prompt("s", i, f"run {i}", True) for i in ("aa", "bb"))
    approvals.add("chat", first)
    approvals.add("chat", second)
    assert approvals.current("chat") is first and approvals.current("other") is None
    approvals.ended("s", "unrelated")
    approvals.ended("other session", "aa")
    approvals.ended("s", "")
    assert approvals.current("chat") is first
    approvals.ended("s", "aa")
    assert approvals.current("chat") is second
    approvals.remove("chat", second)
    assert approvals.current("chat") is None
