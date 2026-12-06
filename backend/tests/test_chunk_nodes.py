"""A file's node carries the id of its first chunk, and so does the section or function made from that chunk. The
lookup must pick the latter, whatever order the database returns them in: PostgreSQL promises none, and picking the
file made a result lose its links now and then."""

from itertools import permutations

from repolens.models import KGNode
from repolens.services.graph import chunk_nodes


def node(id_: str, type_: str, chunk_id: str, org: str = "o") -> KGNode:
    return KGNode(id=id_, org_id=org, repo_id="r", type=type_, name=id_, qualname=id_, path="p", chunk_id=chunk_id)


class Shuffled:
    """A database that returns the rows in the given order."""

    def __init__(self, rows):
        self.rows = rows

    def scalars(self, _query):
        return iter(self.rows)


def test_the_section_or_symbol_wins_over_its_file_in_every_order():
    rows = [node("a-doc", "doc", "c1"), node("b-section", "section", "c1")]
    rows += [node("c-file", "file", "c2"), node("d-function", "function", "c2"), node("e-file", "file", "c3")]
    for order in permutations(rows):
        picked = {chunk: n.id for chunk, n in chunk_nodes(Shuffled(list(order)), "o", ["c1", "c2", "c3"]).items()}
        assert picked == {"c1": "b-section", "c2": "d-function", "c3": "e-file"}  # a file only when it is all there is


def test_two_nodes_of_one_kind_are_always_resolved_the_same_way():
    rows = [node("n2", "class", "c1"), node("n1", "function", "c1")]
    for order in permutations(rows):
        assert chunk_nodes(Shuffled(list(order)), "o", ["c1"])["c1"].id == "n1"


def test_it_reads_only_the_asked_chunks_of_the_workspace(session):
    session.add_all([node("f", "doc", "c1"), node("s", "section", "c1"), node("x", "section", "c1", org="other")])
    session.add(node("y", "section", "c9"))
    session.commit()
    assert {c: n.id for c, n in chunk_nodes(session, "o", ["c1"]).items()} == {"c1": "s"}
    assert chunk_nodes(session, "o", []) == {}
