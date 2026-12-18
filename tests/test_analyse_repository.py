from github_repo_analyser.application.analyse_repository import AnalyseRepository
from github_repo_analyser.domain.models import RepoRef
from tests.conftest import NOW


class FakeGateway:
    def __init__(self, snapshot):
        self._snapshot = snapshot
        self.requested = []

    def fetch_snapshot(self, ref):
        self.requested.append(ref)
        return self._snapshot


def test_run_collects_findings_from_all_analysers(snapshot):
    gateway = FakeGateway(snapshot)
    report = AnalyseRepository(gateway, clock=lambda: NOW).run(snapshot.ref)

    assert gateway.requested == [RepoRef("octocat", "Hello-World")]
    assert report.ref == snapshot.ref
    grouped = report.by_analyser()
    assert set(grouped) == {"popularity", "freshness", "languages"}


def test_run_uses_only_the_analysers_given(snapshot):
    class Constant:
        name = "constant"

        def analyse(self, snapshot, now):
            from github_repo_analyser.domain.models import Finding

            return [Finding("constant", "answer", 42)]

    report = AnalyseRepository(FakeGateway(snapshot), analysers=[Constant()]).run(snapshot.ref)
    assert [(f.analyser, f.metric, f.value) for f in report.findings] == [
        ("constant", "answer", 42)
    ]
