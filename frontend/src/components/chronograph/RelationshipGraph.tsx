"use client";

import React, { useEffect, useRef } from "react";
import * as d3 from "d3";

interface Entity {
  id: string;
  entity_id: string;
  name: string;
  symbol: string;
  symbol_color: string;
}

interface Relationship {
  id: string;
  entity_a_id: string;
  entity_b_id: string;
  relationship_symbol: string;
  relationship_color: string;
  relationship_type: string;
  current_valence: number;
  current_intensity: number;
}

interface Node extends d3.SimulationNodeDatum {
  id: string;
  name: string;
  symbol: string;
  color: string;
}

interface Link extends d3.SimulationLinkDatum<Node> {
  id: string;
  symbol: string;
  color: string;
  valence: number;
  intensity: number;
  type: string;
}

interface RelationshipGraphProps {
  entities: Entity[];
  relationships: Relationship[];
  width?: number;
  height?: number;
  onEntityClick?: (entity: Entity) => void;
  onRelationshipClick?: (relationship: Relationship) => void;
}

export function RelationshipGraph({
  entities,
  relationships,
  width = 600,
  height = 400,
  onEntityClick,
  onRelationshipClick,
}: RelationshipGraphProps) {
  const svgRef = useRef<SVGSVGElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!svgRef.current || entities.length === 0) return;

    const svg = d3.select(svgRef.current);
    svg.selectAll("*").remove();

    // Create nodes from entities
    const nodes: Node[] = entities.map((e) => ({
      id: e.entity_id,
      name: e.name,
      symbol: e.symbol,
      color: e.symbol_color,
    }));

    // Create links from relationships
    const links: Link[] = relationships
      .filter(
        (r) =>
          nodes.some((n) => n.id === r.entity_a_id) &&
          nodes.some((n) => n.id === r.entity_b_id)
      )
      .map((r) => ({
        id: r.id,
        source: r.entity_a_id,
        target: r.entity_b_id,
        symbol: r.relationship_symbol,
        color: r.relationship_color,
        valence: r.current_valence,
        intensity: r.current_intensity,
        type: r.relationship_type,
      }));

    // Create force simulation
    const simulation = d3
      .forceSimulation<Node>(nodes)
      .force(
        "link",
        d3
          .forceLink<Node, Link>(links)
          .id((d) => d.id)
          .distance(120)
      )
      .force("charge", d3.forceManyBody().strength(-300))
      .force("center", d3.forceCenter(width / 2, height / 2))
      .force("collision", d3.forceCollide().radius(40));

    // Create arrow markers
    const defs = svg.append("defs");

    // Create markers for different relationship types
    ["positive", "negative", "neutral"].forEach((type) => {
      defs
        .append("marker")
        .attr("id", `arrow-${type}`)
        .attr("viewBox", "0 -5 10 10")
        .attr("refX", 25)
        .attr("refY", 0)
        .attr("markerWidth", 6)
        .attr("markerHeight", 6)
        .attr("orient", "auto")
        .append("path")
        .attr("d", "M0,-5L10,0L0,5")
        .attr(
          "fill",
          type === "positive" ? "#4ade80" : type === "negative" ? "#f87171" : "#9ca3af"
        );
    });

    // Create main group
    const g = svg.append("g");

    // Add zoom behavior
    const zoom = d3
      .zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.5, 3])
      .on("zoom", (event) => {
        g.attr("transform", event.transform);
      });

    svg.call(zoom);

    // Draw links
    const link = g
      .append("g")
      .selectAll("line")
      .data(links)
      .enter()
      .append("line")
      .attr("stroke", (d) => d.color)
      .attr("stroke-width", (d) => 1 + d.intensity * 3)
      .attr("stroke-opacity", 0.6)
      .attr("marker-end", (d) =>
        `url(#arrow-${d.valence > 0 ? "positive" : d.valence < 0 ? "negative" : "neutral"})`
      )
      .style("cursor", "pointer")
      .on("click", (event, d) => {
        const rel = relationships.find((r) => r.id === d.id);
        if (rel && onRelationshipClick) {
          onRelationshipClick(rel);
        }
      });

    // Draw link labels (relationship symbols)
    const linkLabel = g
      .append("g")
      .selectAll("text")
      .data(links)
      .enter()
      .append("text")
      .attr("text-anchor", "middle")
      .attr("font-size", "16px")
      .attr("dy", -5)
      .text((d) => d.symbol);

    // Draw nodes
    const node = g
      .append("g")
      .selectAll("g")
      .data(nodes)
      .enter()
      .append("g")
      .style("cursor", "pointer")
      .call(
        d3
          .drag<SVGGElement, Node>()
          .on("start", dragstarted)
          .on("drag", dragged)
          .on("end", dragended)
      )
      .on("mouseover", function (event, d) {
        if (tooltipRef.current) {
          tooltipRef.current.style.display = "block";
          tooltipRef.current.style.left = `${event.pageX + 10}px`;
          tooltipRef.current.style.top = `${event.pageY - 10}px`;
          tooltipRef.current.innerHTML = `<strong>${d.symbol} ${d.name}</strong>`;
        }
      })
      .on("mouseout", function () {
        if (tooltipRef.current) {
          tooltipRef.current.style.display = "none";
        }
      })
      .on("click", (event, d) => {
        const entity = entities.find((e) => e.entity_id === d.id);
        if (entity && onEntityClick) {
          onEntityClick(entity);
        }
      });

    // Node circles
    node
      .append("circle")
      .attr("r", 25)
      .attr("fill", (d) => d.color)
      .attr("stroke", "#fff")
      .attr("stroke-width", 2);

    // Node symbols
    node
      .append("text")
      .attr("text-anchor", "middle")
      .attr("dy", 6)
      .attr("font-size", "18px")
      .attr("fill", "#fff")
      .text((d) => d.symbol);

    // Node names (below)
    node
      .append("text")
      .attr("text-anchor", "middle")
      .attr("dy", 45)
      .attr("font-size", "11px")
      .attr("fill", "#ccc")
      .text((d) => d.name);

    // Simulation tick
    simulation.on("tick", () => {
      link
        .attr("x1", (d) => (d.source as Node).x!)
        .attr("y1", (d) => (d.source as Node).y!)
        .attr("x2", (d) => (d.target as Node).x!)
        .attr("y2", (d) => (d.target as Node).y!);

      linkLabel
        .attr("x", (d) => ((d.source as Node).x! + (d.target as Node).x!) / 2)
        .attr("y", (d) => ((d.source as Node).y! + (d.target as Node).y!) / 2);

      node.attr("transform", (d) => `translate(${d.x},${d.y})`);
    });

    // Drag functions
    function dragstarted(event: d3.D3DragEvent<SVGGElement, Node, Node>) {
      if (!event.active) simulation.alphaTarget(0.3).restart();
      event.subject.fx = event.subject.x;
      event.subject.fy = event.subject.y;
    }

    function dragged(event: d3.D3DragEvent<SVGGElement, Node, Node>) {
      event.subject.fx = event.x;
      event.subject.fy = event.y;
    }

    function dragended(event: d3.D3DragEvent<SVGGElement, Node, Node>) {
      if (!event.active) simulation.alphaTarget(0);
      event.subject.fx = null;
      event.subject.fy = null;
    }

    return () => {
      simulation.stop();
    };
  }, [entities, relationships, width, height, onEntityClick, onRelationshipClick]);

  if (entities.length === 0) {
    return (
      <div className="flex items-center justify-center h-64 bg-gray-900 rounded-lg text-gray-500">
        No entities to display
      </div>
    );
  }

  return (
    <div className="relative">
      <svg
        ref={svgRef}
        width={width}
        height={height}
        className="bg-gray-900 rounded-lg"
      />
      <div
        ref={tooltipRef}
        className="fixed bg-gray-800 text-white text-sm p-2 rounded shadow-lg z-50 pointer-events-none"
        style={{ display: "none" }}
      />
      <div className="absolute top-2 right-2 text-xs text-gray-500">
        Drag to move • Scroll to zoom
      </div>
    </div>
  );
}

export default RelationshipGraph;
