import pytest

from workforce_optimizer.algorithms.max_flow import FlowGraph


def test_single_edge() -> None:
    graph = FlowGraph.build_from_edges(2, [(0, 1, 10)])

    assert graph.max_flow(0, 1).value == 10


def test_parallel_edges() -> None:
    graph = FlowGraph.build_from_edges(
        2,
        [
            (0, 1, 3),
            (0, 1, 4),
        ],
    )

    assert graph.max_flow(0, 1).edge_flows == (3, 4)


def test_reusable_graph() -> None:
    graph = FlowGraph.build_from_edges(
        3,
        [
            (0, 1, 10),
            (1, 2, 7),
        ],
    )

    assert graph.max_flow(0, 2).value == 7
    assert graph.max_flow(0, 2).value == 7


def test_edge_flows() -> None:
    graph = FlowGraph(3)

    edge_a = graph.add_edge(0, 1, 10)
    edge_b = graph.add_edge(1, 2, 7)

    result = graph.max_flow(0, 2)

    assert result.value == 7
    assert result.edge_flows[edge_a] == 7
    assert result.edge_flows[edge_b] == 7

    # Reusable graph
    assert graph.max_flow(0, 2) == result


def test_disconnected_and_zero_capacity() -> None:
    graph = FlowGraph.build_from_edges(4, [(0, 1, 2), (1, 2, 0), (2, 3, 4)])
    result = graph.max_flow(0, 3)
    assert result.value == 0
    assert result.edge_flows == (0, 0, 0)


def test_augmenting_path_reroutes_earlier_flow() -> None:
    # BFS initially sends 0 -> 1 -> 3 -> 5, then has to go back from 3 to 1.
    graph = FlowGraph.build_from_edges(
        6, [(0, 1, 1), (0, 2, 1), (1, 3, 1), (1, 4, 1), (2, 3, 1), (3, 5, 1), (4, 5, 1)]
    )
    result = graph.max_flow(0, 5)
    assert result.value == 2
    assert result.edge_flows == (1, 1, 0, 1, 1, 1, 1)


def test_antiparallel_original_edges_remain_distinct() -> None:
    graph = FlowGraph.build_from_edges(3, [(0, 1, 2), (1, 0, 3), (1, 2, 4)])
    assert graph.max_flow(0, 2).edge_flows == (2, 0, 2)
    assert graph.max_flow(1, 0).edge_flows == (0, 3, 0)


@pytest.mark.parametrize(("source", "target"), [(-1, 1), (4, 1), (0, 4), (0, 0), (True, 1)])
def test_invalid_edge_vertices(source: int, target: int) -> None:
    graph = FlowGraph(2)
    with pytest.raises(ValueError):
        graph.add_edge(source, target, 1)
    with pytest.raises(ValueError):
        graph.max_flow(source, target)


@pytest.mark.parametrize("capacity", [-1, True])
def test_invalid_capacity(capacity: int) -> None:
    with pytest.raises(ValueError, match="Capacity"):
        FlowGraph(2).add_edge(0, 1, capacity)
