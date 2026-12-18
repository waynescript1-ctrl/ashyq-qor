import socket

from tools import demo


def test_busy_port_is_reported_before_the_database_is_wiped(capsys, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        db = tmp_path / "d.sqlite"
        db.write_text("keep")
        assert demo.main(["--port", str(port), "--db", str(db)]) == 2
    assert db.read_text() == "keep"
    assert f"--port {port + 1}" in capsys.readouterr().out
