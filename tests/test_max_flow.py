import pytest
from src.workflow_optimizer.algorithms.max_flow import FlowGraph 

def test_single_edge() -> None:
    graph = FlowGraph.build_from_edges(
        2,
        [(0, 1, 10)]
    )

    assert graph.max_flow(0, 1).value == 10


def test_parallel_edges() -> None:
    graph = FlowGraph.build_from_edges(
        2,
        [
            (0, 1, 3),
            (0, 1, 4),
        ]
    )

    assert graph.max_flow(0, 1).value == 7


def test_reusable_graph() -> None:
    graph = FlowGraph.build_from_edges(
        3,
        [
            (0, 1, 10),
            (1, 2, 7),
        ]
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
