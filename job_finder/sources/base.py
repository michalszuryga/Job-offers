from abc import ABC, abstractmethod
from ..models import Job


class JobSource(ABC):
    name = "unknown"
    # True for sources that have shown rate-limiting/blocking under sustained
    # or repeated use (Pracuj.pl, No Fluff Jobs, CzyJestEldorado) — lets a
    # caller offer a "skip sensitive sources" fetch that avoids poking a site
    # that's already blocking this IP, or just wants a faster, lighter run.
    sensitive = False
    # "fast": light JSON/listing requests, safe to run every 30 minutes on workdays.
    # "full": only in the 11:00 / 18:00 runs (heavy scrapers, Cloudflare-protected boards).
    tier = "full"

    def ready(self):
        """False until what the source needs, such as an API key, is set up. It is then left out of the
        fetch, instead of being reported as broken in every e-mail."""
        return True

    @abstractmethod
    def fetch(self, known_urls: set | None = None) -> list[Job]:
        """known_urls: canonical URLs already stored, so a source can skip
        re-fetching detail pages for offers it has already parsed before."""
        raise NotImplementedError
