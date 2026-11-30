"""
Framework for max-flow problems.
"""

from collections import deque
from dataclasses import dataclass
from time import monotonic


@dataclass(frozen=True, slots=True)
class FlowEdge:
    """
    Represents an immutable edge on a flow graph.

    Attributes:
        target: id of the target vertex
        capacity: capacity of this edge
        backward_index: index to find the corresponding backward residual edge of this edge
        in the adjacency list of the target vertex. The backward residual edge can always be
        accessed at graph[target][edge.backward_index].
    """

    target: int
    capacity: int
    backward_index: int


@dataclass(slots=True)
class ResidualEdge:
    """
    Represents a mutable residual edge on a residual flow.

    Attributes:
        target: id of the target vertex
        capacity: capacity / weight of this edge
        backward_index: index to find the corresponding backward residual edge of this edge
        in the adjacency list of the target vertex. The backward residual edge can always be
        accessed at graph[target][edge.backward_index].
    """

    target: int
    capacity: int
    backward_index: int


@dataclass(frozen=True, slots=True)
class FlowResult:
    """
    Tracks the outcome and total flow allocation of a max flow solution.

    Attributes:
        value: the final max flow value
        edge_flows: a tuple of flows on each edge. For edge i, edge_flows[i] contains its final flow value
    """

    value: int
    edge_flows: tuple[int, ...]


class FlowGraph:
    """
    Represents a graph G = (V, E, w) satisfying the flow properties as an adjacency list.
    """

    # Private attributes:
    # _graph: the adjacency list representing this graph and their initially 0-capacity reverse edges
    # _vertex_count: the quantity of vertexes
    # _forward_edges: the list of all original forward edges on this graph

    _graph: list[list[FlowEdge]]
    _vertex_count: int
    _forward_edges: list[tuple[int, int]]

    def __init__(self, vertex_count: int) -> None:
        if type(vertex_count) is not int or vertex_count < 0:
            raise ValueError("FlowGraph: Vertex count must be a nonnegative integer.")
        self._vertex_count = vertex_count

        self._graph = [[] for _ in range(vertex_count)]

        self._forward_edges = []

    def add_edge(self, source: int, target: int, capacity: int) -> int:
        """Add an edge to this graph between vertices source and target and return
        its index in the list of original forward edges."""
        if not self._valid_vertex(source) or not self._valid_vertex(target):
            raise ValueError("FlowGraph: Invalid vertex ID.")

        if source == target:
            raise ValueError("FlowGraph: Self-loops are not supported.")

        if type(capacity) is not int or capacity < 0:
            raise ValueError("FlowGraph: Capacity must be a nonnegative integer.")
        forward_index = len(self._graph[source])

        forward = FlowEdge(
            target=target, capacity=capacity, backward_index=len(self._graph[target])
        )
        back = FlowEdge(target=source, capacity=0, backward_index=forward_index)

        self._graph[source].append(forward)
        self._graph[target].append(back)

        # Keep track of this edge in the list of original forward edges.
        edge_id = len(self._forward_edges)
        self._forward_edges.append((source, forward_index))

        return edge_id

    @classmethod
    def build_from_edges(cls, vertex_count: int, edges: list[tuple[int, int, int]]) -> "FlowGraph":
        """Create a FlowGraph by explicitly specifying a list of edges in the form
        [source_vertex_id, target_vertex_id, capacity].
        """
        intended_flowgraph = cls(vertex_count)
        for source, target, capacity in edges:
            intended_flowgraph.add_edge(source, target, capacity)

        return intended_flowgraph

    def _valid_vertex(self, vertex: int) -> bool:
        return type(vertex) is int and 0 <= vertex < self._vertex_count

    def _bfs(
        self, graph: list[list[ResidualEdge]], source: int, sink: int, deadline: float | None
    ) -> list[tuple[int, int]] | None:
        """Find a shortest augmenting path on the residual graph and return a list of
        [vertex, edge_index] pairs, or None if no path exists."""
        queue = deque([source])

        parent: list[tuple[int, int] | None] = [None] * len(graph)

        visited = {source}

        while queue:
            if deadline is not None and monotonic() >= deadline:
                raise TimeoutError("Maximum-flow time limit reached")
            u = queue.popleft()

            for i, edge in enumerate(graph[u]):
                v = edge.target

                if v in visited or edge.capacity <= 0:
                    continue

                visited.add(v)
                parent[v] = (u, i)

                if v == sink:
                    path = []
                    current = sink

                    while current != source:
                        predecessor = parent[current]
                        assert predecessor is not None

                        prev, edge_index = predecessor
                        path.append((prev, edge_index))
                        current = prev

                    path.reverse()
                    return path

                queue.append(v)

        return None

    def max_flow(self, source: int, sink: int, *, deadline: float | None = None) -> FlowResult:
        """Return the max-flow value |f| and the edge flows of this flow graph using Edmonds-Karp."""
        if source == sink:
            raise ValueError("FlowGraph: Source and sink must be different vertices.")
        if not self._valid_vertex(source) or not self._valid_vertex(sink):
            raise ValueError("FlowGraph: Invalid source or sink.")

        # Create the residual graph.
        residual = [
            [ResidualEdge(edge.target, edge.capacity, edge.backward_index) for edge in neighbors]
            for neighbors in self._graph
        ]

        flow_value = 0

        while True:
            augmenting_path = self._bfs(residual, source, sink, deadline)
            if augmenting_path is None:
                break

            bottleneck = min(
                residual[vertex][edge_index].capacity for vertex, edge_index in augmenting_path
            )

            for vertex, edge_index in augmenting_path:
                edge = residual[vertex][edge_index]
                edge.capacity -= bottleneck
                backward_edge = residual[edge.target][edge.backward_index]
                backward_edge.capacity += bottleneck

            flow_value += bottleneck

        edge_flows = tuple(
            self._graph[u][i].capacity - residual[u][i].capacity for u, i in self._forward_edges
        )

        return FlowResult(value=flow_value, edge_flows=edge_flows)
