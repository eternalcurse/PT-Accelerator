"""Local browser-test app. No external requests, real configuration or system hosts."""

from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from app.main import create_app

folder = TemporaryDirectory(prefix="pta-ui-")
root = Path(folder.name)
app = create_app(folder=root, log_dir=root / "logs", hosts_path=root / "hosts")
(root / "hosts").write_bytes(b"127.0.0.1 localhost\n192.168.1.1 nas.example\n")
lifespan = app.router.lifespan_context


@asynccontextmanager
async def ui(application):
    async with lifespan(application):
        engine = application.state.engine
        engine.sources.fetch = lambda url: (
            b"140.82.115.4 github.com\n185.199.110.133 raw.githubusercontent.com\n"
            b"3.1.2.3 api.themoviedb.org\n3.1.2.4 image.tmdb.org\n"
        )
        engine.sources.probe = lambda name, ip: 11.2
        engine.speed.binary = "cfst"
        engine.speed.run = lambda family, config: {
            "ip": "104.16.210.29" if family == 4 else "2606:4700:4700::1111",
            "ms": 32.18,
            "time": __import__("time").time(),
        }
        engine.classify = lambda names, rules: {name: "cloudflare" for name in names}
        engine.client = lambda *args, **kwargs: ("5.2.1", {"test.example.org"})
        yield


app.router.lifespan_context = ui
