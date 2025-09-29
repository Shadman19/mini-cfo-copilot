def test_ping():
    import agent.tools as t
    assert t.ping()=='ok'
